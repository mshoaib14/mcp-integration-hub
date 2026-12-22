"""Sends one tool call and turns whatever happens into an ``Outcome``.

Retries happen only for calls marked safe (read-only or declared idempotent).
A write that times out or loses its connection after being sent ends in
``UNKNOWN_OUTCOME``: the server may have acted, so the hub never resends it.
"""

import json
from dataclasses import dataclass
from typing import Any

from mcp.shared.exceptions import ConnectionClosedError, MCPError, RequestTimeoutError
from mcp_types import CallToolResult, TextContent
from pydantic import ValidationError

from mcp_hub.core.constants import MAX_STORED_OUTPUT_BYTES
from mcp_hub.core.exceptions import ErrorCategory
from mcp_hub.domain.executions.models import ExecutionStatus
from mcp_hub.mcp.client.connection import ServerConnection
from mcp_hub.security.redaction import redact, redact_text

MAX_ERROR_MESSAGE_LENGTH = 500


@dataclass(frozen=True)
class CallPlan:
    tool_name: str
    arguments: dict[str, Any]
    timeout_seconds: float
    safe_to_retry: bool
    max_attempts: int
    meta: dict[str, Any]


@dataclass(frozen=True)
class Outcome:
    status: ExecutionStatus
    attempts: int
    output: dict[str, Any] | None = None
    error_category: ErrorCategory | None = None
    error_message: str | None = None


def uncertain(plan: CallPlan, category: ErrorCategory, message: str, attempts: int) -> Outcome:
    """A call whose result never arrived: a failure if it was safe, unknown if it may have written."""
    status = ExecutionStatus.FAILED if plan.safe_to_retry else ExecutionStatus.UNKNOWN_OUTCOME
    return Outcome(status, attempts, error_category=category, error_message=message)


def cancelled(plan: CallPlan, attempts: int) -> Outcome:
    if plan.safe_to_retry:
        return Outcome(ExecutionStatus.CANCELLED, attempts)
    return uncertain(plan, ErrorCategory.UNKNOWN_OUTCOME, "cancelled while the call was in flight", attempts)


def _cap(payload: Any) -> dict[str, Any]:
    encoded = json.dumps(payload, default=str)
    if len(encoded.encode()) <= MAX_STORED_OUTPUT_BYTES:
        return payload if isinstance(payload, dict) else {"result": payload}
    return {"truncated": True, "preview": encoded[:MAX_STORED_OUTPUT_BYTES]}


def output_of(result: CallToolResult) -> dict[str, Any]:
    if result.structured_content is not None:
        return _cap(redact(result.structured_content))
    blocks = [block.model_dump(mode="json", exclude_none=True) for block in result.content]
    return _cap(redact({"content": blocks}))


def _error_text(result: CallToolResult) -> str:
    texts = [block.text for block in result.content if isinstance(block, TextContent)]
    return redact_text(" ".join(texts))[:MAX_ERROR_MESSAGE_LENGTH] or "tool reported an error"


def from_result(result: CallToolResult, attempts: int) -> Outcome:
    if result.is_error:
        return Outcome(
            ExecutionStatus.FAILED, attempts, error_category=ErrorCategory.TOOL_ERROR, error_message=_error_text(result)
        )
    return Outcome(ExecutionStatus.SUCCEEDED, attempts, output=output_of(result))


async def _attempt(connection: ServerConnection, plan: CallPlan, attempt: int) -> tuple[Outcome, bool]:
    """One try. The flag says whether the failure is transient (worth a retry when safe)."""
    try:
        result = await connection.call_tool(
            plan.tool_name, plan.arguments, timeout_seconds=plan.timeout_seconds, meta=plan.meta
        )
    except (TimeoutError, RequestTimeoutError):
        return uncertain(plan, ErrorCategory.TIMEOUT, "tool call timed out", attempt), True
    except ConnectionClosedError:
        return uncertain(plan, ErrorCategory.CONNECTION, "connection lost during the call", attempt), True
    except MCPError as exc:
        message = redact_text(exc.message)[:MAX_ERROR_MESSAGE_LENGTH]
        return Outcome(
            ExecutionStatus.FAILED, attempt, error_category=ErrorCategory.PROTOCOL, error_message=message
        ), False
    except ValidationError:
        return uncertain(plan, ErrorCategory.PROTOCOL, "server sent a malformed response", attempt), False
    return from_result(result, attempt), False


async def invoke(connection: ServerConnection, plan: CallPlan) -> Outcome:
    attempts = plan.max_attempts if plan.safe_to_retry else 1
    outcome = Outcome(ExecutionStatus.FAILED, 0)
    for attempt in range(1, attempts + 1):
        outcome, transient = await _attempt(connection, plan, attempt)
        if not transient:
            return outcome
    return outcome
