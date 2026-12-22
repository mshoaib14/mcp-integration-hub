# Operations

## Deploy

1. Create the roles once per PostgreSQL instance: `scripts/init-db.sql` (set real passwords).
2. Run migrations as the owner: `MCP_HUB_MIGRATION_DATABASE_URL=... alembic upgrade head`.
3. Start the API with the runtime role (`mcp_hub_app`) in `MCP_HUB_DATABASE_URL`, never the owner.
4. Start each MCP server with its own credentials and `MCP_SERVER_RESOURCE_URL` set to its public URL.

Check the runtime role can't bypass row security:

```sql
SELECT rolname, rolsuper, rolbypassrls FROM pg_roles WHERE rolname = 'mcp_hub_app';  -- both false
```

## Configuration

Hub settings use the `MCP_HUB_` prefix (`src/mcp_hub/core/config.py`); MCP server settings use
`MCP_SERVER_` (`src/mcp_hub/mcp/server/settings.py`). The ones to set per environment:

| Setting | Purpose |
|---|---|
| `MCP_HUB_DATABASE_URL`, `MCP_HUB_REDIS_URL` | Stores. Without Redis, rate limits are per replica. |
| `MCP_HUB_AUTH_ISSUER`, `MCP_HUB_AUTH_AUDIENCE` | Token issuer and the hub's audience |
| `MCP_HUB_TRUSTED_INTERNAL_HOSTS` | Internal hostnames servers may live on (metadata addresses stay blocked) |
| `MCP_HUB_ALLOWED_STDIO_COMMANDS` | Commands tenants may register as STDIO servers |
| `MCP_HUB_SECRET_<NAME>` | Secrets referenced by servers as `env:<NAME>` |
| `MCP_HUB_OTEL_EXPORTER_ENDPOINT` | OTLP/HTTP collector |

## Health

- `GET /healthz`: the process is up.
- `GET /readyz`: the database answers. Use this for load balancer checks.
- `GET /api/v1/servers/{id}/health`: one MCP connection's state and last error.

## What to watch

| Metric | Look at it when |
|---|---|
| `mcp_hub.tool.invocations` by status | Failures or `UNKNOWN_OUTCOME` rise |
| `mcp_hub.tool.duration` | Calls slow down |
| `mcp_hub.connection.failures`, `mcp_hub.auth.failures` | A server or its credential breaks |
| `mcp_hub.authorization.denials` | Someone probes tools they can't use |
| `mcp_hub.tool.timeouts`, `mcp_hub.tool.retries` | A server is overloaded |

Find one request end to end by its `X-Correlation-ID`: it is in the logs, on the execution, and a tag
on the trace.

## Common situations

**A server shows `AUTH_REQUIRED`.** The server refused the hub's credential. Check the secret behind
the reference, the issuer and the client id, then `POST /servers/{id}/connect`.

**An execution is `UNKNOWN_OUTCOME`.** A write was sent and the answer was lost. Check the outside
system (for example, whether the issue exists) before running it again. The hub never resends it.

**Redis is down.** Reads continue and are logged; writes are refused with 503 until Redis is back.
Redis holds only rate counters, so restart it empty.

**A tool's schema changed.** Discovery records `tool.schema_changed`. Review the tool's permission
in the server's `tool_permissions` and the policies that match it.

**Rotate a server secret.** Update the secret in the environment or `/run/secrets`. It is read at
each use; no restart needed for bearer tokens. Client-credentials connections pick it up on reconnect.

## Backups

Back up PostgreSQL. `audit_events` is append-only by design; archive it rather than delete it.
Redis needs no backup.
