"""Builds an integration MCP server for STDIO or Streamable HTTP."""

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any, Literal, Protocol

from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import SecretStr
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse

from mcp_hub.core.exceptions import InvalidInputError
from mcp_hub.integrations.base import TenantBindings
from mcp_hub.integrations.github.adapter import GitHubAdapter
from mcp_hub.integrations.postgres.adapter import PostgresAdapter
from mcp_hub.mcp.server.context import SdkTokenVerifier, TenantResolver, tenant_resolver
from mcp_hub.mcp.server.github_tools import register_github_tools
from mcp_hub.mcp.server.postgres_tools import register_postgres_tools
from mcp_hub.mcp.server.prompts import register_github_prompts, register_postgres_prompts
from mcp_hub.mcp.server.settings import IntegrationServerSettings
from mcp_hub.security.authentication.tokens import JwksKeyResolver, TokenVerifier

ServerMode = Literal["stdio", "http"]
SERVER_VERSION = "0.1.0"


class Adapter(Protocol):
    async def close(self) -> None: ...


@dataclass(frozen=True)
class IntegrationModule:
    build_adapter: Callable[[IntegrationServerSettings, TenantBindings], Any]
    register_tools: Callable[[MCPServer, Any, TenantResolver], None]
    register_prompts: Callable[[MCPServer], None]


def _github_adapter(settings: IntegrationServerSettings, bindings: TenantBindings) -> GitHubAdapter:
    return GitHubAdapter(api_url=settings.github_api_url, token=settings.github_token, bindings=bindings)


def _postgres_adapter(settings: IntegrationServerSettings, bindings: TenantBindings) -> PostgresAdapter:
    dsn = settings.postgres_dsn
    if dsn is None:
        raise InvalidInputError("MCP_SERVER_POSTGRES_DSN is required for the postgres integration")
    return PostgresAdapter(dsn=SecretStr(dsn.get_secret_value()), bindings=bindings)


INTEGRATIONS: dict[str, IntegrationModule] = {
    "github": IntegrationModule(_github_adapter, register_github_tools, register_github_prompts),
    "postgres": IntegrationModule(_postgres_adapter, register_postgres_tools, register_postgres_prompts),
}


def default_token_verifier(settings: IntegrationServerSettings) -> TokenVerifier:
    jwks_url = settings.auth_jwks_url or f"{settings.auth_issuer.rstrip('/')}/.well-known/jwks.json"
    return TokenVerifier(
        JwksKeyResolver(jwks_url),
        issuer=settings.auth_issuer,
        audience=settings.resource_url,
        algorithms=settings.auth_algorithms,
        organization_claim=settings.organization_claim,
    )


def _auth_options(settings: IntegrationServerSettings, verifier: TokenVerifier) -> dict[str, Any]:
    auth = AuthSettings(
        issuer_url=settings.auth_issuer,
        resource_server_url=settings.resource_url,
        required_scopes=settings.required_scopes,
        validate_token_resource=False,  # the verifier checks the audience itself
    )
    return {"auth": auth, "token_verifier": SdkTokenVerifier(verifier)}


def build_server(
    settings: IntegrationServerSettings,
    *,
    mode: ServerMode,
    bindings: TenantBindings,
    verifier: TokenVerifier | None = None,
    adapter: Adapter | None = None,
) -> MCPServer:
    module = INTEGRATIONS[settings.integration]
    integration_adapter = adapter or module.build_adapter(settings, bindings)

    @asynccontextmanager
    async def lifespan(_: MCPServer) -> AsyncIterator[None]:
        yield
        await integration_adapter.close()

    auth_options = _auth_options(settings, verifier or default_token_verifier(settings)) if mode == "http" else {}
    stdio_organization = settings.stdio_organization_id if mode == "stdio" else None
    server: MCPServer = MCPServer(
        name=f"mcp-hub-{settings.integration}", version=SERVER_VERSION, lifespan=lifespan, **auth_options
    )
    resolver = tenant_resolver(organization_claim=settings.organization_claim, stdio_organization_id=stdio_organization)
    module.register_tools(server, integration_adapter, resolver)
    module.register_prompts(server)
    server.custom_route("/healthz", methods=["GET"])(_health)
    return server


async def _health(_: Request) -> JSONResponse:
    return JSONResponse({"status": "ok"})


def http_app(server: MCPServer, settings: IntegrationServerSettings) -> Starlette:
    security = TransportSecuritySettings(allowed_hosts=settings.allowed_hosts, allowed_origins=[])
    return server.streamable_http_app(transport_security=security, host=settings.host)
