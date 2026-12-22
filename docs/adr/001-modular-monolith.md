# ADR-001: Modular monolith architecture

- **Status:** Accepted
- **Date:** 2026-12-22

## Context

The hub has several concerns: an HTTP API, a registry of servers and tools, an execution gateway,
a policy engine with approvals, an audit trail, and MCP client connections. It also ships two MCP
servers (GitHub and PostgreSQL). One person builds and runs it.

## Problem

How should these concerns be split into deployable units without paying for distribution the
project does not need, and without letting the code turn into one tangle?

## Options considered

1. **Microservices**: registry, gateway, policy and audit as separate services. Clear ownership, but
   network calls, distributed transactions and four deployments for one developer.
2. **Single package with no internal boundaries.** Fastest to start; hard to test and to change later.
3. **Modular monolith**: one hub process with enforced layers, and the integration MCP servers as
   separate processes.

## Decision

Option 3. The hub is one Python package and one API process with layers that depend inward:
`api` → `application` → `domain`. `security`, `mcp`, `integrations` and `infrastructure` sit behind
small interfaces (`ClientFactory`, `RateLimiter`, `SigningKeyResolver`, `CredentialStore`). The GitHub
and PostgreSQL MCP servers run as their own processes (`apps/mcp_server`) because they are MCP servers
in their own right and hold the integration credentials.

## Consequences

- One deployment for the hub; one image for every process.
- The domain layer (state machines, policy models) has no I/O and is unit tested directly.
- MCP sessions live in the memory of the API process that opened them; each replica reconnects on demand.
- Splitting a module out later means replacing an in-process call with a network call at an interface
  that already exists.

## Security implications

Integration credentials (the GitHub token, the PostgreSQL reader login) live only in the MCP server
processes. The hub holds references to the credentials it uses to reach those servers, never the
integration credentials themselves.

## Operational implications

API replicas scale horizontally; shared state is in PostgreSQL, and rate limit counters are in Redis.
A running tool call can be cancelled only on the replica that runs it.
