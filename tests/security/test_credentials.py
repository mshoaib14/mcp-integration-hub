from pathlib import Path

import pytest

from mcp_hub.core.exceptions import InvalidInputError
from mcp_hub.infrastructure.credentials.store import CredentialStore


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
