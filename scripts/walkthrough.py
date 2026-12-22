"""A guided run through the hub inside the compose stack.

    docker compose exec api python scripts/walkthrough.py

It registers the GitHub and PostgreSQL MCP servers for the sample organization,
discovers their tools, sets a policy, and then shows a read, a refused write,
an approval, the tenant boundary and the audit trail. Safe to run again.
It exits non-zero when the hub answers differently from what the step expects.
"""

import os
import sys
from dataclasses import dataclass, replace
from typing import Any

import httpx

API_URL = os.environ.get("WALKTHROUGH_API_URL", "http://127.0.0.1:8000")
IDP_URL = os.environ.get("WALKTHROUGH_IDP_URL", "http://dev-idp:9000")
# The issuer as the hub and the MCP servers see it inside the compose network.
ISSUER = "http://dev-idp:9000"
ACME = "11111111-1111-4111-8111-111111111111"
GLOBEX = "22222222-2222-4222-8222-222222222222"
ALL_SCOPES = "hub:read hub:manage tools:read tools:write approvals:decide audit:read"
READER_SCOPES = "hub:read tools:read"
REPOSITORY = {"owner": "modelcontextprotocol", "repo": "python-sdk"}
# Optional "owner/repo" you own. When set, bob approves the issue and it is created there;
# otherwise bob rejects it and nothing is written anywhere.
WRITE_REPOSITORY = os.environ.get("WALKTHROUGH_WRITE_REPOSITORY")
JAEGER_URL = "http://localhost:16686"

SERVERS: dict[str, dict[str, Any]] = {
    "github": {
        "endpoint": "http://mcp-github:8001/mcp",
        "client_id": "acme-github",
        "secret": "ACME_GITHUB",
        "reads": ["list_repositories", "get_repository", "list_issues", "get_pull_request"],
        "writes": ["create_issue"],
    },
    "postgres": {
        "endpoint": "http://mcp-postgres:8002/mcp",
        "client_id": "acme-postgres",
        "secret": "ACME_POSTGRES",
        "reads": ["list_tables", "describe_table", "execute_read_query"],
        "writes": [],
    },
}

POLICY = {
    "name": "default",
    "definition": {
        "rules": [
            {
                "id": "reads",
                "effect": "allow",
                "tools": ["github.list_*", "github.get_*", "postgres.*"],
                "max_permission": "READ_ONLY",
            },
            {"id": "issues-need-approval", "effect": "require_approval", "tools": ["github.create_issue"]},
            {"id": "never-delete", "effect": "deny", "tools": ["github.delete_*"]},
        ]
    },
}


class WalkthroughFailedError(Exception):
    pass


@dataclass(frozen=True)
class Caller:
    subject: str = "alice"
    organization: str = ACME
    scope: str = ALL_SCOPES


ALICE = Caller()
BOB = Caller(subject="bob")
ALICE_READ_ONLY = replace(ALICE, scope=READER_SCOPES)
GLOBEX_ADMIN = Caller(subject="carol", organization=GLOBEX)


class Hub:
    def __init__(self, client: httpx.Client) -> None:
        self._client = client
        self._tokens: dict[Caller, str] = {}

    def _token(self, caller: Caller) -> str:
        if caller not in self._tokens:
            body = {"subject": caller.subject, "organization_id": caller.organization, "scope": caller.scope}
            response = self._client.post(f"{IDP_URL}/dev/user-tokens", json=body)
            response.raise_for_status()
            self._tokens[caller] = response.json()["access_token"]
        return self._tokens[caller]

    def request(
        self, method: str, path: str, *, expect: int, caller: Caller = ALICE, body: dict[str, Any] | None = None
    ) -> Any:
        headers = {"Authorization": f"Bearer {self._token(caller)}"}
        response = self._client.request(method, f"{API_URL}{path}", json=body, headers=headers)
        if response.status_code != expect:
            raise WalkthroughFailedError(
                f"{method} {path}: expected {expect}, got {response.status_code}: {response.text}"
            )
        return response.json() if response.content else None

    def execute(self, tool: str, arguments: dict[str, Any], *, expect: int, caller: Caller = ALICE) -> Any:
        body = {"tool": tool, "arguments": arguments}
        return self.request("POST", "/api/v1/executions", expect=expect, caller=caller, body=body)


def step(title: str) -> None:
    print(f"\n== {title}")


def show(label: str, value: Any) -> None:
    print(f"   {label}: {value}")


def _server_body(slug: str, spec: dict[str, Any]) -> dict[str, Any]:
    permissions = {tool: "READ_ONLY" for tool in spec["reads"]} | {tool: "WRITE" for tool in spec["writes"]}
    credential = {
        "kind": "oauth_client_credentials",
        "reference": f"env:{spec['secret']}",
        "issuer": ISSUER,
        "client_id": spec["client_id"],
        "scopes": ["mcp:invoke"],
    }
    return {
        "slug": slug,
        "name": slug.title(),
        "transport": "streamable_http",
        "endpoint": spec["endpoint"],
        "configuration": {"tool_permissions": permissions},
        "credential": credential,
    }


def register_servers(hub: Hub) -> dict[str, str]:
    step("Register both MCP servers (OAuth client credentials) and discover their tools")
    existing = {server["slug"]: server["id"] for server in hub.request("GET", "/api/v1/servers", expect=200)}
    ids: dict[str, str] = {}
    for slug, spec in SERVERS.items():
        ids[slug] = (
            existing.get(slug)
            or hub.request("POST", "/api/v1/servers", expect=201, body=_server_body(slug, spec))["id"]
        )
        health = hub.request("POST", f"/api/v1/servers/{ids[slug]}/connect", expect=200)
        discovery = hub.request("POST", f"/api/v1/servers/{ids[slug]}/discover", expect=200)
        show(slug, f"{health['state']}, tools added {discovery['added']} unchanged {discovery['unchanged']}")
    return ids


def set_policy(hub: Hub) -> None:
    step("Set the organization policy: reads allowed, issues need approval, deletes denied")
    names = {policy["name"] for policy in hub.request("GET", "/api/v1/policies", expect=200)}
    if POLICY["name"] not in names:
        hub.request("POST", "/api/v1/policies", expect=201, body=POLICY)
    show("policy", POLICY["name"])


def show_access(hub: Hub, github_id: str) -> None:
    step("What alice may do with each GitHub tool")
    for tool in hub.request("GET", f"/api/v1/servers/{github_id}/tools", expect=200):
        show(tool["internal_identifier"], tool["access"]["effect"])


def read_calls(hub: Hub) -> None:
    step("Read calls go straight through")
    repository = hub.execute("github.get_repository", REPOSITORY, expect=201)
    show("github.get_repository", f"{repository['execution_status']} {repository['output_redacted']}")
    show("trace", f"{JAEGER_URL}, service mcp-integration-hub, tag correlation_id={repository['correlation_id']}")
    query = {
        "sql": "SELECT c.name, count(*) AS orders FROM orders o JOIN customers c ON c.id = o.customer_id GROUP BY 1"
    }
    result = hub.execute("postgres.execute_read_query", query, expect=201)
    show("postgres.execute_read_query", result["output_redacted"]["rows"])


def refused_calls(hub: Hub) -> None:
    step("Refused by the policy, the scopes and the integration servers")
    write = hub.execute("postgres.execute_read_query", {"sql": "DELETE FROM orders"}, expect=201)
    show("SQL write through the read tool", f"{write['execution_status']}: {write['error_message']}")
    other_owner = hub.execute("github.list_repositories", {"owner": "python"}, expect=201)
    show("GitHub owner outside the tenant", f"{other_owner['execution_status']}: {other_owner['error_message']}")
    denied = hub.request(
        "POST",
        "/api/v1/executions",
        expect=403,
        caller=ALICE_READ_ONLY,
        body={"tool": "github.create_issue", "arguments": {**REPOSITORY, "title": "x"}},
    )
    show("write with a read-only token", denied["error"]["message"])


def _write_target() -> dict[str, str]:
    if not WRITE_REPOSITORY:
        return REPOSITORY
    owner, _, repo = WRITE_REPOSITORY.partition("/")
    return {"owner": owner, "repo": repo}


def approval_flow(hub: Hub) -> None:
    step("A write waits for a second person")
    arguments = {**_write_target(), "title": "Issue opened through the MCP Integration Hub"}
    execution = hub.execute("github.create_issue", arguments, expect=202)
    show("github.create_issue", execution["execution_status"])
    approvals = hub.request("GET", "/api/v1/approvals", expect=200)
    approval = next(item for item in approvals if item["execution_id"] == execution["id"])
    own = hub.request("POST", f"/api/v1/approvals/{approval['id']}/approve", expect=403, body={})
    show("alice approves her own request", own["error"]["message"])
    decision = "approve" if WRITE_REPOSITORY else "reject"
    path = f"/api/v1/approvals/{approval['id']}/{decision}"
    result = hub.request("POST", path, expect=200, caller=BOB, body={"reason": "checked"})
    show(f"bob {decision}s it", f"{result['execution_status']} {result['output_redacted'] or result['error_message']}")
    if not WRITE_REPOSITORY:
        show("note", "set WALKTHROUGH_WRITE_REPOSITORY=<owner>/<repo> to approve and create a real issue")


def tenant_boundary(hub: Hub) -> None:
    step("Another organization sees none of it")
    servers = hub.request("GET", "/api/v1/servers", expect=200, caller=GLOBEX_ADMIN)
    show("globex servers", servers)
    executions = hub.request("GET", "/api/v1/executions", expect=200, caller=GLOBEX_ADMIN)
    show("globex executions", len(executions))


def audit_trail(hub: Hub) -> None:
    step("Audit trail (newest first)")
    for event in hub.request("GET", "/api/v1/audit-events", expect=200)[:12]:
        show(event["event_type"], event["metadata"].get("status", ""))


def main() -> int:
    with httpx.Client(timeout=30) as client:
        hub = Hub(client)
        try:
            ids = register_servers(hub)
            set_policy(hub)
            show_access(hub, ids["github"])
            read_calls(hub)
            refused_calls(hub)
            approval_flow(hub)
            tenant_boundary(hub)
            audit_trail(hub)
        except WalkthroughFailedError as error:
            print(f"\nStopped: {error}", file=sys.stderr)
            return 1
    print("\nDone.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
