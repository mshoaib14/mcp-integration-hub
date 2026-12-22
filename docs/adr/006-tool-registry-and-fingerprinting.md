# ADR-006: Tool registry and schema fingerprinting

- **Status:** Accepted
- **Date:** 2026-12-22

## Context

A registered server's tools can change at any time: added, removed, or given a different schema.
Policies and approvals refer to tools by name.

## Problem

How does the hub name tools, notice changes, and stop a changed tool from being called under an
old decision?

## Options considered

1. **Trust the live listing at call time.** No stored state; no change history, and policies cannot
   be reviewed ahead of time.
2. **Store tools and replace them on each discovery.** History is lost and ids change.
3. **Store tools with a stable internal identifier and a schema fingerprint**, and compare on each discovery.

## Decision

Option 3.
- Internal identifier: `<server slug>.<tool name>`. The MCP tool name is never rewritten.
- Fingerprint: SHA-256 of the canonical JSON of the input and output schemas.
- Discovery produces a plan (`added`, `changed`, `restored`, `removed`, `unchanged`, `rejected`).
  A changed fingerprint records `tool.schema_changed`. A removed tool is marked unavailable, not
  deleted, so its executions keep their history.
- Input schemas are validated as JSON Schema before a tool is accepted; an invalid schema is rejected.
- Each tool's permission level comes from the server's registration (`tool_permissions`). A tool with
  no classification is treated as `WRITE`. Tool annotations from the server are stored for display
  and never used for a security decision.

## Consequences

- Policies can be written against identifiers and reviewed before a call.
- Arguments are validated against the stored schema before a call, so a schema change takes effect
  only after a discovery.

## Security implications

A server cannot make a write look like a read by changing its annotations, and an unclassified
tool needs the write scope and an explicit rule.

## Operational implications

Discovery runs on request (`POST /servers/{id}/discover`). The result is audited.
