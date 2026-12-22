# API

Base path `/api/v1`. Interactive docs at `/docs`, schema at `/openapi.json`.
Every request carries `Authorization: Bearer <token>`. The organization comes from the token's
`org_id` claim, and permissions from its `scope` claim.

| Scope | Allows |
|---|---|
| `hub:read` | Read servers, tools, executions, approvals, policies |
| `hub:manage` | Register servers, connect, discover, manage policies |
| `tools:read` / `tools:write` / `tools:admin` | Run tools at that permission level |
| `approvals:decide` | Approve or reject a held call |
| `audit:read` | Read the audit trail |

## Endpoints

| Method | Path | |
|---|---|---|
| `POST` `GET` | `/servers` | Register, list |
| `GET` `PATCH` `DELETE` | `/servers/{id}` | Read, update, remove |
| `POST` | `/servers/{id}/connect`, `/disconnect` | Open or close the connection |
| `GET` | `/servers/{id}/health` | Connection state and last error |
| `POST` | `/servers/{id}/discover` | Sync tools; returns added, changed, restored, removed, rejected |
| `GET` | `/servers/{id}/tools`, `/tools/{id}` | Tools with the caller's access decision |
| `POST` `GET` | `/executions` | Run a tool, list runs (filter `execution_status`) |
| `GET` | `/executions/{id}` | One run |
| `POST` | `/executions/{id}/cancel` | Cancel |
| `GET` | `/approvals`, `/approvals/{id}` | Held calls |
| `POST` | `/approvals/{id}/approve`, `/reject` | Decide (not the requester) |
| `GET` `POST` `PATCH` `DELETE` | `/policies` | Policy documents |
| `GET` | `/audit-events` | Audit trail, newest first |

`/healthz` (process up) and `/readyz` (database reachable) need no token.

## Register a server

```json
POST /api/v1/servers
{
  "slug": "github",
  "name": "GitHub",
  "transport": "streamable_http",
  "endpoint": "https://mcp.example.com/mcp",
  "configuration": {"tool_permissions": {"get_repository": "READ_ONLY", "create_issue": "WRITE"}},
  "credential": {
    "kind": "oauth_client_credentials",
    "reference": "env:ACME_GITHUB",
    "issuer": "https://login.example.com",
    "client_id": "acme-github",
    "scopes": ["mcp:invoke"]
  }
}
```

`reference` names where the secret lives (`env:NAME` reads `MCP_HUB_SECRET_NAME`, or
`file:/run/secrets/<name>`). The secret itself is never sent to or stored by the API.
Tools missing from `tool_permissions` are treated as `WRITE`.

## Policies

```json
POST /api/v1/policies
{
  "name": "default",
  "definition": {
    "rules": [
      {"id": "reads", "effect": "allow", "tools": ["github.get_*", "postgres.*"], "max_permission": "READ_ONLY"},
      {"id": "issues", "effect": "require_approval", "tools": ["github.create_issue"]},
      {"id": "no-deletes", "effect": "deny", "tools": ["github.delete_*"]}
    ]
  }
}
```

Rules match on tool globs, and optionally on `servers` (slugs) and `users` (subjects). No match means deny.

## Run a tool

```json
POST /api/v1/executions
{"tool": "github.get_repository", "arguments": {"owner": "acme", "repo": "api"}, "idempotency_key": "release-42-lookup"}
```

| Answer | Meaning |
|---|---|
| `201` | Finished: `SUCCEEDED`, `FAILED` or `UNKNOWN_OUTCOME` |
| `202` | Held for approval (`AWAITING_APPROVAL`) |
| `403` | Refused by scope or policy (stored and audited) |
| `422` | Arguments don't match the tool's schema |
| `429` | Organization rate limit reached |

Sending the same `idempotency_key` again returns the first execution.

## Errors

Every error has one shape:

```json
{"error": {"category": "authorization", "message": "token lacks scope tools:write", "details": {}}}
```

The response header `X-Correlation-ID` (sent back, or generated) ties the request to its logs, trace and execution.
