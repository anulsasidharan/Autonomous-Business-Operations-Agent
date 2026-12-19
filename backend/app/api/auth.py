"""Authentication endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from app.core.config import settings
from app.core.security import DEMO_USERS, CurrentUser, create_access_token, get_current_user
from app.schemas import DemoLoginRequest, TokenResponse, User

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/demo-login", response_model=TokenResponse)
async def demo_login(payload: DemoLoginRequest) -> TokenResponse:
    """Issue a JWT for a seeded demo user. Only available when DEMO_MODE=true.

    With Supabase Auth the frontend logs in against Supabase directly and sends the Supabase JWT;
    this backend verifies it with the same secret (SUPABASE_JWT_SECRET).
    """
    if not settings.demo_mode:
        raise HTTPException(404, "demo login is disabled outside DEMO_MODE")
    user = DEMO_USERS.get(payload.role, DEMO_USERS["operator"])
    if payload.email:
        user = CurrentUser(
            user.id, payload.email, payload.email.split("@")[0].replace(".", " ").title(), user.role
        )
    return TokenResponse(access_token=create_access_token(user), user=User(**user.to_dict()))


@router.get("/me", response_model=User)
async def me(user: CurrentUser = Depends(get_current_user)) -> User:
    return User(**user.to_dict())
