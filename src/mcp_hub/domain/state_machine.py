"""A small, explicit transition table shared by connection and execution states."""

from collections.abc import Mapping
from enum import StrEnum

from mcp_hub.core.exceptions import InvalidStateTransitionError


class TransitionTable[S: StrEnum]:
    def __init__(self, name: str, transitions: Mapping[S, frozenset[S]]) -> None:
        self._name = name
        self._transitions = transitions

    def allowed(self, current: S) -> frozenset[S]:
        return self._transitions.get(current, frozenset())

    def can_move(self, current: S, target: S) -> bool:
        return target in self.allowed(current)

    def ensure(self, current: S, target: S) -> S:
        if not self.can_move(current, target):
            raise InvalidStateTransitionError(
                f"{self._name} cannot move from {current.value} to {target.value}",
                details={"from": current.value, "to": target.value},
            )
        return target

    def is_terminal(self, state: S) -> bool:
        return not self.allowed(state)
