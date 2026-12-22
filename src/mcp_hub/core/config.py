"""Application settings, read once from the environment (prefix ``MCP_HUB_``)."""

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="MCP_HUB_", env_file=".env", extra="ignore")

    environment: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"

    database_url: str = "postgresql+asyncpg://mcp_hub_app:mcp_hub_app@localhost:5432/mcp_hub"
    redis_url: str | None = None

    # Authentication: tokens are issued by an external OAuth 2.1 / OIDC provider.
    auth_issuer: str = "http://localhost:9000"
    auth_audience: str = "mcp-hub-api"
    auth_jwks_url: str | None = None
    auth_algorithms: list[str] = Field(default_factory=lambda: ["RS256", "ES256"])
    auth_organization_claim: str = "org_id"
    auth_leeway_seconds: int = 30

    # Outbound MCP connections.
    allow_insecure_http: bool = False
    trusted_internal_hosts: list[str] = Field(default_factory=list)
    allowed_stdio_commands: list[str] = Field(default_factory=list)
    connect_timeout_seconds: float = 10.0
    default_tool_timeout_seconds: float = 30.0
    max_concurrent_calls_per_server: int = 8
    max_safe_retries: int = 2

    # Rate limiting (per organization, per minute).
    rate_limit_per_minute: int = 120

    # Telemetry.
    otel_exporter_endpoint: str | None = None
    service_name: str = "mcp-integration-hub"

    # Credentials resolved by reference (see infrastructure/credentials).
    credential_env_prefix: str = "MCP_HUB_SECRET_"

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()
