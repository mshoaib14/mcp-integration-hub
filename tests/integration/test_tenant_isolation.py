import uuid

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, ProgrammingError

from mcp_hub.infrastructure.database.models import AuditEvent, McpServer
from mcp_hub.infrastructure.database.session import Database

pytestmark = pytest.mark.database


async def _add_server(database: Database, organization: uuid.UUID, slug: str) -> uuid.UUID:
    async with database.tenant_session(organization) as session:
        server = McpServer(organization_id=organization, slug=slug, name=slug, transport="stdio", configuration={})
        session.add(server)
    return server.id


async def test_rows_of_another_organization_are_invisible(
    database: Database, organization: uuid.UUID, other_organization: uuid.UUID
) -> None:
    server_id = await _add_server(database, organization, "private")
    async with database.tenant_session(other_organization) as session:
        assert await session.get(McpServer, server_id) is None
        assert (await session.scalars(select(McpServer))).all() == []


async def test_writing_into_another_organization_is_refused(
    database: Database, organization: uuid.UUID, other_organization: uuid.UUID
) -> None:
    with pytest.raises(ProgrammingError, match="row-level security"):
        async with database.tenant_session(other_organization) as session:
            session.add(
                McpServer(organization_id=organization, slug="x", name="x", transport="stdio", configuration={})
            )


async def test_no_tenant_setting_means_no_rows(database: Database, organization: uuid.UUID) -> None:
    await _add_server(database, organization, "hidden")
    async with database.engine.connect() as connection:
        count = await connection.scalar(text("SELECT count(*) FROM mcp_servers"))
    assert count == 0


async def test_app_role_cannot_create_organizations(database: Database) -> None:
    with pytest.raises(DBAPIError):
        async with database.tenant_session(uuid.uuid4()) as session:
            await session.execute(
                text("INSERT INTO organizations (id, name, status) VALUES (gen_random_uuid(), 'x', 'active')")
            )


async def test_audit_events_are_append_only(database: Database, organization: uuid.UUID) -> None:
    async with database.tenant_session(organization) as session:
        session.add(AuditEvent(organization_id=organization, event_type="test", metadata_={}))
    for statement in ("UPDATE audit_events SET event_type = 'changed'", "DELETE FROM audit_events"):
        with pytest.raises(DBAPIError):
            async with database.tenant_session(organization) as session:
                await session.execute(text(statement))
