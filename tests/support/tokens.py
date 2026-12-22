"""A local signing key and token minting for tests. Never used outside the test suite."""

import time
import uuid
from typing import Any

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm

ISSUER = "https://issuer.test"
AUDIENCE = "mcp-hub-api"
KEY_ID = "test-key"

_private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_public_jwk = RSAAlgorithm.to_jwk(_private_key.public_key(), as_dict=True)
JWKS: dict[str, Any] = {"keys": [{**_public_jwk, "kid": KEY_ID, "alg": "RS256", "use": "sig"}]}

ALL_SCOPES = "hub:read hub:manage tools:read tools:write tools:admin approvals:decide audit:read"


def mint(
    *,
    organization_id: uuid.UUID,
    subject: str = "user-1",
    scope: str = ALL_SCOPES,
    audience: str = AUDIENCE,
    issuer: str = ISSUER,
    lifetime_seconds: int = 300,
    extra: dict[str, Any] | None = None,
) -> str:
    now = int(time.time())
    claims = {
        "iss": issuer,
        "aud": audience,
        "sub": subject,
        "iat": now,
        "exp": now + lifetime_seconds,
        "org_id": str(organization_id),
        "scope": scope,
        **(extra or {}),
    }
    return jwt.encode(claims, _private_key, algorithm="RS256", headers={"kid": KEY_ID})
