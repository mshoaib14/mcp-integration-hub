"""The authenticated caller, as every layer below the API sees it."""

from dataclasses import dataclass, field
from uuid import UUID


class Scope:
    """OAuth scopes the hub understands. Tokens carry them in the ``scope`` claim."""

    HUB_READ = "hub:read"
    HUB_MANAGE = "hub:manage"
    TOOLS_READ = "tools:read"
    TOOLS_WRITE = "tools:write"
    TOOLS_ADMIN = "tools:admin"
    APPROVALS_DECIDE = "approvals:decide"
    AUDIT_READ = "audit:read"


@dataclass(frozen=True, slots=True)
class Principal:
    subject: str
    issuer: str
    organization_id: UUID
    scopes: frozenset[str] = field(default_factory=frozenset)
    email: str | None = None
    user_id: UUID | None = None

    @property
    def external_identity(self) -> str:
        # A subject is unique only within its issuer.
        return f"{self.issuer}|{self.subject}"

    def has_scope(self, scope: str) -> bool:
        return scope in self.scopes

    def with_user_id(self, user_id: UUID) -> "Principal":
        return Principal(
            subject=self.subject,
            issuer=self.issuer,
            organization_id=self.organization_id,
            scopes=self.scopes,
            email=self.email,
            user_id=user_id,
        )
