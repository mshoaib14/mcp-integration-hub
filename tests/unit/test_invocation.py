from typing import Any

import pytest
from mcp.shared.exceptions import ConnectionClosedError, MCPError
from mcp_types import CallToolResult, TextContent

from mcp_hub.application.services.invocation import CallPlan, cancelled, invoke
from mcp_hub.core.exceptions import ErrorCategory
from mcp_hub.domain.executions.models import ExecutionStatus


class FakeConnection:
    """Answers each call with the next scripted response: a result or an exception."""

    def __init__(self, *responses: Any) -> None:
        self._responses = list(responses)
        self.calls = 0

    async def call_tool(self, name: str, arguments: dict[str, Any], **_: Any) -> CallToolResult:
        self.calls += 1
        response = self._responses.pop(0)
        if isinstance(response, BaseException):
            raise response
        return response


def plan(*, safe: bool) -> CallPlan:
    return CallPlan("tool", {}, timeout_seconds=1, safe_to_retry=safe, max_attempts=3, meta={})


OK = CallToolResult(content=[TextContent(type="text", text="done")], structured_content={"id": 1})


async def test_success_returns_structured_output() -> None:
    outcome = await invoke(FakeConnection(OK), plan(safe=True))  # type: ignore[arg-type]
    assert outcome.status is ExecutionStatus.SUCCEEDED
    assert outcome.output == {"id": 1}


async def test_safe_call_is_retried_after_timeout() -> None:
    connection = FakeConnection(TimeoutError(), OK)
    outcome = await invoke(connection, plan(safe=True))  # type: ignore[arg-type]
    assert outcome.status is ExecutionStatus.SUCCEEDED
    assert (connection.calls, outcome.attempts) == (2, 2)


async def test_write_is_never_retried_and_ends_unknown() -> None:
    connection = FakeConnection(TimeoutError(), OK)
    outcome = await invoke(connection, plan(safe=False))  # type: ignore[arg-type]
    assert outcome.status is ExecutionStatus.UNKNOWN_OUTCOME
    assert connection.calls == 1


async def test_lost_connection_on_write_is_unknown() -> None:
    outcome = await invoke(FakeConnection(ConnectionClosedError(-1, "closed")), plan(safe=False))  # type: ignore[arg-type]
    assert outcome.status is ExecutionStatus.UNKNOWN_OUTCOME
    assert outcome.error_category is ErrorCategory.CONNECTION


async def test_safe_retries_are_bounded() -> None:
    connection = FakeConnection(TimeoutError(), TimeoutError(), TimeoutError(), OK)
    outcome = await invoke(connection, plan(safe=True))  # type: ignore[arg-type]
    assert outcome.status is ExecutionStatus.FAILED
    assert connection.calls == 3


async def test_server_error_response_is_a_definite_failure() -> None:
    outcome = await invoke(FakeConnection(MCPError(-32602, "bad params")), plan(safe=False))  # type: ignore[arg-type]
    assert outcome.status is ExecutionStatus.FAILED
    assert outcome.error_category is ErrorCategory.PROTOCOL


async def test_tool_error_text_is_redacted() -> None:
    secret = "ghp_" + "b" * 36
    result = CallToolResult(content=[TextContent(type="text", text=f"failed with {secret}")], is_error=True)
    outcome = await invoke(FakeConnection(result), plan(safe=True))  # type: ignore[arg-type]
    assert outcome.status is ExecutionStatus.FAILED
    assert secret not in (outcome.error_message or "")


@pytest.mark.parametrize(
    ("safe", "expected"), [(True, ExecutionStatus.CANCELLED), (False, ExecutionStatus.UNKNOWN_OUTCOME)]
)
def test_cancelling_a_write_in_flight_is_unknown(safe: bool, expected: ExecutionStatus) -> None:
    assert cancelled(plan(safe=safe), 1).status is expected
