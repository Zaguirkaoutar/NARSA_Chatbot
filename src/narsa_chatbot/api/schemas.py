"""Schémas Pydantic v2 partagés pour l'API FastAPI."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

AllowedLanguage = Literal["fr", "ar", "darija", "darija_ar", "darija_lat", "auto"]
AllowedRole = Literal["user", "supervisor", "admin"]


# ---------------------------------------------------------------------------
# Public Chat & Sessions
# ---------------------------------------------------------------------------


class SourceResponse(BaseModel):
    document: str
    page_start: int
    page_end: int
    chunk_id: str


class SessionCreateRequest(BaseModel):
    language: AllowedLanguage = "fr"
    consent: bool = True


class SessionResponse(BaseModel):
    session_id: str
    language: str
    status: str
    consent_given: bool
    user_id: int | None = None
    created_at: datetime
    last_activity_at: datetime
    expires_at: datetime


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    language: AllowedLanguage = "fr"
    session_id: str | None = Field(default=None, max_length=128)
    consent: bool | None = None

    @field_validator("message")
    @classmethod
    def validate_non_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Le message ne peut pas être vide.")
        return stripped


class ChatResponse(BaseModel):
    answer: str
    status: str
    language: str
    session_id: str
    detected_language: str | None = None
    message_id: int | None = None
    kind: str | None = None
    confident: bool = False
    sources: list[SourceResponse] = Field(default_factory=list)
    response_time_ms: float = 0.0
    engine_mode: str = "rag-extractive"


class FeedbackRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=128)
    rating: int = Field(ge=1, le=5)
    comment: str = Field(default="", max_length=1000)
    message_id: int | None = None


class FeedbackResponse(BaseModel):
    id: int | None = None
    message: str
    rating: int
    sentiment: str | None = None


class MessageResponse(BaseModel):
    id: int
    sender: str
    content: str
    language: str = "fr"
    confidence: float | None = None
    sources: list[dict[str, Any]] = Field(default_factory=list)
    response_time_ms: float | None = None
    engine_mode: str | None = None
    status: str = "success"
    created_at: datetime


class HistoryResponse(BaseModel):
    session_id: str
    messages: list[MessageResponse]


# ---------------------------------------------------------------------------
# Auth & Users
# ---------------------------------------------------------------------------


class RegisterRequest(BaseModel):
    username: str = Field(min_length=3, max_length=80, pattern=r"^[A-Za-z0-9_.-]+$")
    email: str = Field(min_length=5, max_length=180)
    password: str = Field(min_length=8, max_length=128)
    consent_given: bool = False

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        email = value.strip().lower()
        if "@" not in email or "." not in email.split("@")[-1]:
            raise ValueError("Adresse email invalide.")
        return email


class LoginRequest(BaseModel):
    identifier: str = Field(min_length=1, max_length=180)
    password: str = Field(min_length=1, max_length=128)


class UserResponse(BaseModel):
    id: int
    username: str
    email: str
    role: str
    is_active: bool
    consent_given: bool
    created_at: datetime
    updated_at: datetime
    last_login_at: datetime | None = None
    conversation_count: int | None = None


class AuthTokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    expires_in: int
    token_type: str = "bearer"
    user: UserResponse


class RefreshTokenRequest(BaseModel):
    refresh_token: str = Field(min_length=1, max_length=4096)


class AdminUserUpdateRequest(BaseModel):
    is_active: bool | None = None
    role: AllowedRole | None = None


# ---------------------------------------------------------------------------
# FAQ
# ---------------------------------------------------------------------------


class FaqCreateRequest(BaseModel):
    question: str = Field(min_length=3, max_length=1000)
    answer: str = Field(min_length=3, max_length=5000)
    language: AllowedLanguage = "fr"
    category: str = Field(default="general", min_length=1, max_length=100)
    source: str = Field(default="", max_length=255)
    validated: bool = False
    is_active: bool = True


class FaqUpdateRequest(BaseModel):
    question: str | None = Field(default=None, min_length=3, max_length=1000)
    answer: str | None = Field(default=None, min_length=3, max_length=5000)
    language: AllowedLanguage | None = None
    category: str | None = Field(default=None, min_length=1, max_length=100)
    source: str | None = Field(default=None, max_length=255)
    validated: bool | None = None
    is_active: bool | None = None


class FaqResponse(BaseModel):
    id: int
    question: str
    answer: str
    language: str
    category: str
    source: str
    validated: bool
    is_active: bool
    created_at: datetime
    updated_at: datetime


# ---------------------------------------------------------------------------
# Pagination & Admin Responses
# ---------------------------------------------------------------------------


class PaginatedResponse(BaseModel):
    items: list[dict[str, Any]]
    total: int
    limit: int
    offset: int
