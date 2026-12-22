"""Commands the services accept. The API layer maps requests onto these."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from mcp_hub.domain.policies.models import PolicyDocument
from mcp_hub.domain.servers.models import CredentialKind, ServerConfiguration, Transport

SLUG_PATTERN = r"^[a-z][a-z0-9_-]{1,62}$"


class CredentialInput(BaseModel):
    kind: CredentialKind
    reference: str = Field(description="env:NAME or file:/run/secrets/<name>; never the secret itself")
    issuer: str | None = None
    client_id: str | None = None
    scopes: list[str] = Field(default_factory=list)
    expires_at: datetime | None = None


class ServerCreate(BaseModel):
    slug: str = Field(pattern=SLUG_PATTERN)
    name: str = Field(min_length=1, max_length=200)
    transport: Transport
    endpoint: str | None = None
    configuration: ServerConfiguration = Field(default_factory=ServerConfiguration)
    credential: CredentialInput | None = None


class ServerUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    endpoint: str | None = None
    configuration: ServerConfiguration | None = None


class PolicyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    definition: PolicyDocument
    enabled: bool = True


class PolicyUpdate(BaseModel):
    definition: PolicyDocument | None = None
    enabled: bool | None = None


class ExecutionCreate(BaseModel):
    tool_id: UUID | None = None
    tool: str | None = Field(default=None, description="Internal identifier such as github.list_repositories")
    arguments: dict[str, Any] = Field(default_factory=dict)
    idempotency_key: str | None = Field(default=None, min_length=8, max_length=128)


class ApprovalDecision(BaseModel):
    reason: str | None = Field(default=None, max_length=1000)
