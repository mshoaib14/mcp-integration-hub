# ADR-003: Streamable HTTP and STDIO transport strategy

- **Status:** Accepted
- **Date:** 2026-12-22

## Context

MCP defines two current transports: STDIO for a local subprocess, and Streamable HTTP for a remote
server. The older HTTP+SSE transport is deprecated.

## Problem

Which transports does the hub accept for registered servers, and under which rules?

## Options considered

1. **Streamable HTTP only.** Simplest to secure; rules out local tools.
2. **Both, with no extra rules.** Flexible, but a STDIO registration would let any tenant run any
   command on the hub's host.
3. **Both, with STDIO behind an operator allowlist.**

## Decision

Option 3, and no HTTP+SSE.
- **Streamable HTTP** for remote servers. The URL passes the egress policy (ADR-005, threat model).
  Credentials are per server.
- **STDIO** only for commands in `MCP_HUB_ALLOWED_STDIO_COMMANDS` (empty by default). The child process
  gets the SDK's minimal default environment plus the variables registered for that server, never the
  hub's own environment.
- The bundled MCP servers serve both. Over STDIO a server is trusted locally and bound to exactly one
  organization; over HTTP every request needs a bearer token issued for that server's URL, and the
  `Host` header is checked against an allowlist (DNS rebinding protection).

## Consequences

- Local tools are possible, but only ones an operator chose.
- Remote servers are reached only through the guarded HTTP transport.

## Security implications

A STDIO registration is code execution on the hub host, so tenants cannot add commands; only the
operator can. Hub secrets never reach a child process through inherited environment variables.

## Operational implications

STDIO servers run as child processes of the API replica that connected them. HTTP servers are
deployed and scaled on their own.
