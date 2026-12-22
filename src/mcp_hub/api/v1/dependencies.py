"""Request dependencies: the services and the authenticated caller."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Header, Request

from mcp_hub.application.context import HubContext
from mcp_hub.application.services.approvals import ApprovalService
from mcp_hub.application.services.executions import ExecutionService
from mcp_hub.application.services.policies import PolicyService
from mcp_hub.application.services.servers import ServerService
from mcp_hub.application.services.tools import ToolService
from mcp_hub.core.exceptions import AccessDeniedError, AuthenticationError
from mcp_hub.infrastructure.database.repositories.users import ensure_user
from mcp_hub.security.authentication.principal import Principal
from mcp_hub.security.authentication.tokens import parse_bearer


@dataclass(frozen=True)
class Services:
    hub: HubContext
    servers: ServerService
    tools: ToolService
    executions: ExecutionService
    approvals: ApprovalService
    policies: PolicyService

    @classmethod
    def build(cls, hub: HubContext) -> "Services":
        servers = ServerService(hub)
        executions = ExecutionService(hub, servers)
        return cls(hub, servers, ToolService(hub), executions, ApprovalService(hub, executions), PolicyService(hub))


def get_services(request: Request) -> Services:
    services: Services = request.app.state.services
    return services


ServicesDep = Annotated[Services, Depends(get_services)]


async def current_principal(services: ServicesDep, authorization: Annotated[str | None, Header()] = None) -> Principal:
    hub = services.hub
    try:
        principal = await hub.verifier.verify(parse_bearer(authorization))
    except AuthenticationError:
        hub.metrics.authentication_failures.add(1)
        raise
    async with hub.database.tenant_session(principal.organization_id) as session:
        user = await ensure_user(session, principal)
    return principal.with_user_id(user.id)


def require_scope(scope: str) -> Callable[[Principal], Awaitable[Principal]]:
    async def dependency(principal: Annotated[Principal, Depends(current_principal)]) -> Principal:
        if not principal.has_scope(scope):
            raise AccessDeniedError(f"token lacks scope {scope}")
        return principal

    return dependency
