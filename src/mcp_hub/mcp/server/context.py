"""Who is calling a tool: token verification and tenant resolution for MCP servers."""

from collections.abc import Callable
from typing import Any
from uuid import UUID

from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken
from mcp.server.mcpserver.exceptions import ToolError

from mcp_hub.core.exceptions import AuthenticationError
from mcp_hub.integrations.base import TenantContext
from mcp_hub.security.authentication.tokens import TokenVerifier

TenantResolver = Callable[[], TenantContext]


class SdkTokenVerifier:
    """Adapts the hub's ``TokenVerifier`` to the SDK's ``TokenVerifier`` protocol.

    The wrapped verifier checks issuer, signature, expiry and that the audience
    is this MCP server, so a token minted for another service is refused.
    """

    def __init__(self, verifier: TokenVerifier) -> None:
        self._verifier = verifier

    async def verify_token(self, token: str) -> AccessToken | None:
        try:
            claims = await self._verifier.decode(token)
        except AuthenticationError:
            return None
        return AccessToken(
            token=token,
            client_id=str(claims.get("azp") or claims.get("client_id") or claims["sub"]),
            scopes=_scopes(claims),
            expires_at=int(claims["exp"]),
            resource=self._verifier.audience,
            subject=str(claims["sub"]),
            claims=claims,
        )


def _scopes(claims: dict[str, Any]) -> list[str]:
    raw = claims.get("scope", "")
    return raw.split() if isinstance(raw, str) else [str(scope) for scope in raw]


def _organization_from(token: AccessToken, claim: str) -> UUID:
    value = (token.claims or {}).get(claim)
    try:
        return UUID(str(value))
    except ValueError as exc:
        raise ToolError("the access token has no organization") from exc


def tenant_resolver(*, organization_claim: str, stdio_organization_id: UUID | None) -> TenantResolver:
    """Tenant from the verified token over HTTP, or the configured organization over STDIO."""

    def resolve() -> TenantContext:
        token = get_access_token()
        if token is not None:
            return TenantContext(_organization_from(token, organization_claim), token.subject)
        if stdio_organization_id is not None:
            return TenantContext(stdio_organization_id)
        raise ToolError("no tenant context for this call")

    return resolve
