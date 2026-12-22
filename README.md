# MCP Integration Hub

One gateway in front of all your [MCP](https://modelcontextprotocol.io) servers, shared safely by
many organizations.

Teams register their MCP servers once. After that, every tool call goes through the hub: it checks
who is calling and what the policy says, validates the arguments, waits for a second person on risky
writes, and keeps a record nobody can edit. One organization can never see another's servers, calls
or data.

Two MCP servers come with it, built on the official Python SDK: GitHub, and a read-only PostgreSQL server.

## What you get

- Register Streamable HTTP or STDIO servers; tools are discovered and their schemas tracked, so a
  changed tool is caught before anyone calls it.
- Policies per tool, server and user. Nothing runs unless a rule allows it, and a deny always wins.
- Approvals for writes, tied to the exact arguments. Nobody approves their own request.
- Reads are retried on timeouts; writes never are. If a write's answer is lost, the call is marked
  `UNKNOWN_OUTCOME` instead of being sent twice.
- Tenant isolation in PostgreSQL itself (forced row-level security), not just in application code.
- Calls to private networks and cloud metadata endpoints are blocked, DNS rebinding included.
- An append-only audit trail, JSON logs with secrets redacted, and OpenTelemetry traces and metrics.

## Architecture

```mermaid
flowchart LR
    client[API client] -->|OAuth token| api[Hub API]
    api --> gateway[Execution gateway]
    gateway --> policy[Policies and approvals]
    gateway --> connections[MCP connections]
    connections -->|OAuth client credentials| github[GitHub MCP server]
    connections -->|OAuth client credentials| postgres[PostgreSQL MCP server]
    api --> db[(PostgreSQL)]
    gateway --> redis[(Redis)]
    api -. OTLP .-> otel[OpenTelemetry] --> jaeger[Jaeger]
```

Design notes are in [docs/architecture](docs/architecture/overview.md) and the [ADRs](docs/adr/README.md).

## Run it

```bash
docker compose up --build -d
docker compose exec api python scripts/walkthrough.py
```

The walkthrough registers both servers and runs through the main cases:

```text
== Read calls go straight through
   github.get_repository: SUCCEEDED {'full_name': 'modelcontextprotocol/python-sdk', ...}
   postgres.execute_read_query: [['Fabrikam', 20], ['Northwind', 20], ['Contoso', 20]]

== Refused by the policy, the scopes and the integration servers
   SQL write through the read tool: FAILED: Error executing tool execute_read_query: only read-only SELECT queries are allowed
   GitHub owner outside the tenant: FAILED: Error executing tool list_repositories: owner 'python' is not available to this organization
   write with a read-only token: token lacks scope tools:write

== A write waits for a second person
   github.create_issue: AWAITING_APPROVAL
   alice approves her own request: the requester cannot approve or reject their own request
```

API docs are at http://localhost:8000/docs, traces at http://localhost:16686 and metrics at
http://localhost:8889/metrics.

The approval step rejects the issue by default. To let it go through and open a real issue, add your
GitHub owner to `config/tenants.json`, set `TENANTS_FILE=config/tenants.json` and `GITHUB_TOKEN` in
`.env`, and run the walkthrough with `WALKTHROUGH_WRITE_REPOSITORY=<owner>/<repo>`.

## Use the MCP servers on their own

Add one to any MCP client (Claude Desktop shown):

```json
{
  "mcpServers": {
    "github": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/mcp-integration-hub", "mcp-hub-server", "--integration", "github"],
      "env": {
        "MCP_SERVER_STDIO_ORGANIZATION_ID": "11111111-1111-4111-8111-111111111111",
        "MCP_SERVER_TENANTS_FILE": "config/tenants.example.json"
      }
    }
  }
}
```

| Server | Tools | Resources | Prompts |
|---|---|---|---|
| GitHub | `list_repositories`, `get_repository`, `list_issues`, `get_pull_request`, `create_issue` | `github://repos/{owner}/{repo}` | `triage_open_issues` |
| PostgreSQL | `list_tables`, `describe_table`, `execute_read_query` | `postgres://tables`, `postgres://tables/{table}` | `explore_table` |

With `--transport http` they serve Streamable HTTP, and every request needs a bearer token issued for
that server's URL.

## Development

```bash
uv sync
uv run ruff format --check . && uv run ruff check . && uv run mypy
uv run pytest
```

The database and Redis tests run when these are set (needs the roles from `scripts/init-db.sql`;
[CI](.github/workflows/ci.yml) has the full setup):

```bash
export MCP_HUB_TEST_DATABASE_URL=postgresql+asyncpg://mcp_hub_app:mcp_hub_app@localhost:5432/mcp_hub_test
export MCP_HUB_TEST_OWNER_DATABASE_URL=postgresql+asyncpg://mcp_hub_owner:mcp_hub_owner@localhost:5432/mcp_hub_test
export MCP_HUB_TEST_READER_DSN=postgresql://mcp_hub_reader:mcp_hub_reader@localhost:5432/mcp_hub_test
export MCP_HUB_TEST_REDIS_URL=redis://localhost:6379/0
```

## Docs

[Architecture](docs/architecture/overview.md) ·
[ADRs](docs/adr/README.md) ·
[Threat model](docs/security/threat-model.md) ·
[API](docs/api/README.md) ·
[Operations](docs/operations/runbook.md)

## License

[MIT](LICENSE)
