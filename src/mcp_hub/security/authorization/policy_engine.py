"""Evaluates an organization's policies for one tool call.

Order of evaluation:

1. The caller's token must carry the scope for the tool's permission level.
2. Any matching ``deny`` rule wins.
3. Any matching ``require_approval`` rule sends the call to approval.
4. A matching ``allow`` rule whose ceiling covers the tool's level allows it.
5. Otherwise the call is denied.

Tool descriptions and annotations never take part: they are text from the
remote server, not security configuration.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from fnmatch import fnmatchcase

from mcp_hub.core.constants import PERMISSION_SCOPES
from mcp_hub.domain.policies.models import Effect, PolicyDecision, PolicyDocument, PolicyRule
from mcp_hub.domain.tools.models import PermissionLevel
from mcp_hub.security.authentication.principal import Principal


@dataclass(frozen=True)
class ToolCall:
    tool_id: str
    server_slug: str
    permission: PermissionLevel


def required_scope(level: PermissionLevel) -> str:
    """The token scope a caller needs for a tool at ``level``."""
    return PERMISSION_SCOPES[level]


def _rule_matches(rule: PolicyRule, call: ToolCall, subject: str) -> bool:
    if not any(fnmatchcase(call.tool_id, pattern) for pattern in rule.tools):
        return False
    if rule.servers is not None and call.server_slug not in rule.servers:
        return False
    return rule.users is None or subject in rule.users


def _covers(rule: PolicyRule, permission: PermissionLevel) -> bool:
    return rule.max_permission is None or rule.max_permission.rank >= permission.rank


def _rule_ids(rules: Iterable[PolicyRule], effect: Effect) -> list[str]:
    return [rule.id for rule in rules if rule.effect is effect]


def matching_rules(policies: Iterable[PolicyDocument], call: ToolCall, subject: str) -> list[PolicyRule]:
    matched: list[PolicyRule] = []
    for document in policies:
        matched.extend(rule for rule in document.rules if _rule_matches(rule, call, subject))
    return matched


def decide(matched: list[PolicyRule], permission: PermissionLevel, scope: str) -> PolicyDecision:
    denies = _rule_ids(matched, Effect.DENY)
    if denies:
        return PolicyDecision(effect=Effect.DENY, reason="denied by policy", matched_rules=denies)
    approvals = _rule_ids(matched, Effect.REQUIRE_APPROVAL)
    if approvals:
        reason = "policy requires approval"
        return PolicyDecision(
            effect=Effect.REQUIRE_APPROVAL, reason=reason, matched_rules=approvals, required_scope=scope
        )
    allowing = [rule for rule in matched if rule.effect is Effect.ALLOW]
    covering = [rule.id for rule in allowing if _covers(rule, permission)]
    if covering:
        return PolicyDecision(
            effect=Effect.ALLOW, reason="allowed by policy", matched_rules=covering, required_scope=scope
        )
    capped = [rule.id for rule in allowing]
    reason = "tool permission is above the allowing rule's ceiling" if capped else "no rule allows this tool"
    return PolicyDecision(effect=Effect.DENY, reason=reason, matched_rules=capped)


def evaluate(policies: Iterable[PolicyDocument], *, principal: Principal, call: ToolCall) -> PolicyDecision:
    scope = required_scope(call.permission)
    if not principal.has_scope(scope):
        return PolicyDecision(effect=Effect.DENY, reason=f"token lacks scope {scope}", required_scope=scope)
    matched = matching_rules(policies, call, principal.subject)
    return decide(matched, call.permission, scope)


def evaluate_rules(policies: Iterable[PolicyDocument], *, subject: str, call: ToolCall) -> PolicyDecision:
    """Policy rules only, without the token scope check. Used to re-check a decision at approval time."""
    return decide(matching_rules(policies, call, subject), call.permission, required_scope(call.permission))
