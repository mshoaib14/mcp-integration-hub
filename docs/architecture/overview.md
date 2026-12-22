# Architecture overview

The hub sits between API clients and MCP servers. Clients never talk to an MCP server directly: every
tool call goes through the hub's execution gateway, which authenticates the caller, applies the
organization's policy, validates the arguments, calls the tool over a connection the hub owns, and
records the result.

## Processes

| Process | Entry point | Holds |
|---|---|---|
| Hub API | `apps/api/main.py` (`uvicorn apps.api.main:app`) | MCP client connections, the gateway, references to server credentials |
| GitHub MCP server | `mcp-hub-server --integration github` | GitHub token (optional), tenant bindings |
| PostgreSQL MCP server | `mcp-hub-server --integration postgres` | read-only database login, tenant bindings |
| Migration job | `alembic upgrade head` | schema owner login |
| Development identity provider | `apps/dev_idp/main.py` | a signing key generated at startup (local development) |

PostgreSQL is the system of record. Redis holds rate limit counters only ([ADR-009](../adr/009-postgresql-and-redis.md)).

## Layers

```text
api ──────────► application ──────────► domain
                    │                      ▲
                    ├──► security ─────────┤
                    ├──► mcp ──────────────┤
                    └──► infrastructure ───┘
integrations ◄── mcp/server (the bundled MCP servers)
```

| Package | Responsibility | Depends on |
|---|---|---|
| `domain` | Models, enums and transition tables. No I/O. | nothing |
| `security` | Token verification, principal and scopes, policy engine, redaction, SSRF guard | `domain`, `core` |
| `mcp` | Client connections and transports, registry sync, the MCP servers | `domain`, `security`, `integrations` |
| `integrations` | GitHub and PostgreSQL adapters, tenant bindings. No MCP imports. | `core` |
| `infrastructure` | Database sessions and repositories, Redis limiter, credential store, telemetry | `domain`, `core` |
| `application` | Services that combine the above into use cases | all of the above |
| `api` | FastAPI routes, request context, error shape | `application` |
| `core` | Settings, exceptions, logging, named constants | nothing |

## A tool call, step by step

```mermaid
sequenceDiagram
    participant C as API client
    participant A as Hub API
    participant G as Execution gateway
    participant DB as PostgreSQL
    participant S as MCP server

    C->>A: POST /api/v1/executions (bearer token)
    A->>A: verify token, build principal, set correlation id
    A->>G: submit(tool, arguments, idempotency key)
    G->>DB: replay? (idempotency key per organization)
    G->>DB: load tool, server, policies (tenant session)
    G->>G: rate limit, validate arguments against the stored schema
    G->>G: evaluate policy (scope, then deny > approval > allow)
    alt requires approval
        G->>DB: AWAITING_APPROVAL + approval bound to an arguments digest
        A-->>C: 202 Accepted
    else allowed
        G->>DB: RUNNING
        G->>S: tools/call over the server's connection (its own credential)
        S-->>G: result or error
        G->>DB: SUCCEEDED / FAILED / UNKNOWN_OUTCOME, redacted output, audit event
        A-->>C: 201 Created with the execution
    end
```

Denied calls are stored as `FAILED` with an authorization error and audited, and the API answers 403.

## State machines

**Execution** ([ADR-007](../adr/007-execution-state-machine.md)):

```mermaid
stateDiagram-v2
    [*] --> PENDING
    PENDING --> VALIDATING
    VALIDATING --> AUTHORIZING
    AUTHORIZING --> AWAITING_APPROVAL
    AUTHORIZING --> RUNNING
    AWAITING_APPROVAL --> RUNNING: approved
    RUNNING --> SUCCEEDED
    RUNNING --> FAILED
    RUNNING --> UNKNOWN_OUTCOME: write lost its answer
    PENDING --> CANCELLED
    PENDING --> FAILED
    VALIDATING --> CANCELLED
    AUTHORIZING --> CANCELLED
    AWAITING_APPROVAL --> CANCELLED
    RUNNING --> CANCELLED
    VALIDATING --> FAILED
    AUTHORIZING --> FAILED
    AWAITING_APPROVAL --> FAILED: rejected or no longer allowed
```

**Connection**: `DISCONNECTED → CONNECTING → CONNECTED`, with `AUTH_REQUIRED` (the server refused the
credential), `DEGRADED` (calls failing on an open session), `FAILED` and `DISCONNECTING`. The table is
`CONNECTION_TRANSITIONS` in `domain/servers/models.py`.

## Data model

| Table | Purpose |
|---|---|
| `organizations` | Tenants. Created by the operator role only. |
| `users` | Subjects seen in tokens, per organization. |
| `mcp_servers`, `server_credentials` | Registered servers; credential references, never values. |
| `mcp_tools` | Discovered tools with identifier, schemas, fingerprint, permission and availability. |
| `authorization_policies` | Policy documents (rules as JSON, validated by `PolicyDocument`). |
| `execution_records` | One row per call: status, policy decision, arguments digest, redacted input and output, timings. |
| `approval_requests` | Pending and decided approvals, bound to an arguments digest. |
| `audit_events` | Append-only security trail. |

Every table except `organizations` carries `organization_id` under forced row-level security
([ADR-005](../adr/005-tenant-isolation.md)).

## Extending the hub

- **A new integration**: write an adapter in `integrations/<name>/` that takes a `TenantContext`,
  a tool module in `mcp/server/`, and add one entry to `INTEGRATIONS` in `mcp/server/app.py`
  ([ADR-010](../adr/010-integration-adapters.md)).
- **A new audit event**: add it to `AuditEventType`; writers and readers use the enum.
- **A new tenant table**: add `organization_id` and include the table in the row security migration.

## Hooks for other systems

Each execution row stores what an evaluation system needs: tool identifier, input schema (through the
tool), redacted input and output, duration, status and correlation id. Policy decisions and denials
are in the audit trail for a security system to consume. Neither is a dependency of the hub.
