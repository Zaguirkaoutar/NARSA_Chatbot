"""Dataclass models for PostgreSQL persistence."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID


@dataclass
class UserRecord:
    """User account record (citizen, supervisor, or admin)."""

    username: str
    email: str
    password_hash: str
    role: str = "user"
    is_active: bool = True
    consent_given: bool = False


@dataclass(frozen=True)
class AuthTokenRecord:
    """Persisted JWT metadata used for revocation and refresh rotation."""

    jti: UUID
    family_id: UUID
    user_id: int
    token_type: str
    issued_at: datetime
    expires_at: datetime


@dataclass
class SessionRecord:
    """Tracked user session with expiration metadata."""

    session_id: str
    language: str = "fr"
    user_id: int | None = None
    status: str = "active"
    consent_given: bool = False
    expires_at: datetime | None = None


@dataclass
class ConversationRecord:
    """Structure d'une conversation persistée."""

    session_id: str
    language: str = "fr"
    user_id: int | None = None
    title: str | None = None
    status: str = "active"
    expires_at: datetime | None = None


@dataclass
class MessageRecord:
    """Structure d'un message persisté."""

    session_id: str
    sender: str
    content: str
    language: str = "fr"
    intent: str | None = None
    confidence: float | None = None
    sources: list[dict[str, Any]] = field(default_factory=list)
    response_time_ms: float | None = None
    engine_mode: str | None = None
    status: str = "success"


@dataclass
class FeedbackRecord:
    """Structure d'un feedback utilisateur."""

    session_id: str
    rating: int
    comment: str = ""
    message_id: int | None = None
    user_id: int | None = None
    sentiment: str | None = None


@dataclass
class FaqRecord:
    """Structure d'une entrée FAQ administrable."""

    question: str
    answer: str
    language: str = "fr"
    category: str = "general"
    source: str = ""
    validated: bool = False
    is_active: bool = True


@dataclass
class AuditLogRecord:
    """Structure d'une trace d'audit sans données personnelles sensibles."""

    action: str
    resource_type: str
    resource_id: str | None = None
    actor_user_id: int | None = None
    details: dict[str, Any] = field(default_factory=dict)
    ip_address: str | None = None
