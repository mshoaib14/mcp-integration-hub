# Threat model

What the hub protects, who it protects it from, and which control and test stand behind each threat.
Each control below exists in code and has a test, unless the row says otherwise.

## Assets

- Each organization's data: servers, tools, policies, executions, approvals, audit events.
- Credentials: references to server secrets in the hub; GitHub token and database login in the MCP servers.
- Outside systems the integrations can change (GitHub repositories) or read (tenant database schemas).
- The hub host and its network position (cloud metadata, internal services).

## Actors

| Actor | Can | Wants |
|---|---|---|
| Member of organization A | Hold a valid token for A with some scopes | Reach B's data, or exceed their own scopes |
| Tenant administrator | Register servers and policies for their organization | Use the hub to reach internal networks |
| Malicious or compromised MCP server | Answer tool calls and listings with anything | Escalate a tool's permission, steal tokens, inject instructions |
| Network attacker | Replay or forge tokens, rebind DNS | Act as a user or reach internal services |
| Operator | Configure the deployment | (trusted; mistakes are the risk) |

## Threats and controls

| # | Threat | Control | Where | Test |
|---|---|---|---|---|
| T1 | Forged, expired, wrongly issued or `alg: none` token | Signature through JWKS, issuer, audience, expiry, algorithm allowlist; HMAC and `none` refused, also as configuration | `security/authentication/tokens.py` | `tests/security/test_tokens.py` |
| T2 | A token for the hub replayed against an MCP server, or the reverse | Distinct audiences; servers require tokens issued for their own URL; the user token is never forwarded | `application/services/credentials.py`, `mcp/server/context.py` | `tests/interoperability/` |
| T3 | Organization A reads or writes B's rows | Forced row-level security keyed on a per-transaction setting; runtime role without `BYPASSRLS` | migration `0002`, `infrastructure/database/session.py` | `tests/integration/test_tenant_isolation.py` |
| T4 | Organization A uses an integration against B's GitHub owners or schema | Tenant bindings checked in the adapters; PostgreSQL `search_path` pinned; SQL guard refuses other schemas | `integrations/` | `tests/unit/test_github_adapter.py`, `tests/security/test_sql_guard.py`, `tests/integration/test_postgres_adapter.py` |
| T5 | A member calls a tool above their scope | Scope checked before any rule; deny by default; rule ceilings (`max_permission`) | `security/authorization/policy_engine.py` | `tests/unit/test_policy_engine.py` |
| T6 | A server relabels a write as a read through annotations | Permission comes from the registration; unclassified tools are `WRITE`; annotations are never used for decisions | `mcp/registry/sync.py` | `tests/unit/test_registry_sync.py` |
| T7 | An approval is reused for different arguments, or self-approved | Approval bound to an arguments digest; requester cannot decide; rules re-checked for the requester | `application/services/approvals.py` | `tests/e2e/test_gateway_flow.py` |
| T8 | SSRF: a registered URL points at metadata, loopback or private ranges, or rebinds DNS after the check | URL policy plus a connect-time check of the resolved address; trusted internal hosts are explicit; metadata addresses always refused | `security/ssrf/egress.py` | `tests/security/test_ssrf.py` |
| T9 | A tenant registers a STDIO command to run code on the hub | Operator allowlist; the child gets a minimal environment, not the hub's | `mcp/transports/factory.py` | `tests/security/test_ssrf.py::test_stdio_commands_must_be_allowlisted` |
| T10 | SQL injection or a write through the read tool | sqlglot parse: one `SELECT`, forbidden functions refused; read-only transaction, statement timeout, row limit, read-only login | `integrations/postgres/` | `tests/security/test_sql_guard.py`, `tests/integration/test_postgres_adapter.py` |
| T11 | Secrets leak through logs, stored inputs or outputs, or error messages | Credentials held as references; redaction by key and by value shape; output capped | `security/redaction.py`, `infrastructure/credentials/store.py` | `tests/unit/test_redaction.py`, `tests/security/test_credentials.py` |
| T12 | A credential reference reads arbitrary environment variables or files | `env:` references read only `MCP_HUB_SECRET_*`; `file:` references only inside `/run/secrets` | `infrastructure/credentials/store.py` | `tests/security/test_credentials.py` |
| T13 | A retried write acts twice | Writes never retried; lost answers become `UNKNOWN_OUTCOME`; idempotency keys per organization | `application/services/invocation.py`, `executions.py` | `tests/unit/test_invocation.py` |
| T14 | Audit records changed after the fact | Triggers refuse `UPDATE`, `DELETE`, `TRUNCATE`; runtime role has insert and select only | migration `0002` | `tests/integration/test_tenant_isolation.py::test_audit_events_are_append_only` |
| T15 | A flood of calls from one organization | Per-organization rate limit in Redis; writes refused when Redis is down | `infrastructure/redis/rate_limiter.py` | `tests/integration/test_rate_limiter.py` |
| T16 | Tool output carries instructions aimed at an AI agent (prompt injection) | **Not solved by the hub.** Output is returned as data, redacted and size-capped; consumers must treat it as untrusted | — | — |
| T17 | DNS rebinding against the bundled HTTP MCP servers | `Host` header allowlist through the SDK's transport security settings | `mcp/server/app.py` | `tests/interoperability/` |

## Out of scope

- **The development identity provider** (`apps/dev_idp`) mints user tokens on request when
  `DEV_IDP_ALLOW_USER_TOKENS=true`. It must never be reachable outside a developer's machine.
- **A database superuser** bypasses row-level security. The deployment must never give the runtime
  login superuser or `BYPASSRLS`; a check of `pg_roles` belongs in the deployment's own checks.
- **Prompt injection in tool output** (T16) is a concern for the agent that reads the output.
