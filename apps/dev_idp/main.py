"""A local OAuth 2.1 token issuer for development and the compose stack.

It signs RS256 tokens with a key generated at startup, publishes the JWKS and
authorization server metadata, and supports:

* ``client_credentials`` for the hub's service clients (one per organization
  and MCP server), with RFC 8707 ``resource`` as the audience;
* ``POST /dev/user-tokens`` to mint a user token, which refuses to
  run unless ``DEV_IDP_ALLOW_USER_TOKENS=true``.

Deployments point the hub and the MCP servers at their own provider (Auth0,
Entra ID, Keycloak, Okta) through ``MCP_HUB_AUTH_ISSUER`` and ``*_JWKS_URL``.
"""

import json
import secrets
import time
from pathlib import Path
from typing import Annotated, Any

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI, Form, HTTPException
from jwt.algorithms import RSAAlgorithm
from pydantic import BaseModel
from pydantic_settings import BaseSettings, SettingsConfigDict

KEY_ID = "dev-idp-key"
TOKEN_LIFETIME_SECONDS = 900


class DevIdpSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="DEV_IDP_")

    issuer: str = "http://localhost:9000"
    clients_file: Path = Path("config/dev-idp-clients.json")
    allow_user_tokens: bool = False


class UserTokenRequest(BaseModel):
    subject: str
    organization_id: str
    scope: str
    audience: str = "mcp-hub-api"


settings = DevIdpSettings()
private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
public_jwk = {
    **RSAAlgorithm.to_jwk(private_key.public_key(), as_dict=True),
    "kid": KEY_ID,
    "alg": "RS256",
    "use": "sig",
}
app = FastAPI(title="Development identity provider")


def _clients() -> dict[str, Any]:
    clients: dict[str, Any] = json.loads(settings.clients_file.read_text())
    return clients


def _sign(claims: dict[str, Any]) -> str:
    now = int(time.time())
    payload = {"iss": settings.issuer, "iat": now, "exp": now + TOKEN_LIFETIME_SECONDS, **claims}
    return jwt.encode(payload, private_key, algorithm="RS256", headers={"kid": KEY_ID})


def _token_response(token: str, scope: str) -> dict[str, Any]:
    return {"access_token": token, "token_type": "Bearer", "expires_in": TOKEN_LIFETIME_SECONDS, "scope": scope}


@app.get("/.well-known/jwks.json")
async def jwks() -> dict[str, Any]:
    return {"keys": [public_jwk]}


@app.get("/.well-known/oauth-authorization-server")
@app.get("/.well-known/openid-configuration")
async def metadata() -> dict[str, Any]:
    return {
        "issuer": settings.issuer,
        "token_endpoint": f"{settings.issuer}/token",
        "jwks_uri": f"{settings.issuer}/.well-known/jwks.json",
        "grant_types_supported": ["client_credentials"],
        "token_endpoint_auth_methods_supported": ["client_secret_basic", "client_secret_post"],
        "response_types_supported": ["token"],
    }


@app.post("/token")
async def token(
    grant_type: Annotated[str, Form()],
    client_id: Annotated[str, Form()],
    client_secret: Annotated[str, Form()],
    resource: Annotated[str | None, Form()] = None,
    scope: Annotated[str | None, Form()] = None,
) -> dict[str, Any]:
    if grant_type != "client_credentials":
        raise HTTPException(400, detail="unsupported_grant_type")
    client = _clients().get(client_id)
    if client is None or not secrets.compare_digest(client["secret"], client_secret):
        raise HTTPException(401, detail="invalid_client")
    if resource not in client["resources"]:
        raise HTTPException(400, detail="invalid_target")
    granted = client["scope"] if scope is None else " ".join(set(scope.split()) & set(client["scope"].split()))
    claims = {
        "sub": client_id,
        "azp": client_id,
        "aud": resource,
        "org_id": client["organization_id"],
        "scope": granted,
    }
    return _token_response(_sign(claims), granted)


@app.post("/dev/user-tokens")
async def user_token(request: UserTokenRequest) -> dict[str, Any]:
    if not settings.allow_user_tokens:
        raise HTTPException(404)
    claims = {
        "sub": request.subject,
        "aud": request.audience,
        "org_id": request.organization_id,
        "scope": request.scope,
    }
    return _token_response(_sign(claims), request.scope)
