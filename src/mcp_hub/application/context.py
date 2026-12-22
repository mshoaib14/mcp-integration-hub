"""Everything a request needs, built once at startup and shared by the services."""

from dataclasses import dataclass

from mcp_hub.core.config import Settings
from mcp_hub.infrastructure.credentials.store import CredentialStore
from mcp_hub.infrastructure.database.session import Database
from mcp_hub.infrastructure.redis.rate_limiter import RateLimiter
from mcp_hub.infrastructure.telemetry.setup import HubMetrics
from mcp_hub.mcp.client.manager import ConnectionManager
from mcp_hub.security.authentication.tokens import TokenVerifier


@dataclass(frozen=True)
class HubContext:
    settings: Settings
    database: Database
    connections: ConnectionManager
    rate_limiter: RateLimiter
    credentials: CredentialStore
    metrics: HubMetrics
    verifier: TokenVerifier
