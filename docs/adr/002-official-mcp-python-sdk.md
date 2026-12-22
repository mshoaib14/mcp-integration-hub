# ADR-002: Official MCP Python SDK adoption

- **Status:** Accepted
- **Date:** 2026-12-22

## Context

The hub is both an MCP client (to registered servers) and an MCP server author (GitHub, PostgreSQL).
The protocol covers JSON-RPC framing, capability negotiation, transports, structured tool output and
OAuth discovery.

## Problem

Which implementation of the protocol should the project depend on?

## Options considered

1. **Implement the protocol by hand.** Full control, but every specification change becomes our work.
2. **A third-party framework.** Extra features, but one more party between us and the specification.
3. **The official Python SDK** (`mcp`, pinned at 2.4.0 in `uv.lock`).

## Decision

Option 3. Servers use `MCPServer`; the hub uses `mcp.Client` over the SDK's Streamable HTTP and
STDIO transports, and the SDK's `BearerAuth` and `ClientCredentialsAuth`. SDK details are kept in the
`mcp_hub.mcp` package; the application layer sees `ServerConnection` and plain results.

## Consequences

- The SDK reports a non-2xx HTTP answer as a generic protocol error. The hub adds an HTTP event hook
  (`ResponseObserver`) to tell an authentication rejection (401, 403) apart from other failures.
- An SDK client must be entered and exited in the same task, so each connection runs in its own
  long-lived task.
- SDK deprecation warnings fail the test suite, so an upgrade surfaces them at once.
- Interoperability tests connect the hub's client to the SDK servers over both transports.

## Security implications

Token verification on the servers goes through the SDK's `TokenVerifier` protocol, backed by the
hub's own verifier (issuer, audience, expiry, algorithm allowlist). The SDK's OAuth client performs
protected resource discovery and sends the RFC 8707 `resource` parameter.

## Operational implications

SDK upgrades go through the lockfile and must pass the interoperability tests.
