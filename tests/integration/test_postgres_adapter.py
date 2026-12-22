import os
import uuid
from collections.abc import AsyncIterator

import pytest
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from mcp_hub.integrations.base import IntegrationError, TenantAccessError, TenantBinding, TenantBindings, TenantContext
from mcp_hub.integrations.postgres.adapter import PostgresAdapter

pytestmark = pytest.mark.database

READER_DSN = os.environ.get("MCP_HUB_TEST_READER_DSN")


async def _create_schema(owner_engine: AsyncEngine, schema: str, rows: int) -> None:
    statements = [
        f"CREATE SCHEMA {schema}",
        f"CREATE TABLE {schema}.orders (id int PRIMARY KEY, customer text, total numeric(10,2))",
        f"INSERT INTO {schema}.orders SELECT g, 'customer-' || g, g * 10 FROM generate_series(1, {rows}) g",
        f"GRANT USAGE ON SCHEMA {schema} TO mcp_hub_reader",
        f"GRANT SELECT ON ALL TABLES IN SCHEMA {schema} TO mcp_hub_reader",
    ]
    async with owner_engine.begin() as connection:
        for statement in statements:
            await connection.execute(text(statement))


@pytest.fixture
async def tenants(owner_engine: AsyncEngine) -> AsyncIterator[tuple[TenantContext, TenantContext, PostgresAdapter]]:
    if not READER_DSN:
        pytest.skip("set MCP_HUB_TEST_READER_DSN")
    first, second = uuid.uuid4(), uuid.uuid4()
    first_schema, second_schema = f"t_{first.hex[:12]}", f"t_{second.hex[:12]}"
    await _create_schema(owner_engine, first_schema, rows=150)
    await _create_schema(owner_engine, second_schema, rows=3)
    bindings = TenantBindings(
        organizations={
            first: TenantBinding(postgres_schema=first_schema),
            second: TenantBinding(postgres_schema=second_schema),
        }
    )
    adapter = PostgresAdapter(dsn=SecretStr(READER_DSN), bindings=bindings)
    yield TenantContext(first), TenantContext(second), adapter
    await adapter.close()
    async with owner_engine.begin() as connection:
        await connection.execute(text(f"DROP SCHEMA {first_schema} CASCADE"))
        await connection.execute(text(f"DROP SCHEMA {second_schema} CASCADE"))


async def test_tenant_sees_only_its_schema(tenants: tuple[TenantContext, TenantContext, PostgresAdapter]) -> None:
    first, second, adapter = tenants
    assert await adapter.list_tables(first) == ["orders"]
    result = await adapter.execute_read_query(second, "SELECT count(*) AS n FROM orders", [], 10)
    assert result["rows"] == [[3]]


async def test_parameters_and_row_limit(tenants: tuple[TenantContext, TenantContext, PostgresAdapter]) -> None:
    first, _, adapter = tenants
    result = await adapter.execute_read_query(
        first, "SELECT id, total FROM orders WHERE id > $1 ORDER BY id", [10], 100
    )
    assert result["row_count"] == 100
    assert result["truncated"] is True
    assert result["rows"][0] == [11, "110.00"]


async def test_other_schemas_are_unreachable(tenants: tuple[TenantContext, TenantContext, PostgresAdapter]) -> None:
    first, _, adapter = tenants
    with pytest.raises(TenantAccessError):
        await adapter.execute_read_query(first, "SELECT * FROM mcp_servers", [], 10)
    with pytest.raises(TenantAccessError):
        await adapter.describe_table(first, "mcp_servers")


async def test_statement_timeout_applies(tenants: tuple[TenantContext, TenantContext, PostgresAdapter]) -> None:
    first, _, adapter = tenants
    slow = "SELECT count(*) FROM orders a, orders b, orders c, orders d"
    with pytest.raises(IntegrationError, match="timeout"):
        await adapter.execute_read_query(first, slow, [], 1)
