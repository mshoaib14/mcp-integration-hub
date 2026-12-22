"""Applies a discovery result to the tool registry, and resolves tools for callers."""

from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mcp_hub.core.exceptions import InvalidInputError, NotFoundError
from mcp_hub.domain.audit.models import AuditEventType
from mcp_hub.domain.servers.models import ServerConfiguration
from mcp_hub.domain.tools.models import Availability, DiscoveredTool, internal_identifier, schema_fingerprint
from mcp_hub.infrastructure.database.models import McpServer, McpTool
from mcp_hub.infrastructure.database.repositories.audit import record_event
from mcp_hub.mcp.registry.sync import StoredTool, classify_permission, plan_sync


def _fill(row: McpTool, tool: DiscoveredTool, configuration: ServerConfiguration) -> None:
    row.description = tool.description
    row.input_schema = tool.input_schema
    row.output_schema = tool.output_schema
    row.annotations = tool.annotations
    row.schema_fingerprint = schema_fingerprint(tool)
    row.permission_classification = classify_permission(tool.name, configuration).value
    row.availability = Availability.AVAILABLE.value


def _new_row(server: McpServer, tool: DiscoveredTool, configuration: ServerConfiguration) -> McpTool:
    row = McpTool(
        organization_id=server.organization_id,
        server_id=server.id,
        name=tool.name,
        internal_identifier=internal_identifier(server.slug, tool.name),
    )
    _fill(row, tool, configuration)
    return row


async def apply_discovery(session: AsyncSession, server: McpServer, discovered: list[DiscoveredTool]) -> dict[str, Any]:
    rows = {row.name: row for row in await session.scalars(select(McpTool).where(McpTool.server_id == server.id))}
    stored = [
        StoredTool(row.name, row.schema_fingerprint, row.availability == Availability.AVAILABLE)
        for row in rows.values()
    ]
    plan = plan_sync(discovered, stored)
    configuration = ServerConfiguration.model_validate(server.configuration)
    for tool in plan.added:
        session.add(_new_row(server, tool, configuration))
    for tool in [*plan.changed, *plan.restored]:
        _fill(rows[tool.name], tool, configuration)
    for name in plan.removed:
        rows[name].availability = Availability.REMOVED.value
    for tool in plan.changed:
        record_event(
            session,
            organization_id=server.organization_id,
            event_type=AuditEventType.TOOL_SCHEMA_CHANGED,
            actor_id=None,
            metadata={"server_id": str(server.id), "tool": tool.name},
        )
    return {
        "added": [tool.name for tool in plan.added],
        "changed": [tool.name for tool in plan.changed],
        "restored": [tool.name for tool in plan.restored],
        "removed": plan.removed,
        "unchanged": plan.unchanged,
        "rejected": plan.rejected,
    }


async def resolve_tool(session: AsyncSession, *, tool_id: UUID | None, identifier: str | None) -> McpTool:
    if tool_id is not None:
        tool = await session.get(McpTool, tool_id)
    elif identifier:
        tool = await session.scalar(select(McpTool).where(McpTool.internal_identifier == identifier))
    else:
        raise InvalidInputError("give either tool_id or tool")
    if tool is None:
        raise NotFoundError("tool not found")
    if tool.availability != Availability.AVAILABLE:
        raise InvalidInputError("tool is no longer offered by its server")
    return tool


async def list_tools(session: AsyncSession, server_id: UUID) -> list[McpTool]:
    query = select(McpTool).where(McpTool.server_id == server_id).order_by(McpTool.name)
    return list((await session.scalars(query)).all())
