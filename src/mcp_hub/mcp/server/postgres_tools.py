"""Exposes the PostgreSQL adapter as MCP tools and resources."""

from typing import Any

from mcp.server.mcpserver import MCPServer
from pydantic import BaseModel

from mcp_hub.core.constants import POSTGRES
from mcp_hub.integrations.postgres.adapter import PostgresAdapter, QueryParameter
from mcp_hub.mcp.server.annotations import READ_ONLY
from mcp_hub.mcp.server.context import TenantResolver
from mcp_hub.mcp.server.errors import call_adapter


class Column(BaseModel):
    column_name: str
    data_type: str
    nullable: bool


class QueryResult(BaseModel):
    columns: list[str]
    rows: list[list[Any]]
    row_count: int
    truncated: bool


def register_postgres_tools(server: MCPServer, adapter: PostgresAdapter, tenant: TenantResolver) -> None:
    @server.tool(annotations=READ_ONLY)
    async def list_tables() -> list[str]:
        """List the tables your organization can query."""
        return await call_adapter(adapter.list_tables(tenant()))

    @server.tool(annotations=READ_ONLY)
    async def describe_table(table: str) -> list[Column]:
        """Describe the columns of one table."""
        columns = await call_adapter(adapter.describe_table(tenant(), table))
        return [Column.model_validate(column) for column in columns]

    @server.tool(annotations=READ_ONLY)
    async def execute_read_query(
        sql: str, parameters: list[QueryParameter] | None = None, max_rows: int = POSTGRES.default_row_limit
    ) -> QueryResult:
        """Run one read-only SELECT. Use $1, $2, ... placeholders with `parameters`."""
        result = await call_adapter(adapter.execute_read_query(tenant(), sql, parameters or [], max_rows))
        return QueryResult.model_validate(result)

    @server.resource("postgres://tables", mime_type="application/json")
    async def tables_resource() -> list[str]:
        """The tables your organization can query."""
        return await call_adapter(adapter.list_tables(tenant()))

    @server.resource("postgres://tables/{table}", mime_type="application/json")
    async def table_resource(table: str) -> list[dict[str, Any]]:
        """The columns of one table."""
        return await call_adapter(adapter.describe_table(tenant(), table))
