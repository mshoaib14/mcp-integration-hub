# ADR-007: Execution state machine

- **Status:** Accepted
- **Date:** 2026-12-22

## Context

A tool call can be refused, held for approval, time out, lose its connection or be cancelled. For a
write, a lost answer does not tell us whether the server acted.

## Problem

How is every call's progress recorded so that it is always clear what happened, and nothing is
done twice?

## Options considered

1. **A status column set freely by the code.** Easy, but any transition is possible.
2. **An explicit transition table checked on every move**, with a state for uncertain outcomes.

## Decision

Option 2. States: `PENDING → VALIDATING → AUTHORIZING → (AWAITING_APPROVAL) → RUNNING →
SUCCEEDED | FAILED | CANCELLED | UNKNOWN_OUTCOME`. Any move not in the table raises an error.
- Arguments are validated against the tool's schema before authorization.
- Only safe calls (read-only, or declared idempotent) are retried, with a bounded count.
- A write that times out or loses its connection after being sent ends in `UNKNOWN_OUTCOME` and is
  never resent.
- An optional idempotency key, unique per organization, returns the earlier execution instead of a new one.
- An approval stores a digest of the exact arguments. On approval the digest is checked, the requester
  cannot approve their own call, and the policy rules are evaluated again for the requester.

## Consequences

- Every execution row tells its full story: status, timings, attempts, policy decision, redacted input and output.
- An operator must resolve `UNKNOWN_OUTCOME` by checking the outside system.

## Security implications

Approval cannot be stretched to different arguments, and a policy tightened after a request was
made is applied when it is approved.

## Operational implications

`UNKNOWN_OUTCOME` executions are listed through the API; the runbook says how to resolve them.
