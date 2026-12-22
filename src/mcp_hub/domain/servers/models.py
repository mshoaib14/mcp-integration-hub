"""MCP server registrations and their connection life cycle."""

from enum import StrEnum

from pydantic import BaseModel, Field

from mcp_hub.domain.state_machine import TransitionTable
from mcp_hub.domain.tools.models import PermissionLevel


class Transport(StrEnum):
    STREAMABLE_HTTP = "streamable_http"
    STDIO = "stdio"


class ConnectionState(StrEnum):
    DISCONNECTED = "DISCONNECTED"
    CONNECTING = "CONNECTING"
    CONNECTED = "CONNECTED"
    AUTH_REQUIRED = "AUTH_REQUIRED"
    DEGRADED = "DEGRADED"
    FAILED = "FAILED"
    DISCONNECTING = "DISCONNECTING"


_S = ConnectionState

CONNECTION_TRANSITIONS = TransitionTable[ConnectionState](
    "connection",
    {
        _S.DISCONNECTED: frozenset({_S.CONNECTING}),
        _S.CONNECTING: frozenset({_S.CONNECTED, _S.AUTH_REQUIRED, _S.FAILED, _S.DISCONNECTING}),
        _S.CONNECTED: frozenset({_S.DEGRADED, _S.FAILED, _S.AUTH_REQUIRED, _S.DISCONNECTING}),
        _S.DEGRADED: frozenset({_S.CONNECTED, _S.FAILED, _S.AUTH_REQUIRED, _S.DISCONNECTING}),
        _S.AUTH_REQUIRED: frozenset({_S.CONNECTING, _S.DISCONNECTING}),
        _S.FAILED: frozenset({_S.CONNECTING, _S.DISCONNECTING}),
        _S.DISCONNECTING: frozenset({_S.DISCONNECTED}),
    },
)


class ServerConfiguration(BaseModel):
    """Operator-owned settings for one registered server.

    ``tool_permissions`` is the security classification of each tool. It is set
    by the operator, never derived from the server's own annotations, and any
    tool missing from it is treated as ``WRITE``.
    """

    stdio_command: str | None = None
    stdio_args: list[str] = Field(default_factory=list)
    stdio_env: dict[str, str] = Field(default_factory=dict, description="Non-secret values only.")
    tool_permissions: dict[str, PermissionLevel] = Field(default_factory=dict)
    tool_timeouts_seconds: dict[str, float] = Field(default_factory=dict)
    idempotent_tools: list[str] = Field(default_factory=list)
    max_concurrent_calls: int | None = Field(default=None, ge=1, le=64)
    reject_unknown_arguments: bool = True


class CredentialKind(StrEnum):
    BEARER = "bearer"
    OAUTH_CLIENT_CREDENTIALS = "oauth_client_credentials"
