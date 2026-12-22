"""Tool executions and their states."""

from enum import StrEnum

from mcp_hub.domain.state_machine import TransitionTable


class ExecutionStatus(StrEnum):
    PENDING = "PENDING"
    VALIDATING = "VALIDATING"
    AUTHORIZING = "AUTHORIZING"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    UNKNOWN_OUTCOME = "UNKNOWN_OUTCOME"


_E = ExecutionStatus

EXECUTION_TRANSITIONS = TransitionTable[ExecutionStatus](
    "execution",
    {
        _E.PENDING: frozenset({_E.VALIDATING, _E.CANCELLED, _E.FAILED}),
        _E.VALIDATING: frozenset({_E.AUTHORIZING, _E.FAILED, _E.CANCELLED}),
        _E.AUTHORIZING: frozenset({_E.AWAITING_APPROVAL, _E.RUNNING, _E.FAILED, _E.CANCELLED}),
        _E.AWAITING_APPROVAL: frozenset({_E.RUNNING, _E.FAILED, _E.CANCELLED}),
        # A running write that loses its answer ends in UNKNOWN_OUTCOME, never CANCELLED.
        _E.RUNNING: frozenset({_E.SUCCEEDED, _E.FAILED, _E.CANCELLED, _E.UNKNOWN_OUTCOME}),
    },
)


class OperationType(StrEnum):
    READ = "read"
    WRITE = "write"
    ADMIN = "admin"
