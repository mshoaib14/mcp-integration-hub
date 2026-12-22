"""The full gateway flow, end to end over real HTTP.

Hub API → execution gateway → MCP client → two MCP servers (GitHub, PostgreSQL)
over Streamable HTTP with OAuth bearer tokens → adapters → PostgreSQL.
Only the GitHub REST API itself is replaced by a local fake.
"""

import uuid
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack
from dataclasses import dataclass
from functools import partial
from typing import Any

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from mcp_hub.api.app import create_app
from mcp_hub.application.bootstrap import build_hub
from mcp_hub.core.config import Settings
from mcp_hub.security.authentication.tokens import StaticKeyResolver
from tests.conftest import APP_DATABASE_URL, create_organization
from tests.integration.test_postgres_adapter import READER_DSN, _create_schema
from tests.support.servers import LOCALHOST, free_port, github_mcp_server, postgres_mcp_server, serve
from tests.support.tokens import AUDIENCE, ISSUER, JWKS, mint

pytestmark = pytest.mark.database

SERVER_SCOPE = "mcp:invoke"
READ_ONLY = "READ_ONLY"
POLICY = {
    "name": "default",
    "definition": {
        "rules": [
            {
                "id": "reads",
                "effect": "allow",
                "tools": ["github.list_*", "github.get_*", "postgres.*"],
                "max_permission": READ_ONLY,
            },
            {"id": "issues-need-approval", "effect": "require_approval", "tools": ["github.create_issue"]},
            {"id": "never-delete", "effect": "deny", "tools": ["github.delete_*"]},
        ]
    },
}


@dataclass
class Hub:
    client: httpx.AsyncClient
    organization: uuid.UUID
    servers: dict[str, str]

    def headers(
        self, subject: str = "alice", scope: str | None = None, organization: uuid.UUID | None = None
    ) -> dict[str, str]:
        options: dict[str, Any] = {"organization_id": organization or self.organization, "subject": subject}
        if scope is not None:
            options["scope"] = scope
        return {"Authorization": f"Bearer {mint(**options)}"}

    async def execute(self, tool: str, arguments: dict[str, Any], **headers: Any) -> httpx.Response:
        body = {"tool": tool, "arguments": arguments, **headers.pop("body", {})}
        return await self.client.post("/api/v1/executions", json=body, headers=self.headers(**headers))


def _server_body(slug: str, url: str, tools: list[str], write_tools: list[str]) -> dict[str, Any]:
    permissions = {tool: READ_ONLY for tool in tools} | {tool: "WRITE" for tool in write_tools}
    return {
        "slug": slug,
        "name": slug.title(),
        "transport": "streamable_http",
        "endpoint": url,
        "configuration": {"tool_permissions": permissions},
        "credential": {"kind": "bearer", "reference": f"env:{slug.upper()}_SERVER_TOKEN", "issuer": ISSUER},
    }


@pytest.fixture
async def hub(owner_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Hub]:
    if not (READER_DSN and APP_DATABASE_URL):
        pytest.skip("needs the test databases")
    organization = await create_organization(owner_engine, "acme")
    schema = f"t_{organization.hex[:12]}"
    await _create_schema(owner_engine, schema, rows=5)
    settings = Settings(
        database_url=APP_DATABASE_URL,
        auth_issuer=ISSUER,
        auth_audience=AUDIENCE,
        allow_insecure_http=True,
        trusted_internal_hosts=[LOCALHOST],
    )
    app = create_app(settings, hub_factory=partial(build_hub, key_resolver=StaticKeyResolver(JWKS)))
    async with AsyncExitStack() as stack:
        github_url = await stack.enter_async_context(github_mcp_server(organization))
        postgres_url = await stack.enter_async_context(postgres_mcp_server(organization, dsn=READER_DSN, schema=schema))
        for slug, url in (("github", github_url), ("postgres", postgres_url)):
            token = mint(organization_id=organization, subject=f"hub-{slug}", audience=url, scope=SERVER_SCOPE)
            monkeypatch.setenv(f"MCP_HUB_SECRET_{slug.upper()}_SERVER_TOKEN", token)
        base_url = await stack.enter_async_context(serve(app, free_port()))
        client = await stack.enter_async_context(httpx.AsyncClient(base_url=base_url, timeout=20))
        yield Hub(client, organization, {"github": github_url, "postgres": postgres_url})
    async with owner_engine.begin() as connection:
        await connection.execute(text(f"DROP SCHEMA {schema} CASCADE"))


async def _register_and_discover(hub: Hub) -> dict[str, str]:
    bodies = {
        "github": _server_body(
            "github",
            hub.servers["github"],
            ["list_repositories", "get_repository", "list_issues", "get_pull_request"],
            ["create_issue"],
        ),
        "postgres": _server_body(
            "postgres", hub.servers["postgres"], ["list_tables", "describe_table", "execute_read_query"], []
        ),
    }
    ids: dict[str, str] = {}
    for slug, body in bodies.items():
        created = await hub.client.post("/api/v1/servers", json=body, headers=hub.headers())
        assert created.status_code == 201, created.text
        ids[slug] = created.json()["id"]
        connected = await hub.client.post(f"/api/v1/servers/{ids[slug]}/connect", headers=hub.headers())
        assert connected.json()["state"] == "CONNECTED", connected.text
        discovered = await hub.client.post(f"/api/v1/servers/{ids[slug]}/discover", headers=hub.headers())
        assert discovered.status_code == 200, discovered.text
    created_policy = await hub.client.post("/api/v1/policies", json=POLICY, headers=hub.headers())
    assert created_policy.status_code == 201, created_policy.text
    return ids


async def test_gateway_flow(hub: Hub) -> None:
    ids = await _register_and_discover(hub)

    tools = (await hub.client.get(f"/api/v1/servers/{ids['github']}/tools", headers=hub.headers())).json()
    access = {tool["internal_identifier"]: tool["access"]["effect"] for tool in tools}
    assert access["github.get_repository"] == "allow"
    assert access["github.create_issue"] == "require_approval"

    query = await hub.execute("postgres.execute_read_query", {"sql": "SELECT count(*) AS n FROM orders"})
    assert query.status_code == 201, query.text
    assert query.json()["output_redacted"]["rows"] == [[5]]

    lookup = await hub.execute("github.get_repository", {"owner": "acme", "repo": "hub"})
    assert lookup.json()["execution_status"] == "SUCCEEDED"
    assert lookup.json()["output_redacted"]["full_name"] == "acme/hub"

    denied = await hub.execute(
        "github.create_issue", {"owner": "acme", "repo": "hub", "title": "x"}, scope="hub:read tools:read"
    )
    assert denied.status_code == 403
    assert denied.json()["error"]["category"] == "authorization"

    requested = await hub.execute("github.create_issue", {"owner": "acme", "repo": "hub", "title": "Release checklist"})
    assert requested.status_code == 202
    assert requested.json()["execution_status"] == "AWAITING_APPROVAL"
    approvals = (await hub.client.get("/api/v1/approvals", headers=hub.headers())).json()
    approval_id = approvals[0]["id"]

    self_approval = await hub.client.post(f"/api/v1/approvals/{approval_id}/approve", json={}, headers=hub.headers())
    assert self_approval.status_code == 403

    approved = await hub.client.post(
        f"/api/v1/approvals/{approval_id}/approve", json={"reason": "checked"}, headers=hub.headers(subject="bob")
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["execution_status"] == "SUCCEEDED"
    assert approved.json()["output_redacted"]["number"] == 7

    again = await hub.client.post(
        f"/api/v1/approvals/{approval_id}/approve", json={}, headers=hub.headers(subject="bob")
    )
    assert again.status_code == 409

    events = (await hub.client.get("/api/v1/audit-events", headers=hub.headers())).json()
    event_types = {event["event_type"] for event in events}
    assert {
        "server.registered",
        "tools.discovered",
        "execution.denied",
        "approval.granted",
        "execution.completed",
    } <= event_types


async def test_validation_idempotency_and_tenant_isolation(hub: Hub) -> None:
    ids = await _register_and_discover(hub)

    invalid = await hub.execute("github.get_repository", {"owner": "acme"})
    assert invalid.status_code == 422
    assert invalid.json()["error"]["details"]["execution_id"]

    body = {"idempotency_key": "request-key-0001"}
    first = await hub.execute("postgres.list_tables", {}, body=body)
    second = await hub.execute("postgres.list_tables", {}, body=body)
    assert first.json()["id"] == second.json()["id"]
    reused = await hub.execute("postgres.describe_table", {"table": "orders"}, body=body)
    assert reused.status_code == 409

    outsider = uuid.uuid4()
    not_registered = await hub.client.get("/api/v1/servers", headers=hub.headers(organization=outsider))
    assert not_registered.status_code == 403

    missing_token = await hub.client.get(f"/api/v1/servers/{ids['github']}")
    assert missing_token.status_code == 401
    assert missing_token.headers["X-Correlation-ID"]


async def test_other_organization_cannot_see_servers(hub: Hub, owner_engine: AsyncEngine) -> None:
    ids = await _register_and_discover(hub)
    other = await create_organization(owner_engine, "other")
    response = await hub.client.get(f"/api/v1/servers/{ids['github']}", headers=hub.headers(organization=other))
    assert response.status_code == 404
    executions = await hub.client.get("/api/v1/executions", headers=hub.headers(organization=other))
    assert executions.json() == []
