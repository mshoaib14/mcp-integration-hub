"""Approval requests for sensitive executions."""

from enum import StrEnum

from mcp_hub.domain.state_machine import TransitionTable


class ApprovalStatus(StrEnum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    CANCELLED = "CANCELLED"


_A = ApprovalStatus

APPROVAL_TRANSITIONS = TransitionTable[ApprovalStatus](
    "approval",
    {_A.PENDING: frozenset({_A.APPROVED, _A.REJECTED, _A.CANCELLED})},
)
