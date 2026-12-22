# ADR-005: Tenant isolation strategy

- **Status:** Accepted
- **Date:** 2026-12-22

## Context

Every organization's servers, tools, policies, executions, approvals and audit events share one
PostgreSQL database. The integrations reach outside systems on behalf of an organization.

## Problem

How is one organization kept from reading or changing another's data, even when application code
has a bug?

## Options considered

1. **A database per tenant.** Strong isolation; heavy to run and migrate for many tenants.
2. **A schema per tenant.** Similar cost, with search-path pitfalls.
3. **Shared tables with `organization_id` filters in application code.** Cheap; one forgotten filter leaks data.
4. **Shared tables with forced row-level security**, plus filters in code.

## Decision

Option 4.
- Every tenant table has `organization_id` and a row security policy comparing it with
  `current_setting('app.current_organization', true)`. Row security is **forced**, so it applies to
  the table owner too.
- The API connects as `mcp_hub_app`: not the owner, `NOBYPASSRLS`. Migrations run as `mcp_hub_owner`.
- Each unit of work opens `Database.tenant_session(organization_id)`, which sets the organization with
  `set_config(..., true)` for that transaction only, so a pooled connection never carries it over.
- Organizations are created by the operator role, not through the API.
- Integrations: `config/tenants.json` binds each organization to its GitHub owners and its PostgreSQL
  schema. The GitHub adapter refuses other owners; the PostgreSQL adapter pins `search_path` to the
  organization's schema and runs with a read-only login.

## Consequences

- A query without the setting returns no rows instead of every row.
- Tests check isolation against a real PostgreSQL: another organization's rows are invisible, cannot
  be written, and a missing setting returns nothing.

## Security implications

Isolation is enforced below the application. A bug in a service filter does not leak data unless
the runtime role is also changed. The runtime role's privileges belong in deployment checks.

## Operational implications

Adding a tenant table means adding it to the row security migration. Database roles and grants are
part of the deployment, not of the application.
