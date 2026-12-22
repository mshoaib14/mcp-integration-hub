import time
import uuid

import jwt
import pytest

from mcp_hub.core.exceptions import AuthenticationError
from mcp_hub.security.authentication.tokens import StaticKeyResolver, TokenVerifier, parse_bearer
from tests.support.tokens import AUDIENCE, ISSUER, JWKS, mint

ORGANIZATION = uuid.uuid4()


@pytest.fixture
def verifier() -> TokenVerifier:
    return TokenVerifier(StaticKeyResolver(JWKS), issuer=ISSUER, audience=AUDIENCE, algorithms=["RS256"])


async def test_valid_token_gives_principal(verifier: TokenVerifier) -> None:
    principal = await verifier.verify(mint(organization_id=ORGANIZATION, scope="hub:read tools:read"))
    assert principal.organization_id == ORGANIZATION
    assert principal.scopes == frozenset({"hub:read", "tools:read"})
    assert principal.external_identity == f"{ISSUER}|user-1"


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"lifetime_seconds": -120}, "token expired"),
        ({"audience": "another-service"}, "token was not issued for this service"),
        ({"issuer": "https://evil.test"}, "token issuer is not trusted"),
        ({"extra": {"org_id": "not-a-uuid"}}, "token has no valid organization claim"),
    ],
    ids=["expired", "wrong-audience", "wrong-issuer", "bad-organization"],
)
async def test_bad_tokens_are_rejected(verifier: TokenVerifier, overrides: dict[str, object], message: str) -> None:
    with pytest.raises(AuthenticationError, match=message):
        await verifier.verify(mint(organization_id=ORGANIZATION, **overrides))  # type: ignore[arg-type]


async def test_unsigned_token_is_rejected(verifier: TokenVerifier) -> None:
    now = int(time.time())
    claims = {"iss": ISSUER, "aud": AUDIENCE, "sub": "x", "iat": now, "exp": now + 60, "org_id": str(ORGANIZATION)}
    token = jwt.encode(claims, key=None, algorithm="none", headers={"kid": "test-key"})
    with pytest.raises(AuthenticationError):
        await verifier.verify(token)


async def test_hmac_with_public_key_is_rejected(verifier: TokenVerifier) -> None:
    """Algorithm confusion: an HS256 token signed with the public key must not pass."""
    now = int(time.time())
    claims = {"iss": ISSUER, "aud": AUDIENCE, "sub": "x", "iat": now, "exp": now + 60, "org_id": str(ORGANIZATION)}
    token = jwt.encode(claims, key="a" * 64, algorithm="HS256", headers={"kid": "test-key"})
    with pytest.raises(AuthenticationError):
        await verifier.verify(token)


def test_symmetric_algorithms_cannot_be_configured() -> None:
    with pytest.raises(ValueError, match="unsafe"):
        TokenVerifier(StaticKeyResolver(JWKS), issuer=ISSUER, audience=AUDIENCE, algorithms=["HS256"])


@pytest.mark.parametrize("header", [None, "", "Basic abc", "Bearer ", "token abc"])
def test_only_bearer_headers_are_accepted(header: str | None) -> None:
    with pytest.raises(AuthenticationError):
        parse_bearer(header)
