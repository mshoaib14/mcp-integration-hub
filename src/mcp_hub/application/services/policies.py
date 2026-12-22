"""Authorization policy management."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from mcp_hub.application.schemas import PolicyCreate, PolicyUpdate
from mcp_hub.application.services.base import Service
from mcp_hub.core.exceptions import ConflictError
from mcp_hub.domain.audit.models import AuditEventType
from mcp_hub.infrastructure.database.models import AuthorizationPolicy
from mcp_hub.infrastructure.database.repositories.base import get_or_raise
from mcp_hub.security.authentication.principal import Principal


class PolicyService(Service):
    async def list(self, principal: Principal) -> list[AuthorizationPolicy]:
        async with self._hub.database.tenant_session(principal.organization_id) as session:
            query = select(AuthorizationPolicy).order_by(AuthorizationPolicy.name)
            return list((await session.scalars(query)).all())

    async def create(self, principal: Principal, command: PolicyCreate) -> AuthorizationPolicy:
        async with self._hub.database.tenant_session(principal.organization_id) as session:
            policy = AuthorizationPolicy(
                organization_id=principal.organization_id,
                name=command.name,
                policy_definition=command.definition.model_dump(mode="json"),
                enabled=command.enabled,
            )
            session.add(policy)
            try:
                await session.flush()
            except IntegrityError as exc:
                raise ConflictError(f"a policy named '{command.name}' already exists") from exc
            self._audit(session, principal, AuditEventType.POLICY_CREATED, policy_id=str(policy.id))
        return policy

    async def update(self, principal: Principal, policy_id: UUID, command: PolicyUpdate) -> AuthorizationPolicy:
        async with self._hub.database.tenant_session(principal.organization_id) as session:
            policy = await get_or_raise(session, AuthorizationPolicy, policy_id, "policy")
            if command.definition is not None:
                policy.policy_definition = command.definition.model_dump(mode="json")
            if command.enabled is not None:
                policy.enabled = command.enabled
            self._audit(session, principal, AuditEventType.POLICY_UPDATED, policy_id=str(policy_id))
        return policy

    async def delete(self, principal: Principal, policy_id: UUID) -> None:
        async with self._hub.database.tenant_session(principal.organization_id) as session:
            policy = await get_or_raise(session, AuthorizationPolicy, policy_id, "policy")
            await session.delete(policy)
            self._audit(session, principal, AuditEventType.POLICY_DELETED, policy_id=str(policy_id))
