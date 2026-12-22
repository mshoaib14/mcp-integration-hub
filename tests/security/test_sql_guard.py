import pytest

from mcp_hub.integrations.base import IntegrationError, TenantAccessError
from mcp_hub.integrations.postgres.sql_guard import check_read_query

TABLES = {"orders", "customers"}


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT * FROM orders WHERE id = $1",
        "SELECT c.name, count(*) FROM customers c JOIN orders o ON o.customer_id = c.id GROUP BY c.name",
        "WITH recent AS (SELECT * FROM orders) SELECT * FROM recent",
        "SELECT id FROM orders UNION SELECT id FROM customers",
    ],
)
def test_read_queries_pass(sql: str) -> None:
    check_read_query(sql, TABLES)


@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM orders",
        "UPDATE orders SET total = 0",
        "DROP TABLE orders",
        "SELECT * INTO copy FROM orders",
        "SELECT * FROM orders FOR UPDATE",
        "SELECT 1; DROP TABLE orders",
        "SELECT pg_sleep(10)",
        "SELECT pg_read_file('/etc/passwd')",
        "SELECT set_config('app.current_organization', 'x', false)",
        "COPY orders TO '/tmp/x'",
        "not sql at all (",
    ],
)
def test_unsafe_queries_are_refused(sql: str) -> None:
    with pytest.raises(IntegrationError):
        check_read_query(sql, TABLES)


@pytest.mark.parametrize("sql", ["SELECT * FROM pg_user", "SELECT * FROM secrets", "SELECT * FROM other_tenant.orders"])
def test_tables_outside_the_tenant_are_refused(sql: str) -> None:
    with pytest.raises(IntegrationError):
        check_read_query(sql, TABLES)


def test_unknown_table_reports_tenant_access() -> None:
    with pytest.raises(TenantAccessError):
        check_read_query("SELECT * FROM secrets", TABLES)
