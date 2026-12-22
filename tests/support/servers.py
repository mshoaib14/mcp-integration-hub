"""Runs ASGI apps on a real local port for tests that need actual HTTP."""

import asyncio
import socket
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx
import uvicorn
from pydantic import SecretStr
from starlette.types import ASGIApp

from mcp_hub.integrations.base import TenantBinding, TenantBindings
from mcp_hub.integrations.github.adapter import GitHubAdapter
from mcp_hub.integrations.postgres.adapter import PostgresAdapter
from mcp_hub.mcp.server.app import build_server, http_app
from mcp_hub.mcp.server.settings import IntegrationServerSettings
from mcp_hub.security.authentication.tokens import SigningKeyResolver, StaticKeyResolver, TokenVerifier
from tests.support.tokens import ISSUER, JWKS

LOCALHOST = "127.0.0.1"
STARTUP_POLL_SECONDS = 0.02

REPOSITORY = {"name": "hub", "full_name": "acme/hub", "private": False, "html_url": "https://github.com/acme/hub"}
ISSUE = {"number": 7, "title": "created", "state": "open", "html_url": "https://github.com/acme/hub/issues/7"}


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind((LOCALHOST, 0))
        return int(probe.getsockname()[1])


@asynccontextmanager
async def serve(app: ASGIApp, port: int) -> AsyncIterator[str]:
    server = uvicorn.Server(uvicorn.Config(app, host=LOCALHOST, port=port, log_level="warning"))
    task = asyncio.create_task(server.serve())
    while not server.started:
        await asyncio.sleep(STARTUP_POLL_SECONDS)
    try:
        yield f"http://{LOCALHOST}:{port}"
    finally:
        server.should_exit = True
        await task


def fake_github(request: httpx.Request) -> httpx.Response:
    """Stands in for api.github.com: enough of the API for the hub's five tools."""
    if request.method == "POST":
        return httpx.Response(201, json=ISSUE)
    if request.url.path.endswith("/repos"):
        return httpx.Response(200, json=[REPOSITORY])
    return httpx.Response(200, json=REPOSITORY)


@asynccontextmanager
async def github_mcp_server(
    organization_id: uuid.UUID,
    *,
    issuer: str = ISSUER,
    key_resolver: SigningKeyResolver | None = None,
    **adapter_options: Any,
) -> AsyncIterator[str]:
    """The real GitHub MCP server over Streamable HTTP with OAuth, backed by a fake GitHub API."""
    port = free_port()
    resource_url = f"http://{LOCALHOST}:{port}/mcp"
    settings = IntegrationServerSettings(
        integration="github", resource_url=resource_url, allowed_hosts=[f"{LOCALHOST}:{port}"], auth_issuer=issuer
    )
    bindings = TenantBindings(organizations={organization_id: TenantBinding(github_owners=["acme"])})
    adapter = GitHubAdapter(
        api_url="https://api.github.test",
        token=None,
        bindings=bindings,
        transport=adapter_options.get("transport", httpx.MockTransport(fake_github)),
    )
    verifier = TokenVerifier(
        key_resolver or StaticKeyResolver(JWKS), issuer=issuer, audience=resource_url, algorithms=["RS256"]
    )
    server = build_server(settings, mode="http", bindings=bindings, verifier=verifier, adapter=adapter)
    async with serve(http_app(server, settings), port):
        yield resource_url


@asynccontextmanager
async def postgres_mcp_server(organization_id: uuid.UUID, *, dsn: str, schema: str) -> AsyncIterator[str]:
    """The real PostgreSQL MCP server over Streamable HTTP with OAuth."""
    port = free_port()
    resource_url = f"http://{LOCALHOST}:{port}/mcp"
    settings = IntegrationServerSettings(
        integration="postgres", resource_url=resource_url, allowed_hosts=[f"{LOCALHOST}:{port}"], auth_issuer=ISSUER
    )
    bindings = TenantBindings(organizations={organization_id: TenantBinding(postgres_schema=schema)})
    adapter = PostgresAdapter(dsn=SecretStr(dsn), bindings=bindings)
    verifier = TokenVerifier(StaticKeyResolver(JWKS), issuer=ISSUER, audience=resource_url, algorithms=["RS256"])
    server = build_server(settings, mode="http", bindings=bindings, verifier=verifier, adapter=adapter)
    async with serve(http_app(server, settings), port):
        yield resource_url
