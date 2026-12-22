"""Tool lookups for callers, each tool annotated with what the caller's policy allows."""

from dataclasses import dataclass
from uuid import UUID

from mcp_hub.application.services.base import Service
from mcp_hub.application.services.executions import load_tool_context
from mcp_hub.application.services.registry import list_tools
from mcp_hub.domain.policies.models import PolicyDecision
from mcp_hub.infrastructure.database.models import McpServer, McpTool
from mcp_hub.infrastructure.database.repositories.base import get_or_raise
from mcp_hub.infrastructure.database.repositories.policies import enabled_policies
from mcp_hub.security.authentication.principal import Principal
from mcp_hub.security.authorization.policy_engine import evaluate


@dataclass(frozen=True)
class ToolAccess:
    tool: McpTool
    decision: PolicyDecision


class ToolService(Service):
    async def for_server(self, principal: Principal, server_id: UUID) -> list[ToolAccess]:
        async with self._hub.database.tenant_session(principal.organization_id) as session:
            await get_or_raise(session, McpServer, server_id, "server")
            policies = await enabled_policies(session)
            access: list[ToolAccess] = []
            for tool in await list_tools(session, server_id):
                context = await load_tool_context(session, tool)
                access.append(ToolAccess(tool, evaluate(policies, principal=principal, call=context.call)))
        return access

    async def get(self, principal: Principal, tool_id: UUID) -> ToolAccess:
        async with self._hub.database.tenant_session(principal.organization_id) as session:
            tool = await get_or_raise(session, McpTool, tool_id, "tool")
            context = await load_tool_context(session, tool)
            decision = evaluate(await enabled_policies(session), principal=principal, call=context.call)
        return ToolAccess(tool, decision)
