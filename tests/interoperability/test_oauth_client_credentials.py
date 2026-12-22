"""The hub authenticates to an MCP server with the OAuth client credentials grant.

Discovery runs as in production: protected resource metadata from the MCP
server, authorization server metadata and the token from the issuer, and a
token bound to the MCP server as its resource (RFC 8707).
"""

import json
import uuid
from pathlib import Path

import pytest
from mcp.client.oauth import ClientCredentialsAuth

from apps.dev_idp import main as dev_idp
from mcp_hub.domain.servers.models import ServerConfiguration, Transport
from mcp_hub.mcp.client.manager import ConnectionManager
from mcp_hub.mcp.transports.factory import ConnectionTarget, TransportClientFactory
from mcp_hub.security.authentication.tokens import JwksKeyResolver
from mcp_hub.security.ssrf.egress import EgressPolicy
from tests.support.servers import LOCALHOST, free_port, github_mcp_server, serve

ORGANIZATION = uuid.uuid4()
CLIENT_ID = "hub-github"
CLIENT_SECRET = "dev-secret-for-tests"


def _register_client(path: Path, resource: str) -> None:
    client = {
        "secret": CLIENT_SECRET,
        "organization_id": str(ORGANIZATION),
        "scope": "mcp:invoke",
        "resources": [resource],
    }
    path.write_text(json.dumps({CLIENT_ID: client}))


async def test_client_credentials_flow(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    port = free_port()
    issuer = f"http://{LOCALHOST}:{port}"
    clients_file = tmp_path / "clients.json"
    monkeypatch.setattr(dev_idp.settings, "issuer", issuer)
    monkeypatch.setattr(dev_idp.settings, "clients_file", clients_file)
    resolver = JwksKeyResolver(f"{issuer}/.well-known/jwks.json")
    async with serve(dev_idp.app, port), github_mcp_server(ORGANIZATION, issuer=issuer, key_resolver=resolver) as url:
        _register_client(clients_file, url)
        auth = ClientCredentialsAuth(
            server_url=url,
            issuer=issuer,
            client_id=CLIENT_ID,
            client_secret=CLIENT_SECRET,
            scopes=["mcp:invoke"],
            allow_insecure_http=True,
        )
        policy = EgressPolicy(allow_insecure_http=True, trusted_hosts=[LOCALHOST])
        factory = TransportClientFactory(egress_policy=policy, allowed_stdio_commands=[], connect_timeout_seconds=5)
        connections = ConnectionManager(factory, connect_timeout_seconds=10, default_max_concurrency=2)
        target = ConnectionTarget(
            organization_id=ORGANIZATION,
            server_id=uuid.uuid4(),
            slug="github",
            transport=Transport.STREAMABLE_HTTP,
            endpoint=url,
            configuration=ServerConfiguration(),
            auth=auth,
        )
        connection = await connections.connect(target)
        result = await connection.call_tool("get_repository", {"owner": "acme", "repo": "hub"}, timeout_seconds=5)
        assert result.structured_content["full_name"] == "acme/hub"
        await connections.close_all()
