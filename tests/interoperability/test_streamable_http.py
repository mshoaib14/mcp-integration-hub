import uuid

import pytest
from mcp.client.oauth import BearerAuth

from mcp_hub.core.exceptions import ConnectionFailedError, UnsafeTargetError
from mcp_hub.domain.servers.models import ConnectionState, ServerConfiguration, Transport
from mcp_hub.mcp.client.manager import ConnectionManager
from mcp_hub.mcp.transports.factory import ConnectionTarget, TransportClientFactory
from mcp_hub.security.ssrf.egress import EgressPolicy
from tests.support.servers import LOCALHOST, github_mcp_server
from tests.support.tokens import mint

ORGANIZATION = uuid.uuid4()
SERVER_SCOPE = "mcp:invoke"


def manager(*, trusted: bool = True) -> ConnectionManager:
    policy = EgressPolicy(allow_insecure_http=True, trusted_hosts=[LOCALHOST] if trusted else [])
    factory = TransportClientFactory(egress_policy=policy, allowed_stdio_commands=[], connect_timeout_seconds=5)
    return ConnectionManager(factory, connect_timeout_seconds=5, default_max_concurrency=4)


def target(url: str, token: str | None) -> ConnectionTarget:
    auth = BearerAuth(token, allow_insecure_http=True) if token else None
    return ConnectionTarget(
        organization_id=ORGANIZATION,
        server_id=uuid.uuid4(),
        slug="github",
        transport=Transport.STREAMABLE_HTTP,
        endpoint=url,
        configuration=ServerConfiguration(),
        auth=auth,
    )


async def test_discovery_and_call_over_http_with_oauth() -> None:
    async with github_mcp_server(ORGANIZATION) as url:
        token = mint(organization_id=ORGANIZATION, audience=url, scope=SERVER_SCOPE)
        connections = manager()
        connection = await connections.connect(target(url, token))
        tools = await connection.list_tools(5)
        assert {tool.name for tool in tools} == {
            "list_repositories",
            "get_repository",
            "list_issues",
            "get_pull_request",
            "create_issue",
        }
        result = await connection.call_tool("get_repository", {"owner": "acme", "repo": "hub"}, timeout_seconds=5)
        assert result.structured_content["full_name"] == "acme/hub"
        await connections.close_all()


@pytest.mark.parametrize(
    "token_for",
    [None, "another-resource", "wrong-scope"],
    ids=["no-token", "token-for-another-server", "missing-scope"],
)
async def test_server_refuses_bad_credentials(token_for: str | None) -> None:
    async with github_mcp_server(ORGANIZATION) as url:
        token = None
        if token_for == "another-resource":
            token = mint(organization_id=ORGANIZATION, audience="http://other/mcp", scope=SERVER_SCOPE)
        if token_for == "wrong-scope":
            token = mint(organization_id=ORGANIZATION, audience=url, scope="tools:read")
        connections = manager()
        with pytest.raises(ConnectionFailedError):
            await connections.connect(target(url, token))
        connection = connections.get(ORGANIZATION, target(url, token).server_id)
        assert connection is None or connection.state in {ConnectionState.AUTH_REQUIRED, ConnectionState.FAILED}


async def test_tenant_comes_from_the_token_not_the_request() -> None:
    other = uuid.uuid4()
    async with github_mcp_server(ORGANIZATION) as url:
        token = mint(organization_id=other, audience=url, scope=SERVER_SCOPE)
        connections = manager()
        connection = await connections.connect(target(url, token))
        result = await connection.call_tool("get_repository", {"owner": "acme", "repo": "hub"}, timeout_seconds=5)
        assert result.is_error
        await connections.close_all()


async def test_hub_refuses_untrusted_loopback_endpoint() -> None:
    async with github_mcp_server(ORGANIZATION) as url:
        with pytest.raises(UnsafeTargetError):
            await manager(trusted=False).connect(target(url, None))
