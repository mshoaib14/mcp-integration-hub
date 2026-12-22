"""Static checks on a query before it reaches PostgreSQL.

The guard is one layer of three. The others are a read-only transaction and a
database role that can only read the tenant's schema. The guard accepts exactly
one SELECT (or set operation of SELECTs), with no locking, no ``SELECT INTO``,
no forbidden functions and no table outside the caller's list.
"""

from dataclasses import dataclass

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError

from mcp_hub.core.constants import POSTGRES, PostgresLimits
from mcp_hub.integrations.base import IntegrationError, TenantAccessError

READ_ROOTS = (exp.Select, exp.SetOperation)
WRITE_NODES = (exp.DML, exp.DDL, exp.Command, exp.Lock, exp.Into, exp.Set, exp.Transaction)


@dataclass(frozen=True)
class CheckedQuery:
    sql: str
    tables: frozenset[str]


def _parse_single(sql: str) -> exp.Expr:
    try:
        statements = [statement for statement in sqlglot.parse(sql, read="postgres") if statement is not None]
    except ParseError as exc:
        raise IntegrationError("query could not be parsed") from exc
    if len(statements) != 1:
        raise IntegrationError("exactly one statement is allowed")
    return statements[0]


def _function_names(tree: exp.Expr) -> set[str]:
    names: set[str] = set()
    for function in tree.find_all(exp.Func):
        name = function.name if isinstance(function, exp.Anonymous) else function.sql_name()
        names.add(name.lower())
    return names


def _referenced_tables(tree: exp.Expr) -> set[str]:
    cte_names = {cte.alias_or_name.lower() for cte in tree.find_all(exp.CTE)}
    tables: set[str] = set()
    for table in tree.find_all(exp.Table):
        if table.db:
            raise IntegrationError("schema-qualified table names are not allowed")
        name = table.name.lower()
        if name not in cte_names:
            tables.add(name)
    return tables


def check_read_query(sql: str, allowed_tables: set[str], rules: PostgresLimits = POSTGRES) -> CheckedQuery:
    if len(sql) > rules.max_query_length:
        raise IntegrationError("query is too long")
    tree = _parse_single(sql)
    if not isinstance(tree, READ_ROOTS) or tree.find(*WRITE_NODES) is not None:
        raise IntegrationError("only read-only SELECT queries are allowed")
    forbidden = _function_names(tree) & rules.forbidden_functions
    if forbidden:
        raise IntegrationError(f"function not allowed: {sorted(forbidden)[0]}")
    tables = _referenced_tables(tree)
    unknown = tables - allowed_tables
    if unknown:
        raise TenantAccessError(f"table not available to this organization: {sorted(unknown)[0]}")
    return CheckedQuery(sql=sql, tables=frozenset(tables))
