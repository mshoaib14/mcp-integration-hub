"""Lookups shared by every repository. Row security already limits rows to the session's organization."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from mcp_hub.core.exceptions import NotFoundError
from mcp_hub.infrastructure.database.models import Base


async def get_or_raise[M: Base](session: AsyncSession, model: type[M], record_id: UUID, label: str) -> M:
    record = await session.get(model, record_id)
    if record is None:
        raise NotFoundError(f"{label} not found")
    return record
