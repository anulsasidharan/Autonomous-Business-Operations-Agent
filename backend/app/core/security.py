"""JWT authentication + role based access control.

TEACHING POINT: the backend never trusts the browser. Every protected route
requires a signed JWT. In DEMO_MODE we mint our own tokens; with Supabase the
same verification code accepts Supabase-issued tokens because they are HS256
tokens signed with the project's JWT secret.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass
from typing import Literal

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import settings

Role = Literal["admin", "operator", "viewer"]
ROLE_RANK: dict[str, int] = {"viewer": 1, "operator": 2, "admin": 3}

bearer = HTTPBearer(auto_error=False)


@dataclass
class CurrentUser:
    id: str
    email: str
    full_name: str
    role: str

    def to_dict(self) -> dict:
        return {"id": self.id, "email": self.email, "full_name": self.full_name, "role": self.role}


def create_access_token(user: CurrentUser, expires_minutes: int | None = None) -> str:
    now = int(time.time())
    payload = {
        "sub": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "role": "authenticated",  # Supabase-compatible top-level role
        "app_metadata": {"role": user.role},
        "iat": now,
        "exp": now + 60 * (expires_minutes or settings.jwt_expire_minutes),
        "jti": uuid.uuid4().hex,
    }
    return jwt.encode(payload, settings.effective_jwt_secret, algorithm=settings.jwt_algorithm)


def decode_token(token: str) -> dict:
    try:
        return jwt.decode(
            token,
            settings.effective_jwt_secret,
            algorithms=[settings.jwt_algorithm],
            options={"verify_aud": False},
        )
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Token expired") from exc
    except jwt.PyJWTError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid token") from exc


def user_from_claims(claims: dict) -> CurrentUser:
    app_meta = claims.get("app_metadata") or {}
    user_meta = claims.get("user_metadata") or {}
    role = app_meta.get("role") or claims.get("app_role") or "viewer"
    if role not in ROLE_RANK:
        role = "viewer"
    return CurrentUser(
        id=str(claims.get("sub")),
        email=claims.get("email", ""),
        full_name=claims.get("full_name") or user_meta.get("full_name") or claims.get("email", "User"),
        role=role,
    )


async def get_current_user(
    request: Request, credentials: HTTPAuthorizationCredentials | None = Depends(bearer)
) -> CurrentUser:
    if credentials is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing bearer token")
    user = user_from_claims(decode_token(credentials.credentials))
    request.state.user = user
    return user


def require_role(minimum: Role):
    """Dependency factory: `Depends(require_role("operator"))` allows operator and admin."""

    async def _checker(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if ROLE_RANK.get(user.role, 0) < ROLE_RANK[minimum]:
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"Requires role '{minimum}' or higher")
        return user

    return _checker


DEMO_USERS: dict[str, CurrentUser] = {
    "admin": CurrentUser("00000000-0000-4000-8000-000000000001", "admin@meridian.demo", "Ava Admin", "admin"),
    "operator": CurrentUser(
        "00000000-0000-4000-8000-000000000002", "olivia.ops@meridian.demo", "Olivia Operator", "operator"
    ),
    "viewer": CurrentUser(
        "00000000-0000-4000-8000-000000000003", "vic.viewer@meridian.demo", "Vic Viewer", "viewer"
    ),
}
