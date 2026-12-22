"""Builds the outbound authentication for one server from its stored credential reference.

Credentials stay bound to the server and the issuer they were registered for.
An incoming user token is never forwarded to an MCP server.
"""

from datetime import UTC, datetime

import httpx2
from mcp.client.oauth import BearerAuth, ClientCredentialsAuth

from mcp_hub.core.exceptions import AuthenticationError, InvalidInputError
from mcp_hub.domain.servers.models import CredentialKind
from mcp_hub.infrastructure.credentials.store import CredentialStore
from mcp_hub.infrastructure.database.models import McpServer, ServerCredential


def _secret(store: CredentialStore, credential: ServerCredential) -> str:
    if credential.expires_at is not None and credential.expires_at <= datetime.now(UTC):
        raise AuthenticationError("the server credential has expired")
    value = store.resolve(credential.credential_reference)
    if value is None:
        raise AuthenticationError("the server credential is not available")
    return value.get_secret_value()


def build_auth(
    server: McpServer,
    credential: ServerCredential | None,
    store: CredentialStore,
    *,
    allow_insecure_http: bool,
) -> httpx2.Auth | None:
    if credential is None:
        return None
    if credential.kind == CredentialKind.BEARER:

        async def current_token() -> str:
            # Read at each request so a rotated secret is picked up without reconnecting.
            return _secret(store, credential)

        return BearerAuth(current_token, allow_insecure_http=allow_insecure_http)
    return _client_credentials(server, credential, store, allow_insecure_http=allow_insecure_http)


def _client_credentials(
    server: McpServer, credential: ServerCredential, store: CredentialStore, *, allow_insecure_http: bool
) -> httpx2.Auth:
    client_id = credential.parameters.get("client_id")
    if not (server.endpoint and credential.issuer and client_id):
        raise InvalidInputError("client credentials need an endpoint, an issuer and a client id")
    return ClientCredentialsAuth(
        server_url=server.endpoint,
        issuer=credential.issuer,
        client_id=str(client_id),
        client_secret=_secret(store, credential),
        scopes=list(credential.parameters.get("scopes", [])),
        allow_insecure_http=allow_insecure_http,
    )


def validate_credential_kind(kind: CredentialKind, transport_has_endpoint: bool) -> None:
    if kind is CredentialKind.OAUTH_CLIENT_CREDENTIALS and not transport_has_endpoint:
        raise InvalidInputError("client credentials apply to remote servers only")
