from fastapi import APIRouter

from mcp_hub.api.v1.dependencies import ServicesDep
from mcp_hub.api.v1.routes._common import Auditor, Limit
from mcp_hub.api.v1.schemas.views import AuditEventView
from mcp_hub.infrastructure.database.repositories.audit import list_events

router = APIRouter(prefix="/audit-events", tags=["audit"])


@router.get("")
async def list_audit_events(
    principal: Auditor,
    services: ServicesDep,
    event_type: str | None = None,
    correlation_id: str | None = None,
    limit: Limit = 100,
) -> list[AuditEventView]:
    async with services.hub.database.tenant_session(principal.organization_id) as session:
        events = await list_events(session, event_type=event_type, correlation_id=correlation_id, limit=limit)
    return [AuditEventView.of(event) for event in events]
