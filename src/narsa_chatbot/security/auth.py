"""Authentication and authorization helpers (scrypt password hashing + JWT)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID, uuid4

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from narsa_chatbot.config import get_settings
from narsa_chatbot.db.models import AuthTokenRecord
from narsa_chatbot.db.repository import (
    create_auth_token_pair,
    get_active_auth_token,
    get_user_by_id,
    rotate_refresh_token_pair,
)

SCRYPT_N = 16384
SCRYPT_R = 8
SCRYPT_P = 1
JWT_ALGORITHM = "HS256"

bearer_scheme = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    """Hash a password using stdlib scrypt with a random 16-byte salt."""
    if not password or len(password) < 8:
        raise ValueError("Le mot de passe doit contenir au moins 8 caractères.")
    salt = os.urandom(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P
    )
    salt_b64 = base64.b64encode(salt).decode("ascii")
    hash_b64 = base64.b64encode(digest).decode("ascii")
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${salt_b64}${hash_b64}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a password against a stored scrypt hash in constant time."""
    if not password or not stored_hash:
        return False
    try:
        scheme, n_s, r_s, p_s, salt_b64, hash_b64 = stored_hash.split("$")
        if scheme != "scrypt":
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(hash_b64)
        computed = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=int(n_s),
            r=int(r_s),
            p=int(p_s),
        )
        return hmac.compare_digest(computed, expected)
    except (ValueError, TypeError):
        return False


def create_access_token(
    user: dict[str, Any], *, expires_minutes: int | None = None
) -> str:
    """Issue a signed JWT access token for an authenticated user."""
    settings = get_settings()
    ttl = expires_minutes if expires_minutes is not None else settings.admin_jwt_expire_minutes
    now = datetime.now(timezone.utc)
    return _encode_token(
        user,
        token_type="access",
        jti=uuid4(),
        family_id=uuid4(),
        issued_at=now,
        expires_at=now + timedelta(minutes=ttl),
    )


def _encode_token(
    user: dict[str, Any],
    *,
    token_type: str,
    jti: UUID,
    family_id: UUID,
    issued_at: datetime,
    expires_at: datetime,
) -> str:
    payload = {
        "sub": str(user["id"]),
        "username": user["username"],
        "role": user["role"],
        "token_type": token_type,
        "jti": str(jti),
        "family_id": str(family_id),
        "iat": int(issued_at.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    return jwt.encode(
        payload, get_settings().admin_jwt_secret, algorithm=JWT_ALGORITHM
    )


def _build_token_pair(
    user: dict[str, Any],
    *,
    family_id: UUID,
    issued_at: datetime,
    family_expires_at: datetime,
) -> tuple[dict[str, Any], tuple[AuthTokenRecord, AuthTokenRecord]]:
    settings = get_settings()
    access_expires_at = min(
        issued_at + timedelta(minutes=settings.admin_jwt_expire_minutes),
        family_expires_at,
    )
    access_jti = uuid4()
    refresh_jti = uuid4()
    access_token = _encode_token(
        user,
        token_type="access",
        jti=access_jti,
        family_id=family_id,
        issued_at=issued_at,
        expires_at=access_expires_at,
    )
    refresh_token = _encode_token(
        user,
        token_type="refresh",
        jti=refresh_jti,
        family_id=family_id,
        issued_at=issued_at,
        expires_at=family_expires_at,
    )
    records = (
        AuthTokenRecord(
            jti=access_jti,
            family_id=family_id,
            user_id=user["id"],
            token_type="access",
            issued_at=issued_at,
            expires_at=access_expires_at,
        ),
        AuthTokenRecord(
            jti=refresh_jti,
            family_id=family_id,
            user_id=user["id"],
            token_type="refresh",
            issued_at=issued_at,
            expires_at=family_expires_at,
        ),
    )
    response = {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "expires_in": max(0, int((access_expires_at - issued_at).total_seconds())),
        "token_type": "bearer",
        "user": user,
    }
    return response, records


def issue_token_pair(user: dict[str, Any]) -> dict[str, Any]:
    """Issue and persist an access/refresh token pair for a user."""
    now = datetime.now(timezone.utc)
    family_id = uuid4()
    expires_at = now + timedelta(
        days=get_settings().admin_refresh_token_expire_days
    )
    response, records = _build_token_pair(
        user,
        family_id=family_id,
        issued_at=now,
        family_expires_at=expires_at,
    )
    create_auth_token_pair(records)
    return response


def decode_access_token(token: str) -> dict[str, Any]:
    """Decode and validate an access JWT's signature, type and token identifiers."""
    return _decode_token(token, expected_type="access")


def decode_refresh_token(token: str) -> dict[str, Any]:
    """Decode and validate a refresh JWT's signature, type and token identifiers."""
    return _decode_token(token, expected_type="refresh")


def _decode_token(token: str, *, expected_type: str) -> dict[str, Any]:
    settings = get_settings()
    try:
        payload = jwt.decode(
            token, settings.admin_jwt_secret, algorithms=[JWT_ALGORITHM]
        )
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Jeton d'authentification expiré.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    except jwt.InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Jeton d'authentification invalide.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    if (
        payload.get("token_type") != expected_type
        or not str(payload.get("sub", "")).isdigit()
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Type de jeton invalide.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        UUID(payload["jti"])
        UUID(payload["family_id"])
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Jeton d'authentification invalide.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    return payload


def refresh_token_pair(token: str) -> dict[str, Any]:
    """Rotate a refresh token once; reuse invalidates the whole token family."""
    payload = decode_refresh_token(token)
    user_id = int(payload["sub"])
    family_id = UUID(payload["family_id"])
    user = get_user_by_id(user_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Compte introuvable.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    issued_at = datetime.now(timezone.utc)
    family_expires_at = datetime.fromtimestamp(payload["exp"], tz=timezone.utc)
    response, records = _build_token_pair(
        user,
        family_id=family_id,
        issued_at=issued_at,
        family_expires_at=family_expires_at,
    )
    result = rotate_refresh_token_pair(
        UUID(payload["jti"]),
        user_id,
        family_id,
        records,
    )
    if result != "rotated":
        detail = (
            "Ce compte est désactivé."
            if result == "inactive"
            else "Jeton de renouvellement invalide, expiré ou déjà utilisé."
        )
        raise HTTPException(
            status_code=(
                status.HTTP_403_FORBIDDEN
                if result == "inactive"
                else status.HTTP_401_UNAUTHORIZED
            ),
            detail=detail,
            headers={"WWW-Authenticate": "Bearer"},
        )
    return response


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_current_auth_context(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Validate both JWT claims and persistent revocation state."""
    if credentials is None or not credentials.credentials:
        raise _unauthorized("Authentification requise.")
    payload = decode_access_token(credentials.credentials)
    user_id = int(payload["sub"])
    token = get_active_auth_token(UUID(payload["jti"]))
    if (
        token is None
        or token["user_id"] != user_id
        or token["family_id"] != UUID(payload["family_id"])
        or token["token_type"] != "access"
    ):
        raise _unauthorized("Jeton d'authentification révoqué ou invalide.")
    user = get_user_by_id(user_id)
    if user is None or not user["is_active"]:
        raise _unauthorized("Compte introuvable ou désactivé.")
    return user, payload


def get_current_user(
    context: tuple[dict[str, Any], dict[str, Any]] = Depends(get_current_auth_context),
) -> dict[str, Any]:
    """Require a valid Bearer JWT belonging to an active user."""
    return context[0]


def get_current_token_payload(
    context: tuple[dict[str, Any], dict[str, Any]] = Depends(get_current_auth_context),
) -> dict[str, Any]:
    """Return claims from the already validated access-token context."""
    return context[1]


def get_optional_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> dict[str, Any] | None:
    """Return the current user when a valid Bearer token is provided, else None."""
    if credentials is None or not credentials.credentials:
        return None
    try:
        return get_current_auth_context(credentials)[0]
    except HTTPException:
        return None


def require_staff(
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """Allow read access to back-office for admin and supervisor roles."""
    if current_user["role"] not in {"admin", "supervisor"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Accès réservé à l'administration.",
        )
    return current_user


def require_admin(
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """Allow mutating administrative actions strictly to admin role."""
    if current_user["role"] != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Action réservée aux administrateurs.",
        )
    return current_user
