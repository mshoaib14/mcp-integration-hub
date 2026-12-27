import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest

from mcp_hub.application.context import HubContext
from mcp_hub.application.schemas import CredentialInput, ServerCreate
from mcp_hub.application.services.credentials import validate_credential_kind
from mcp_hub.application.services.servers import ServerService
from mcp_hub.core.exceptions import InvalidInputError
from mcp_hub.domain.servers.models import CredentialKind, ServerConfiguration, Transport
from mcp_hub.infrastructure.credentials.store import CredentialStore
from mcp_hub.mcp.transports.factory import TransportClientFactory
from mcp_hub.security.authentication.principal import Principal
from mcp_hub.security.ssrf.egress import EgressPolicy

STDIO_COMMAND = "mcp-hub-server"


class DatabaseReachedError(Exception):
    """Raised by the stub database, so a test can tell whether registration got as far as a write."""


class UnreachableDatabase:
    def tenant_session(self, organization_id: uuid.UUID) -> None:
        raise DatabaseReachedError


def _server_service() -> ServerService:
    factory = TransportClientFactory(
        egress_policy=EgressPolicy(), allowed_stdio_commands=[STDIO_COMMAND], connect_timeout_seconds=1
    )
    hub = SimpleNamespace(
        connections=SimpleNamespace(factory=factory),
        credentials=CredentialStore(env_prefix="P_"),
        database=UnreachableDatabase(),
    )
    return ServerService(cast(HubContext, hub))


def _stdio_server(kind: CredentialKind) -> ServerCreate:
    return ServerCreate(
        slug="local-tools",
        name="Local tools",
        transport=Transport.STDIO,
        configuration=ServerConfiguration(stdio_command=STDIO_COMMAND),
        credential=CredentialInput(kind=kind, reference="env:LOCAL_TOOLS_TOKEN"),
    )


def _principal() -> Principal:
    return Principal(subject="alice", issuer="https://issuer.test", organization_id=uuid.uuid4())


def test_env_reference_reads_only_prefixed_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MCP_HUB_SECRET_GITHUB", "value")
    monkeypatch.setenv("HOME_TOKEN", "must-not-be-read")
    store = CredentialStore(env_prefix="MCP_HUB_SECRET_")
    secret = store.resolve("env:GITHUB")
    assert secret is not None
    assert secret.get_secret_value() == "value"
    assert store.resolve("env:HOME_TOKEN") is None


@pytest.mark.parametrize("reference", ["plain-secret", "env:lower", "file:/etc/passwd", "file:../../x", "vault:x"])
def test_bad_references_are_refused(reference: str, tmp_path: Path) -> None:
    with pytest.raises(InvalidInputError):
        CredentialStore(env_prefix="P_", secrets_dir=tmp_path).validate_reference(reference)


def test_file_reference_inside_secrets_folder(tmp_path: Path) -> None:
    (tmp_path / "token").write_text("from-file\n")
    secret = CredentialStore(env_prefix="P_", secrets_dir=tmp_path).resolve(f"file:{tmp_path / 'token'}")
    assert secret is not None
    assert secret.get_secret_value() == "from-file"


def test_client_credentials_are_refused_without_an_endpoint() -> None:
    with pytest.raises(InvalidInputError, match="remote servers only"):
        validate_credential_kind(CredentialKind.OAUTH_CLIENT_CREDENTIALS, transport_has_endpoint=False)


@pytest.mark.parametrize(
    ("kind", "has_endpoint"),
    [
        (CredentialKind.OAUTH_CLIENT_CREDENTIALS, True),
        (CredentialKind.BEARER, True),
        (CredentialKind.BEARER, False),
    ],
)
def test_credential_kinds_that_fit_the_transport_are_accepted(kind: CredentialKind, has_endpoint: bool) -> None:
    validate_credential_kind(kind, transport_has_endpoint=has_endpoint)


async def test_registration_refuses_client_credentials_before_anything_is_stored() -> None:
    with pytest.raises(InvalidInputError, match="remote servers only"):
        await _server_service().register(_principal(), _stdio_server(CredentialKind.OAUTH_CLIENT_CREDENTIALS))


async def test_registration_with_a_fitting_credential_goes_on_to_the_database() -> None:
    with pytest.raises(DatabaseReachedError):
        await _server_service().register(_principal(), _stdio_server(CredentialKind.BEARER))
