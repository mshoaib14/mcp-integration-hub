# ADR-004: External OAuth identity provider

- **Status:** Accepted
- **Date:** 2026-12-22

## Context

Users call the hub API, and the hub calls MCP servers on their behalf. MCP's authorization
specification is built on OAuth 2.1, protected resource metadata (RFC 9728) and resource indicators
(RFC 8707), and forbids passing a client's token through to another server.

## Problem

Where do identities and tokens come from, and what does the hub send to an MCP server?

## Options considered

1. **The hub keeps its own user accounts and issues tokens.** One more identity system to secure.
2. **Forward the user's token to MCP servers.** Simple, but it is token passthrough, which the
   specification forbids: a token issued for the hub would be accepted by other services.
3. **An external OAuth 2.1 / OIDC provider for users, and separate credentials per MCP server.**

## Decision

Option 3.
- The hub only verifies tokens: signature through the issuer's JWKS, issuer, audience, expiry with a
  small leeway, and an algorithm allowlist that refuses `none` and HMAC algorithms. The organization
  comes from a configured claim (`org_id`), the permissions from the `scope` claim.
- For each registered server the hub uses its own credential: a bearer token held by reference, or
  OAuth client credentials with the server's URL as the token audience.
- The user's token is never sent to an MCP server.
- `apps/dev_idp` is a local issuer for development and the compose stack.

## Consequences

- Any standard provider works (Auth0, Entra ID, Keycloak, Okta) by changing the issuer.
- Revoking a user is done at the provider; tokens are short-lived.

## Security implications

A stolen user token cannot be replayed against an MCP server, and a server token cannot be used
against the hub (different audiences). Unsafe algorithms are refused before signature checking.

## Operational implications

JWKS responses are cached; key rotation at the provider is picked up when an unknown `kid` arrives.
Secrets referenced by servers are read at the moment of use, so a rotated secret needs no restart.
