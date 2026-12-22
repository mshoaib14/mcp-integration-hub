"""Opens an MCP ``Client`` for a registered server, over the right transport.

Remote servers use Streamable HTTP through the egress-guarded HTTP client.
Local servers use STDIO, and only commands on the operator's allowlist can be
launched: the hub never runs a shell or a command chosen by an API caller.
"""

from collections.abc import AsyncIterator, Mapping
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass
from typing import Any, Protocol
from uuid import UUID

import httpx2
from mcp import Client, StdioServerParameters
from mcp.client.stdio import get_default_environment
from mcp.client.streamable_http import streamable_http_client
from mcp_types import Implementation

from mcp_hub.core.exceptions import InvalidInputError, UnsafeTargetError
from mcp_hub.domain.servers.models import ServerConfiguration, Transport
from mcp_hub.security.ssrf.egress import EgressPolicy, guarded_transport

CLIENT_INFO = Implementation(name="mcp-integration-hub", version="0.1.0")
SSE_READ_TIMEOUT_SECONDS = 300.0
AUTH_REJECTION_STATUSES = frozenset({401, 403})


class ResponseObserver:
    """Remembers an authorization rejection, which the SDK reports only as a generic error."""

    def __init__(self) -> None:
        self.auth_rejected = False

    async def __call__(self, response: httpx2.Response) -> None:
        if response.status_code in AUTH_REJECTION_STATUSES:
            self.auth_rejected = True


@dataclass(frozen=True)
class ConnectionTarget:
    organization_id: UUID
    server_id: UUID
    slug: str
    transport: Transport
    endpoint: str | None
    configuration: ServerConfiguration
    auth: httpx2.Auth | None = None


class ClientFactory(Protocol):
    def validate(self, transport: Transport, endpoint: str | None, configuration: ServerConfiguration) -> None: ...

    def open(self, target: ConnectionTarget, observer: ResponseObserver) -> AbstractAsyncContextManager[Client]: ...


class TransportClientFactory:
    def __init__(
        self,
        *,
        egress_policy: EgressPolicy,
        allowed_stdio_commands: list[str],
        connect_timeout_seconds: float,
    ) -> None:
        self._egress_policy = egress_policy
        self._allowed_stdio_commands = frozenset(allowed_stdio_commands)
        self._connect_timeout = connect_timeout_seconds

    def validate(self, transport: Transport, endpoint: str | None, configuration: ServerConfiguration) -> None:
        """Check a registration before it is stored, so unsafe targets never reach the database."""
        if transport is Transport.STREAMABLE_HTTP:
            if not endpoint:
                raise InvalidInputError("streamable_http servers need an endpoint")
            self._egress_policy.validate_url(endpoint)
        elif configuration.stdio_command not in self._allowed_stdio_commands:
            raise UnsafeTargetError("stdio command is not on the operator allowlist")

    @asynccontextmanager
    async def open(self, target: ConnectionTarget, observer: ResponseObserver) -> AsyncIterator[Client]:
        self.validate(target.transport, target.endpoint, target.configuration)
        if target.transport is Transport.STREAMABLE_HTTP:
            assert target.endpoint is not None
            timeout = httpx2.Timeout(self._connect_timeout, read=SSE_READ_TIMEOUT_SECONDS)
            async with (
                httpx2.AsyncClient(
                    transport=guarded_transport(self._egress_policy),
                    auth=target.auth,
                    timeout=timeout,
                    follow_redirects=False,
                    event_hooks={"response": [observer]},
                ) as http_client,
                Client(
                    streamable_http_client(target.endpoint, http_client=http_client, keep_open_on_network_error=True),
                    client_info=CLIENT_INFO,
                ) as client,
            ):
                yield client
        else:
            parameters = StdioServerParameters(
                command=str(target.configuration.stdio_command),
                args=target.configuration.stdio_args,
                env=_stdio_environment(target.configuration.stdio_env),
            )
            async with Client(parameters, client_info=CLIENT_INFO) as client:
                yield client


def _stdio_environment(extra: Mapping[str, str]) -> dict[str, str]:
    # Only the SDK's safe inherited variables plus the non-secret values the operator configured.
    return {**get_default_environment(), **extra}


class InProcessClientFactory:
    """Connects to ``MCPServer`` instances in the same process. Used by tests and local runs."""

    def __init__(self, servers: Mapping[str, Any]) -> None:
        self._servers = dict(servers)

    def validate(self, transport: Transport, endpoint: str | None, configuration: ServerConfiguration) -> None:
        return None

    @asynccontextmanager
    async def open(self, target: ConnectionTarget, observer: ResponseObserver) -> AsyncIterator[Client]:
        server = self._servers.get(target.slug)
        if server is None:
            raise UnsafeTargetError(f"no in-process server named '{target.slug}'")
        async with Client(server, client_info=CLIENT_INFO) as client:
            yield client
