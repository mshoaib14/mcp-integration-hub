"""PostgreSQL integration: read-only access to one schema per organization.

Every call runs in a read-only transaction with a statement timeout and a
``search_path`` of the tenant's schema only, using a role that can read
nothing else. Results are capped at a row limit.
"""

import datetime
import decimal
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import asyncpg
from pydantic import SecretStr

from mcp_hub.core.constants import POSTGRES, PostgresLimits
from mcp_hub.integrations.base import IntegrationError, TenantAccessError, TenantBindings, TenantContext
from mcp_hub.integrations.postgres.sql_guard import check_read_query

QueryParameter = str | int | float | bool | None
_TEXT_TYPES = (datetime.date, datetime.datetime, datetime.time, decimal.Decimal, uuid.UUID)

LIST_TABLES = """
    SELECT table_name FROM information_schema.tables
    WHERE table_schema = $1 AND table_type IN ('BASE TABLE', 'VIEW')
    ORDER BY table_name
"""
DESCRIBE_TABLE = """
    SELECT column_name, data_type, is_nullable = 'YES' AS nullable
    FROM information_schema.columns
    WHERE table_schema = $1 AND table_name = $2
    ORDER BY ordinal_position
"""


def _json_value(value: Any) -> Any:
    if isinstance(value, _TEXT_TYPES):
        return str(value)
    if isinstance(value, bytes | bytearray | memoryview):
        return "<binary>"
    return value


class PostgresAdapter:
    def __init__(self, *, dsn: SecretStr, bindings: TenantBindings, limits: PostgresLimits = POSTGRES) -> None:
        self._dsn = dsn
        self._bindings = bindings
        self._limits = limits
        self._pool: asyncpg.Pool | None = None

    async def _get_pool(self) -> asyncpg.Pool:
        if self._pool is None:
            try:
                self._pool = await asyncpg.create_pool(self._dsn.get_secret_value(), min_size=0, max_size=5)
            except (OSError, asyncpg.PostgresError) as exc:
                raise IntegrationError("database could not be reached") from exc
        return self._pool

    async def close(self) -> None:
        if self._pool is not None:
            await self._pool.close()

    def _schema(self, tenant: TenantContext) -> str:
        schema = self._bindings.for_tenant(tenant).postgres_schema
        if not schema:
            raise TenantAccessError("this organization has no database schema")
        return schema

    @asynccontextmanager
    async def _read_only(self, schema: str) -> AsyncIterator[asyncpg.Connection]:
        pool = await self._get_pool()
        async with pool.acquire() as connection, connection.transaction(readonly=True):
            timeout = int(self._limits.statement_timeout_ms)
            await connection.execute(f"SET LOCAL statement_timeout = {timeout}")
            await connection.execute("SELECT set_config('search_path', quote_ident($1), true)", schema)
            yield connection

    async def list_tables(self, tenant: TenantContext) -> list[str]:
        schema = self._schema(tenant)
        async with self._read_only(schema) as connection:
            rows = await connection.fetch(LIST_TABLES, schema)
        return [row["table_name"] for row in rows]

    async def describe_table(self, tenant: TenantContext, table: str) -> list[dict[str, Any]]:
        schema = self._schema(tenant)
        async with self._read_only(schema) as connection:
            rows = await connection.fetch(DESCRIBE_TABLE, schema, table)
        if not rows:
            raise TenantAccessError(f"table not available to this organization: {table}")
        return [dict(row) for row in rows]

    async def execute_read_query(
        self, tenant: TenantContext, sql: str, parameters: list[QueryParameter], max_rows: int
    ) -> dict[str, Any]:
        schema = self._schema(tenant)
        limit = max(1, min(max_rows, self._limits.max_row_limit))
        allowed = set(await self.list_tables(tenant))
        checked = check_read_query(sql, allowed, self._limits)
        try:
            async with self._read_only(schema) as connection:
                cursor = await connection.cursor(checked.sql, *parameters)
                records = await cursor.fetch(limit + 1)
        except asyncpg.QueryCanceledError as exc:
            raise IntegrationError("query exceeded the statement timeout") from exc
        except asyncpg.PostgresError as exc:
            raise IntegrationError(f"query failed: {exc.__class__.__name__}") from exc
        return _result(records, limit)


def _result(records: list[asyncpg.Record], limit: int) -> dict[str, Any]:
    kept = records[:limit]
    columns = list(kept[0].keys()) if kept else []
    rows = [[_json_value(value) for value in record.values()] for record in kept]
    return {"columns": columns, "rows": rows, "row_count": len(rows), "truncated": len(records) > limit}
