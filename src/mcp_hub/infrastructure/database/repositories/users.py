"""Organizations and the users that act in them."""

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from mcp_hub.core.exceptions import AccessDeniedError
from mcp_hub.infrastructure.database.models import Organization, User
from mcp_hub.security.authentication.principal import Principal

ACTIVE = "active"


async def ensure_user(session: AsyncSession, principal: Principal) -> User:
    """The user row for a verified principal, created on first sight."""
    organization = await session.get(Organization, principal.organization_id)
    if organization is None or organization.status != ACTIVE:
        raise AccessDeniedError("organization is not registered or not active")
    await session.execute(
        insert(User)
        .values(
            organization_id=principal.organization_id,
            external_identity=principal.external_identity,
            email=principal.email,
            status=ACTIVE,
        )
        .on_conflict_do_nothing(index_elements=[User.organization_id, User.external_identity])
    )
    user = await session.scalar(select(User).where(User.external_identity == principal.external_identity))
    if user is None or user.status != ACTIVE:
        raise AccessDeniedError("user is not active")
    return user
