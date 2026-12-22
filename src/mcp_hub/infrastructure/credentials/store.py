"""Resolves credential references to secret values at the moment of use.

The database holds references such as ``env:GITHUB_SERVER_TOKEN`` or
``file:/run/secrets/github_server_token``. The values never enter the database,
logs, API responses or tool outputs.

* ``env:NAME`` reads ``<prefix>NAME`` from the environment (the prefix stops a
  reference from naming arbitrary process variables).
* ``file:PATH`` reads a mounted secret, only from the configured secrets folder.
"""

import os
import re
from pathlib import Path

from pydantic import SecretStr

from mcp_hub.core.exceptions import InvalidInputError

_ENV_NAME = re.compile(r"^[A-Z][A-Z0-9_]{0,99}$")


class CredentialStore:
    def __init__(self, *, env_prefix: str, secrets_dir: Path = Path("/run/secrets")) -> None:
        self._env_prefix = env_prefix
        self._secrets_dir = secrets_dir.resolve()

    def validate_reference(self, reference: str) -> str:
        scheme, _, name = reference.partition(":")
        if scheme == "env" and _ENV_NAME.match(name):
            return reference
        if scheme == "file" and name:
            path = Path(name).resolve()
            if path.is_relative_to(self._secrets_dir):
                return reference
            raise InvalidInputError("file credential references must point inside the secrets folder")
        raise InvalidInputError("credential reference must be env:NAME or file:/run/secrets/<name>")

    def resolve(self, reference: str) -> SecretStr | None:
        self.validate_reference(reference)
        scheme, _, name = reference.partition(":")
        if scheme == "env":
            value = os.environ.get(f"{self._env_prefix}{name}")
        else:
            path = Path(name).resolve()
            value = path.read_text().strip() if path.is_file() else None
        return SecretStr(value) if value else None
