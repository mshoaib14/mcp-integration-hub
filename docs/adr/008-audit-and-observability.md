# ADR-008: Audit and observability strategy

- **Status:** Accepted
- **Date:** 2026-12-22

## Context

Operators need to answer two kinds of questions: *who did what, and was it allowed* (audit), and
*what is slow or failing right now* (observability).

## Problem

Where does each kind of record live, and how are secrets kept out of both?

## Options considered

1. **Logs only.** One stream, but logs are not tamper-evident and are not queryable per tenant.
2. **An audit table, plus logs, traces and metrics through OpenTelemetry.**

## Decision

Option 2.
- `audit_events` is a tenant table that the runtime role can insert into and read, never update or
  delete; triggers refuse `UPDATE`, `DELETE` and `TRUNCATE` for every role. Event names are one enum.
- Logs are JSON with a correlation id per request (`X-Correlation-ID`, generated when absent). The id is
  stored on the execution, set on the trace span, and sent to the MCP server in the request metadata.
- OpenTelemetry traces and metrics (calls by outcome, duration, connection failures, authentication
  failures, authorization denials, retries, timeouts, active connections) are exported over OTLP.
- Redaction removes secret-looking keys and values (tokens, keys, connection string passwords) from
  logs, stored inputs and outputs, and error messages. Stored output is capped at 64 KiB.

## Consequences

- A tenant can read its own audit trail through the API; nothing can change it.
- A trace shows the API request, the gateway's `tool.execute` span and the SDK's MCP request span.

## Security implications

Span attributes carry ids, names and outcomes only, never arguments or tokens. Policy decisions and
denials are audited, so a later security tool can consume them.

## Operational implications

The compose stack runs an OpenTelemetry collector, Jaeger for traces and a Prometheus endpoint for
metrics. With no exporter configured the hub still creates trace ids for correlation.
