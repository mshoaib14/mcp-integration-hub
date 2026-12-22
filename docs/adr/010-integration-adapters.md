# ADR-010: Integration adapter architecture

- **Status:** Accepted
- **Date:** 2026-12-22

## Context

The GitHub and PostgreSQL integrations hold the business logic of talking to outside systems:
HTTP calls and pagination for GitHub, SQL checks and limits for PostgreSQL. They are exposed as MCP tools.

## Problem

How is integration logic kept testable and independent of the MCP SDK, and how is a new
integration added?

## Options considered

1. **Logic inside the MCP tool functions.** Short, but every test needs an MCP session.
2. **Adapters with plain typed methods, and thin MCP tool functions that call them.**

## Decision

Option 2.
- An adapter (`GitHubAdapter`, `PostgresAdapter`) takes a `TenantContext` and typed arguments and
  returns pydantic models. It knows nothing about MCP.
- Tool modules (`github_tools.py`, `postgres_tools.py`) resolve the organization from the token or the
  STDIO binding, call the adapter, and map `IntegrationError` to an MCP tool error.
- `INTEGRATIONS` in `mcp/server/app.py` maps an integration name to its adapter factory and its tool,
  resource and prompt registration.
- The PostgreSQL adapter parses each query with sqlglot, allows a single `SELECT` without forbidden
  functions, and runs it in a read-only transaction with a statement timeout and a row limit.

## Consequences

- Adapters are unit tested with a fake HTTP transport or a real database, without MCP.
- A new integration is an adapter, a tool module, and one `INTEGRATIONS` entry.

## Security implications

Tenant checks live in the adapter, next to the call they protect, so every tool goes through them.
The PostgreSQL integration relies on both the SQL check and the database login's read-only grants.

## Operational implications

Each integration runs as its own MCP server process with its own credentials and can be scaled or
disabled separately.
