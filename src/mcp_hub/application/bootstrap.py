"""Builds the hub's long-lived dependencies from settings."""

from mcp_hub.application.context import HubContext
from mcp_hub.core.config import Settings
from mcp_hub.infrastructure.credentials.store import CredentialStore
from mcp_hub.infrastructure.database.session import Database
from mcp_hub.infrastructure.redis.rate_limiter import InMemoryRateLimiter, RateLimiter, RedisRateLimiter
from mcp_hub.infrastructure.telemetry.setup import build_metrics
from mcp_hub.mcp.client.manager import ConnectionManager
from mcp_hub.mcp.transports.factory import ClientFactory, TransportClientFactory
from mcp_hub.security.authentication.tokens import JwksKeyResolver, SigningKeyResolver, TokenVerifier
from mcp_hub.security.ssrf.egress import EgressPolicy


def default_client_factory(settings: Settings) -> ClientFactory:
    policy = EgressPolicy(
        allow_insecure_http=settings.allow_insecure_http, trusted_hosts=settings.trusted_internal_hosts
    )
    return TransportClientFactory(
        egress_policy=policy,
        allowed_stdio_commands=settings.allowed_stdio_commands,
        connect_timeout_seconds=settings.connect_timeout_seconds,
    )


def default_key_resolver(settings: Settings) -> SigningKeyResolver:
    jwks_url = settings.auth_jwks_url or f"{settings.auth_issuer.rstrip('/')}/.well-known/jwks.json"
    return JwksKeyResolver(jwks_url)


def build_hub(
    settings: Settings,
    *,
    client_factory: ClientFactory | None = None,
    key_resolver: SigningKeyResolver | None = None,
    rate_limiter: RateLimiter | None = None,
) -> HubContext:
    limiter = rate_limiter or (RedisRateLimiter(settings.redis_url) if settings.redis_url else InMemoryRateLimiter())
    verifier = TokenVerifier(
        key_resolver or default_key_resolver(settings),
        issuer=settings.auth_issuer,
        audience=settings.auth_audience,
        algorithms=settings.auth_algorithms,
        organization_claim=settings.auth_organization_claim,
        leeway_seconds=settings.auth_leeway_seconds,
    )
    return HubContext(
        settings=settings,
        database=Database(settings.database_url),
        connections=ConnectionManager(
            client_factory or default_client_factory(settings),
            connect_timeout_seconds=settings.connect_timeout_seconds,
            default_max_concurrency=settings.max_concurrent_calls_per_server,
        ),
        rate_limiter=limiter,
        credentials=CredentialStore(env_prefix=settings.credential_env_prefix),
        metrics=build_metrics(),
        verifier=verifier,
    )


async def close_hub(hub: HubContext) -> None:
    await hub.connections.close_all()
    await hub.rate_limiter.close()
    await hub.database.dispose()
