"""Authentication and citizen account routes."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status

from narsa_chatbot.api.schemas import (
    AuthTokenResponse,
    LoginRequest,
    PaginatedResponse,
    RefreshTokenRequest,
    RegisterRequest,
    UserResponse,
)
from narsa_chatbot.db.models import UserRecord
from narsa_chatbot.db.repository import (
    create_user,
    get_user_by_username_or_email,
    list_conversations,
    revoke_auth_token_family,
    touch_user_last_login,
)
from narsa_chatbot.security.auth import (
    get_current_token_payload,
    get_current_user,
    hash_password,
    issue_token_pair,
    refresh_token_pair,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=AuthTokenResponse, status_code=status.HTTP_201_CREATED)
def register(request: RegisterRequest):
    """Register a standard citizen user account (role is always 'user')."""
    try:
        user = create_user(
            UserRecord(
                username=request.username,
                email=request.email,
                password_hash=hash_password(request.password),
                role="user",
                is_active=True,
                consent_given=request.consent_given,
            )
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return issue_token_pair(user)


@router.post("/login", response_model=AuthTokenResponse)
def login(request: LoginRequest):
    """Authenticate a user, supervisor, or administrator and issue a JWT."""
    user_with_pw = get_user_by_username_or_email(
        request.identifier, include_password=True
    )
    if (
        user_with_pw is None
        or not verify_password(request.password, user_with_pw["password_hash"])
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Identifiants invalides.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user_with_pw["is_active"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Ce compte est désactivé.",
        )
    touch_user_last_login(user_with_pw["id"])
    user = {k: v for k, v in user_with_pw.items() if k != "password_hash"}
    return issue_token_pair(user)


@router.post("/refresh", response_model=AuthTokenResponse)
def refresh(request: RefreshTokenRequest):
    """Rotate a refresh token and revoke its predecessor."""
    return refresh_token_pair(request.refresh_token)


@router.post("/logout")
def logout(
    current_user: dict[str, Any] = Depends(get_current_user),
    token_payload: dict[str, Any] = Depends(get_current_token_payload),
):
    """Revoke the authenticated access token and its complete token family."""
    revoke_auth_token_family(
        UUID(token_payload["family_id"]),
        current_user["id"],
    )
    return {"message": "Déconnexion réussie."}


@router.get("/me", response_model=UserResponse)
def me(current_user: dict[str, Any] = Depends(get_current_user)):
    """Return the authenticated user's profile."""
    return current_user


@router.get("/conversations", response_model=PaginatedResponse)
def my_conversations(
    current_user: dict[str, Any] = Depends(get_current_user),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    """List conversations belonging to the currently authenticated user."""
    items, total = list_conversations(
        user_id=current_user["id"], limit=limit, offset=offset
    )
    return {"items": items, "total": total, "limit": limit, "offset": offset}
