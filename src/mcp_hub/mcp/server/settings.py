"""Settings for an integration MCP server process (prefix ``MCP_SERVER_``)."""

from pathlib import Path
from typing import Literal
from uuid import UUID

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

Integration = Literal["github", "postgres"]


class IntegrationServerSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="MCP_SERVER_", extra="ignore")

    integration: Integration = "github"
    tenants_file: Path = Path("config/tenants.json")
    log_level: str = "INFO"

    # STDIO runs as a trusted local process for exactly one organization.
    stdio_organization_id: UUID | None = None

    # Streamable HTTP: every request carries a bearer token for this server's resource URL.
    host: str = "127.0.0.1"
    port: int = 8001
    resource_url: str = "http://127.0.0.1:8001/mcp"
    allowed_hosts: list[str] = Field(default_factory=lambda: ["127.0.0.1:8001", "localhost:8001"])
    auth_issuer: str = "http://localhost:9000"
    auth_jwks_url: str | None = None
    auth_algorithms: list[str] = Field(default_factory=lambda: ["RS256", "ES256"])
    organization_claim: str = "org_id"
    required_scopes: list[str] = Field(default_factory=lambda: ["mcp:invoke"])

    github_api_url: str = "https://api.github.com"
    github_token: SecretStr | None = None
    postgres_dsn: SecretStr | None = None
