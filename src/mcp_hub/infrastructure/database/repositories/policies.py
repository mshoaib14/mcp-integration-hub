"""Authorization policies of the session's organization."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mcp_hub.domain.policies.models import PolicyDocument
from mcp_hub.infrastructure.database.models import AuthorizationPolicy


async def enabled_policies(session: AsyncSession) -> list[PolicyDocument]:
    query = select(AuthorizationPolicy.policy_definition).where(AuthorizationPolicy.enabled.is_(True))
    definitions = (await session.scalars(query)).all()
    return [PolicyDocument.model_validate(definition) for definition in definitions]
