"""Session lifecycle management (creation, lookup, expiration, closure)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from narsa_chatbot.config import get_settings
from narsa_chatbot.db.models import ConversationRecord, SessionRecord
from narsa_chatbot.db.repository import (
    create_conversation,
    create_session,
    get_session,
    mark_session_status,
)


class SessionExpiredError(RuntimeError):
    """Raised when a client attempts to use an expired or closed session."""


def start_session(
    *,
    language: str = "fr",
    user_id: int | None = None,
    consent_given: bool = False,
    ttl_minutes: int | None = None,
) -> dict[str, Any]:
    """Create a new tracked session and associated conversation."""
    ttl = ttl_minutes if ttl_minutes is not None else get_settings().session_ttl_minutes
    session_id = str(uuid4())
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    expires_at = now + timedelta(minutes=ttl)

    session = create_session(
        SessionRecord(
            session_id=session_id,
            user_id=user_id,
            language=language,
            status="active",
            consent_given=consent_given,
            expires_at=expires_at,
        ),
        ttl_minutes=ttl,
    )
    create_conversation(
        ConversationRecord(
            session_id=session_id,
            language=language,
            user_id=user_id,
            status="active",
            expires_at=expires_at,
        )
    )
    return session


def fetch_session(session_id: str) -> dict[str, Any] | None:
    """Return session details (automatically marking expired sessions)."""
    return get_session(session_id)


def close_session(session_id: str) -> bool:
    """Mark an active session and its conversation as closed."""
    return mark_session_status(session_id, "closed")
