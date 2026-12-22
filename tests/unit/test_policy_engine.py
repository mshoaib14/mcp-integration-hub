import uuid

from mcp_hub.domain.policies.models import Effect, PolicyDocument, PolicyRule
from mcp_hub.domain.tools.models import PermissionLevel
from mcp_hub.security.authentication.principal import Principal
from mcp_hub.security.authorization.policy_engine import ToolCall, evaluate, evaluate_rules

ALL_TOOL_SCOPES = frozenset({"tools:read", "tools:write", "tools:admin"})


def principal(scopes: frozenset[str] = ALL_TOOL_SCOPES, subject: str = "alice") -> Principal:
    return Principal(subject=subject, issuer="https://issuer.test", organization_id=uuid.uuid4(), scopes=scopes)


def policy(*rules: PolicyRule) -> list[PolicyDocument]:
    return [PolicyDocument(rules=list(rules))]


READ = ToolCall("github.list_repositories", "github", PermissionLevel.READ_ONLY)
DELETE = ToolCall("github.delete_repository", "github", PermissionLevel.ADMIN)
CREATE_ISSUE = ToolCall("github.create_issue", "github", PermissionLevel.WRITE)


def test_deny_by_default() -> None:
    decision = evaluate([], principal=principal(), call=READ)
    assert decision.effect is Effect.DENY
    assert decision.reason == "no rule allows this tool"


def test_allow_rule_with_glob() -> None:
    rules = policy(PolicyRule(id="reads", effect=Effect.ALLOW, tools=["github.list_*"]))
    assert evaluate(rules, principal=principal(), call=READ).effect is Effect.ALLOW


def test_deny_beats_allow() -> None:
    rules = policy(
        PolicyRule(id="all", effect=Effect.ALLOW, tools=["github.*"]),
        PolicyRule(id="no-delete", effect=Effect.DENY, tools=["github.delete_repository"]),
    )
    decision = evaluate(rules, principal=principal(), call=DELETE)
    assert decision.effect is Effect.DENY
    assert decision.matched_rules == ["no-delete"]


def test_missing_scope_denies_even_when_policy_allows() -> None:
    rules = policy(PolicyRule(id="all", effect=Effect.ALLOW, tools=["github.*"]))
    decision = evaluate(rules, principal=principal(frozenset({"tools:read"})), call=CREATE_ISSUE)
    assert decision.effect is Effect.DENY
    assert decision.required_scope == "tools:write"


def test_ceiling_stops_privilege_escalation() -> None:
    rules = policy(
        PolicyRule(id="read-only", effect=Effect.ALLOW, tools=["github.*"], max_permission=PermissionLevel.READ_ONLY)
    )
    decision = evaluate(rules, principal=principal(), call=CREATE_ISSUE)
    assert decision.effect is Effect.DENY
    assert "ceiling" in decision.reason


def test_approval_rule_wins_over_allow() -> None:
    rules = policy(
        PolicyRule(id="all", effect=Effect.ALLOW, tools=["github.*"]),
        PolicyRule(id="issues-need-approval", effect=Effect.REQUIRE_APPROVAL, tools=["github.create_issue"]),
    )
    assert evaluate(rules, principal=principal(), call=CREATE_ISSUE).effect is Effect.REQUIRE_APPROVAL


def test_user_and_server_conditions() -> None:
    rules = policy(PolicyRule(id="bob-only", effect=Effect.ALLOW, tools=["*"], users=["bob"], servers=["github"]))
    assert evaluate(rules, principal=principal(subject="alice"), call=READ).effect is Effect.DENY
    assert evaluate(rules, principal=principal(subject="bob"), call=READ).effect is Effect.ALLOW


def test_rules_only_check_ignores_scopes() -> None:
    rules = policy(PolicyRule(id="deny", effect=Effect.DENY, tools=["github.create_issue"]))
    assert evaluate_rules(rules, subject="alice", call=CREATE_ISSUE).effect is Effect.DENY
