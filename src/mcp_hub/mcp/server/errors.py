"""Turns integration failures into MCP tool errors the caller can read."""

from collections.abc import Awaitable

from mcp.server.mcpserver.exceptions import ToolError

from mcp_hub.integrations.base import IntegrationError


async def call_adapter[T](operation: Awaitable[T]) -> T:
    try:
        return await operation
    except IntegrationError as exc:
        raise ToolError(str(exc)) from exc
