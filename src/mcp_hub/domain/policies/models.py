"""Authorization policy documents and the decisions they produce.

A policy is data, stored per organization. Rules match on tool identifiers
(glob patterns such as ``github.list_*``), servers, users and the tool's
permission level. Evaluation is deny-by-default.
"""

from enum import StrEnum

from pydantic import BaseModel, Field, field_validator

from mcp_hub.domain.tools.models import PermissionLevel


class Effect(StrEnum):
    ALLOW = "allow"
    DENY = "deny"
    REQUIRE_APPROVAL = "require_approval"


class PolicyRule(BaseModel):
    id: str = Field(min_length=1, max_length=80)
    effect: Effect
    tools: list[str] = Field(min_length=1, description="Glob patterns over internal tool identifiers.")
    servers: list[str] | None = Field(default=None, description="Server slugs; None matches every server.")
    users: list[str] | None = Field(default=None, description="User subjects; None matches every user.")
    max_permission: PermissionLevel | None = Field(
        default=None, description="An allow rule never grants above this level."
    )

    @field_validator("tools")
    @classmethod
    def _no_blank_patterns(cls, patterns: list[str]) -> list[str]:
        if any(not pattern.strip() for pattern in patterns):
            raise ValueError("tool patterns must not be blank")
        return patterns


class PolicyDocument(BaseModel):
    rules: list[PolicyRule] = Field(default_factory=list, max_length=500)


class PolicyDecision(BaseModel):
    effect: Effect
    reason: str
    matched_rules: list[str] = Field(default_factory=list)
    required_scope: str | None = None
