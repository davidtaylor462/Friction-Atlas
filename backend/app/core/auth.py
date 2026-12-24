"""Verify Supabase access tokens against the project's public signing keys."""

from dataclasses import dataclass
from uuid import UUID

import httpx
import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import settings

_issuer = f"{settings.supabase_url.rstrip('/')}/auth/v1"
_keys = jwt.PyJWKClient(f"{_issuer}/.well-known/jwks.json", timeout=5)
_bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class Identity:
    user_id: UUID
    email: str
    name: str


def identity(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> Identity:
    unauthorized = HTTPException(401, "invalid_token", headers={"WWW-Authenticate": "Bearer"})
    if credentials is None:
        raise unauthorized
    try:
        key = _keys.get_signing_key_from_jwt(credentials.credentials)
        claims = jwt.decode(
            credentials.credentials,
            key,
            algorithms=["ES256", "RS256"],
            audience="authenticated",
            issuer=_issuer,
            options={"require": ["exp", "sub"]},
        )
        user_id = UUID(claims["sub"])
    except jwt.PyJWKClientConnectionError as exc:
        raise HTTPException(503, "auth_unavailable") from exc
    except (jwt.PyJWTError, ValueError) as exc:
        raise unauthorized from exc
    name = (claims.get("user_metadata") or {}).get("name") or ""
    return Identity(user_id, claims.get("email") or "", name)


def emails_are_confirmed() -> bool:
    """Whether Supabase makes a new account prove its email address. Unknown counts as no."""
    try:
        response = httpx.get(
            f"{settings.supabase_url.rstrip('/')}/auth/v1/settings",
            headers={"apikey": settings.supabase_secret_key},
            timeout=5,
        )
        response.raise_for_status()
        return response.json()["mailer_autoconfirm"] is False
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        return False
