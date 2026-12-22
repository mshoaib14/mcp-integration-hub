"""What every service shares: the hub context and one way to write audit events."""

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from mcp_hub.application.context import HubContext
from mcp_hub.domain.audit.models import AuditEventType
from mcp_hub.infrastructure.database.repositories.audit import record_event
from mcp_hub.security.authentication.principal import Principal


class Service:
    def __init__(self, hub: HubContext) -> None:
        self._hub = hub

    @staticmethod
    def _audit(session: AsyncSession, principal: Principal, event: AuditEventType, **metadata: Any) -> None:
        record_event(
            session,
            organization_id=principal.organization_id,
            event_type=event,
            actor_id=principal.user_id,
            metadata=metadata,
        )
