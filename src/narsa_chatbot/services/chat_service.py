"""Service d'orchestration des échanges conversationnels."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from narsa_chatbot.config import get_settings
from narsa_chatbot.db.models import (
    ConversationRecord,
    MessageRecord,
    SessionRecord,
)
from narsa_chatbot.db.repository import (
    add_message,
    create_conversation,
    create_session,
    get_conversation,
    get_session,
    save_clarification_state,
    touch_session,
)
from narsa_chatbot.security.privacy import sanitize_message
from narsa_chatbot.services.rag_adapter import ask_rag_engine
from narsa_chatbot.services.session_service import SessionExpiredError


def _make_title(message: str) -> str:
    compact = " ".join(message.split())
    return compact[:80] + ("..." if len(compact) > 80 else "")


def process_user_message(
    message: str,
    language: str = "fr",
    session_id: str | None = None,
    *,
    user_id: int | None = None,
    consent: bool | None = None,
) -> dict[str, Any]:
    """Process a user chat message end-to-end with persistence and Hajar's RAG."""
    settings = get_settings()
    cleaned_message = sanitize_message(message, max_length=settings.max_message_length)

    if consent is False:
        raise ValueError(
            "Le consentement est requis pour enregistrer et traiter votre conversation."
        )

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    expires_at = now + timedelta(minutes=settings.session_ttl_minutes)
    consent_flag = True if consent is None else consent

    if session_id:
        existing_session = get_session(session_id)
        if existing_session is not None:
            if existing_session["status"] == "expired":
                raise SessionExpiredError(
                    "Votre session a expiré. Veuillez démarrer une nouvelle conversation."
                )
            if existing_session["status"] == "closed":
                raise SessionExpiredError(
                    "Cette conversation est clôturée. Veuillez démarrer une nouvelle session."
                )
            touch_session(session_id, ttl_minutes=settings.session_ttl_minutes)
        else:
            existing_conv = get_conversation(session_id)
            if (
                existing_conv is not None
                and existing_conv["status"] in {"expired", "closed"}
            ):
                raise SessionExpiredError(
                    "Cette session n'est plus active. Veuillez démarrer une nouvelle conversation."
                )
            create_session(
                SessionRecord(
                    session_id=session_id,
                    user_id=user_id,
                    language=language,
                    status="active",
                    consent_given=consent_flag,
                    expires_at=expires_at,
                ),
                ttl_minutes=settings.session_ttl_minutes,
            )
    else:
        session_id = str(uuid4())
        create_session(
            SessionRecord(
                session_id=session_id,
                user_id=user_id,
                language=language,
                status="active",
                consent_given=consent_flag,
                expires_at=expires_at,
            ),
            ttl_minutes=settings.session_ttl_minutes,
        )

    conversation = create_conversation(
        ConversationRecord(
            session_id=session_id,
            language=language,
            user_id=user_id,
            title=_make_title(cleaned_message),
            status="active",
            expires_at=expires_at,
        )
    )
    persisted_conv = get_conversation(conversation["session_id"])
    prior_state = persisted_conv.get("clarification_state") if persisted_conv else None

    # Save user message before invoking AI engine so exchanges are always traceable.
    add_message(
        MessageRecord(
            session_id=session_id,
            sender="user",
            content=cleaned_message,
            language=language,
            status="received",
        )
    )

    ai_result = ask_rag_engine(
        cleaned_message,
        requested_language=language,
        clarification_state_data=prior_state,
    )

    # Persist or clear multi-turn clarification state.
    save_clarification_state(session_id, ai_result.clarification_state)

    assistant_msg = add_message(
        MessageRecord(
            session_id=session_id,
            sender="assistant",
            content=ai_result.answer,
            language=ai_result.detected_language if language == "auto" else language,
            confidence=1.0 if ai_result.confident else 0.0,
            sources=ai_result.sources,
            response_time_ms=ai_result.response_time_ms,
            engine_mode=ai_result.engine_mode,
            status=ai_result.status,
        )
    )

    return {
        "answer": ai_result.answer,
        "status": ai_result.status,
        "language": ai_result.detected_language if language == "auto" else language,
        "detected_language": ai_result.detected_language,
        "session_id": session_id,
        "message_id": assistant_msg["id"],
        "kind": ai_result.kind,
        "confident": ai_result.confident,
        "sources": ai_result.sources,
        "response_time_ms": ai_result.response_time_ms,
        "engine_mode": ai_result.engine_mode,
    }
