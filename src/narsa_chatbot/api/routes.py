"""Public chatbot, session, history, feedback, and FAQ routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status

from narsa_chatbot.api.schemas import (
    ChatRequest,
    ChatResponse,
    FaqResponse,
    FeedbackRequest,
    FeedbackResponse,
    HistoryResponse,
    SessionCreateRequest,
    SessionResponse,
)
from narsa_chatbot.db.models import FeedbackRecord
from narsa_chatbot.db.repository import (
    create_feedback,
    delete_conversation,
    get_conversation,
    get_conversation_history,
    list_faq_entries,
)
from narsa_chatbot.security.auth import get_optional_user
from narsa_chatbot.services.chat_service import process_user_message
from narsa_chatbot.services.session_service import (
    SessionExpiredError,
    close_session,
    fetch_session,
    start_session,
)

router = APIRouter()


@router.post("/sessions", response_model=SessionResponse, status_code=status.HTTP_201_CREATED)
def create_user_session(
    request: SessionCreateRequest,
    current_user: dict[str, Any] | None = Depends(get_optional_user),
):
    """Create a new tracked conversation session with expiration."""
    session = start_session(
        language=request.language,
        user_id=current_user["id"] if current_user else None,
        consent_given=request.consent,
    )
    return session


@router.get("/sessions/{session_id}", response_model=SessionResponse)
def get_user_session(session_id: str):
    """Inspect a session and its active/expired/closed status."""
    session = fetch_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session introuvable.")
    return session


@router.delete("/sessions/{session_id}")
def end_user_session(session_id: str):
    """Close an active user session."""
    closed = close_session(session_id)
    if not closed:
        raise HTTPException(status_code=404, detail="Session introuvable.")
    return {"message": "Session clôturée.", "session_id": session_id}


@router.post("/chat", response_model=ChatResponse)
def chat(
    request: ChatRequest,
    current_user: dict[str, Any] | None = Depends(get_optional_user),
):
    """Receive a user message, query Hajar's RAG engine, and persist the turn."""
    try:
        return process_user_message(
            message=request.message,
            language=request.language,
            session_id=request.session_id,
            user_id=current_user["id"] if current_user else None,
            consent=request.consent,
        )
    except SessionExpiredError as exc:
        raise HTTPException(status_code=status.HTTP_410_GONE, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/conversations/{session_id}/history", response_model=HistoryResponse)
def get_history(
    session_id: str,
    limit: int = Query(default=200, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
):
    """Retrieve the ordered message history for a conversation."""
    conversation = get_conversation(session_id)
    if conversation is None:
        raise HTTPException(
            status_code=404,
            detail="Conversation introuvable ou historique vide.",
        )
    history = get_conversation_history(session_id, limit=limit, offset=offset)
    if not history:
        raise HTTPException(
            status_code=404,
            detail="Conversation introuvable ou historique vide.",
        )
    return {"session_id": session_id, "messages": history}


@router.delete("/conversations/{session_id}")
def erase_conversation(session_id: str):
    """Delete a conversation and its messages/feedbacks (Law 09-08 erasure)."""
    deleted = delete_conversation(session_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Conversation introuvable.")
    return {"message": "Conversation supprimée.", "session_id": session_id}


@router.post("/feedback", response_model=FeedbackResponse)
def submit_feedback(
    request: FeedbackRequest,
    current_user: dict[str, Any] | None = Depends(get_optional_user),
):
    """Persist user satisfaction feedback linked to a conversation."""
    try:
        created = create_feedback(
            FeedbackRecord(
                session_id=request.session_id,
                rating=request.rating,
                comment=request.comment,
                message_id=request.message_id,
                user_id=current_user["id"] if current_user else None,
            )
        )
        return {
            "id": created["id"],
            "message": "Feedback enregistré avec succès.",
            "rating": created["rating"],
            "sentiment": created["sentiment"],
        }
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/faq", response_model=list[FaqResponse])
def get_public_faq(
    language: str | None = Query(default=None),
    category: str | None = Query(default=None),
    q: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=50, ge=1, le=200),
):
    """Return validated, active FAQ entries for the chatbot interface."""
    items, _ = list_faq_entries(
        language=language,
        category=category,
        search=q,
        validated_only=True,
        active_only=True,
        limit=limit,
    )
    return items
