"""Error types shared by every layer.

Each error carries a stable ``category`` that ends up in API responses, audit
events and metrics. Messages are written for callers and never include secrets
or stack traces.
"""

from enum import StrEnum


class ErrorCategory(StrEnum):
    VALIDATION = "validation"
    AUTHENTICATION = "authentication"
    AUTHORIZATION = "authorization"
    NOT_FOUND = "not_found"
    CONFLICT = "conflict"
    RATE_LIMITED = "rate_limited"
    UNSAFE_TARGET = "unsafe_target"
    CONNECTION = "connection"
    PROTOCOL = "protocol"
    TIMEOUT = "timeout"
    TOOL_ERROR = "tool_error"
    UNKNOWN_OUTCOME = "unknown_outcome"
    DEPENDENCY_UNAVAILABLE = "dependency_unavailable"
    INTERNAL = "internal"


class HubError(Exception):
    category: ErrorCategory = ErrorCategory.INTERNAL
    status_code: int = 500

    def __init__(self, message: str, *, details: dict[str, object] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}


class InvalidInputError(HubError):
    category = ErrorCategory.VALIDATION
    status_code = 422


class AuthenticationError(HubError):
    category = ErrorCategory.AUTHENTICATION
    status_code = 401


class AccessDeniedError(HubError):
    category = ErrorCategory.AUTHORIZATION
    status_code = 403


class NotFoundError(HubError):
    category = ErrorCategory.NOT_FOUND
    status_code = 404


class ConflictError(HubError):
    category = ErrorCategory.CONFLICT
    status_code = 409


class RateLimitedError(HubError):
    category = ErrorCategory.RATE_LIMITED
    status_code = 429


class UnsafeTargetError(HubError):
    category = ErrorCategory.UNSAFE_TARGET
    status_code = 422


class ConnectionFailedError(HubError):
    category = ErrorCategory.CONNECTION
    status_code = 502


class ProtocolError(HubError):
    category = ErrorCategory.PROTOCOL
    status_code = 502


class ExecutionTimeoutError(HubError):
    category = ErrorCategory.TIMEOUT
    status_code = 504


class DependencyUnavailableError(HubError):
    category = ErrorCategory.DEPENDENCY_UNAVAILABLE
    status_code = 503


class InvalidStateTransitionError(HubError):
    category = ErrorCategory.CONFLICT
    status_code = 409
