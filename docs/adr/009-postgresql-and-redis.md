# ADR-009: PostgreSQL and Redis responsibilities

- **Status:** Accepted
- **Date:** 2026-12-22

## Context

The hub needs durable state (registry, policies, executions, approvals, audit) and fast shared
counters for rate limiting across replicas.

## Problem

What belongs in PostgreSQL, what in Redis, and what happens when Redis is down?

## Options considered

1. **Everything in PostgreSQL.** One store; rate limiting would add write load to the main database.
2. **Redis for counters only, PostgreSQL for everything that must be kept.**
3. **Redis also for idempotency keys and approval state.** Faster, but losing Redis would lose decisions.

## Decision

Option 2.
- PostgreSQL holds all state that must survive, including idempotency (a unique constraint per
  organization) and approvals.
- Redis holds per-organization, per-minute rate limit counters, and nothing else.
- When Redis is unreachable, read-only calls go ahead (logged) and writes are refused. Without a Redis
  URL, an in-process limiter is used, which is correct only for a single replica.

## Consequences

- Losing Redis loses only the current minute's counters.
- Redis needs no persistence or backups.

## Security implications

A Redis outage cannot be used to push writes past the rate limit.

## Operational implications

Back up PostgreSQL; Redis can be restarted empty at any time.
