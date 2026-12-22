"""Append-only audit trail."""

from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mcp_hub.core.logging import correlation_id_var
from mcp_hub.domain.audit.models import AuditEventType
from mcp_hub.infrastructure.database.models import AuditEvent
from mcp_hub.security.redaction import redact


def record_event(
    session: AsyncSession,
    *,
    organization_id: UUID,
    event_type: AuditEventType,
    actor_id: UUID | None,
    metadata: dict[str, Any],
) -> None:
    session.add(
        AuditEvent(
            organization_id=organization_id,
            event_type=event_type.value,
            actor_id=actor_id,
            correlation_id=correlation_id_var.get(),
            metadata_=redact(metadata),
        )
    )


async def list_events(
    session: AsyncSession, *, event_type: str | None, correlation_id: str | None, limit: int
) -> list[AuditEvent]:
    query = select(AuditEvent).order_by(AuditEvent.created_at.desc()).limit(limit)
    if event_type:
        query = query.where(AuditEvent.event_type == event_type)
    if correlation_id:
        query = query.where(AuditEvent.correlation_id == correlation_id)
    return list((await session.scalars(query)).all())
