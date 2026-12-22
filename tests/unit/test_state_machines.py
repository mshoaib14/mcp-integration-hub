import itertools

import pytest

from mcp_hub.core.exceptions import InvalidStateTransitionError
from mcp_hub.domain.approvals.models import APPROVAL_TRANSITIONS, ApprovalStatus
from mcp_hub.domain.executions.models import EXECUTION_TRANSITIONS, ExecutionStatus
from mcp_hub.domain.servers.models import CONNECTION_TRANSITIONS, ConnectionState

E = ExecutionStatus
C = ConnectionState


@pytest.mark.parametrize(
    ("current", "target"),
    [
        (C.DISCONNECTED, C.CONNECTING),
        (C.CONNECTING, C.CONNECTED),
        (C.CONNECTING, C.AUTH_REQUIRED),
        (C.CONNECTED, C.DEGRADED),
        (C.DEGRADED, C.CONNECTED),
        (C.FAILED, C.CONNECTING),
        (C.CONNECTED, C.DISCONNECTING),
        (C.DISCONNECTING, C.DISCONNECTED),
    ],
)
def test_connection_allows_documented_moves(current: ConnectionState, target: ConnectionState) -> None:
    assert CONNECTION_TRANSITIONS.ensure(current, target) is target


@pytest.mark.parametrize(
    ("current", "target"),
    [(C.DISCONNECTED, C.CONNECTED), (C.FAILED, C.CONNECTED), (C.DISCONNECTED, C.FAILED)],
)
def test_connection_refuses_shortcuts(current: ConnectionState, target: ConnectionState) -> None:
    with pytest.raises(InvalidStateTransitionError):
        CONNECTION_TRANSITIONS.ensure(current, target)


def test_execution_happy_path() -> None:
    path = [E.PENDING, E.VALIDATING, E.AUTHORIZING, E.RUNNING, E.SUCCEEDED]
    for current, target in itertools.pairwise(path):
        EXECUTION_TRANSITIONS.ensure(current, target)


@pytest.mark.parametrize("terminal", [E.SUCCEEDED, E.FAILED, E.CANCELLED, E.UNKNOWN_OUTCOME])
def test_terminal_execution_states_never_move(terminal: ExecutionStatus) -> None:
    assert EXECUTION_TRANSITIONS.is_terminal(terminal)
    with pytest.raises(InvalidStateTransitionError):
        EXECUTION_TRANSITIONS.ensure(terminal, E.RUNNING)


def test_approval_cannot_skip_to_running() -> None:
    with pytest.raises(InvalidStateTransitionError):
        EXECUTION_TRANSITIONS.ensure(E.AUTHORIZING, E.SUCCEEDED)


def test_unknown_outcome_only_from_running() -> None:
    assert EXECUTION_TRANSITIONS.can_move(E.RUNNING, E.UNKNOWN_OUTCOME)
    assert not EXECUTION_TRANSITIONS.can_move(E.AWAITING_APPROVAL, E.UNKNOWN_OUTCOME)


def test_resolved_approval_is_final() -> None:
    with pytest.raises(InvalidStateTransitionError):
        APPROVAL_TRANSITIONS.ensure(ApprovalStatus.APPROVED, ApprovalStatus.REJECTED)
