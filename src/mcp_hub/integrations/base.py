"""Shared pieces for integration adapters.

Adapters hold integration logic only (GitHub calls, SQL checks). They know
nothing about MCP: the MCP server layer exposes them as tools.
"""

import json
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class IntegrationError(Exception):
    """A failure safe to show to the caller. Messages never include credentials."""


class TenantAccessError(IntegrationError):
    pass


@dataclass(frozen=True)
class TenantContext:
    organization_id: UUID
    subject: str | None = None


class TenantBinding(BaseModel):
    """What one organization may reach through the integration servers."""

    model_config = ConfigDict(extra="forbid")

    github_owners: list[str] = Field(default_factory=list)
    postgres_schema: str | None = None


class TenantBindings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    organizations: dict[UUID, TenantBinding] = Field(default_factory=dict)

    def for_tenant(self, tenant: TenantContext) -> TenantBinding:
        binding = self.organizations.get(tenant.organization_id)
        if binding is None:
            raise TenantAccessError("this organization has no access to the integration")
        return binding

    @classmethod
    def from_file(cls, path: Path) -> "TenantBindings":
        return cls.model_validate(json.loads(path.read_text(encoding="utf-8")))
