"""Integration tests for PostgreSQL repository CRUD and integrity checks."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from narsa_chatbot.db.models import (
    AuditLogRecord,
    ConversationRecord,
    FaqRecord,
    FeedbackRecord,
    MessageRecord,
    SessionRecord,
    UserRecord,
)
from narsa_chatbot.db.repository import (
    add_message,
    create_audit_log,
    create_conversation,
    create_faq_entry,
    create_feedback,
    create_session,
    create_user,
    delete_conversation,
    delete_faq_entry,
    get_admin_stats,
    get_conversation,
    get_conversation_history,
    get_session,
    get_user_by_username_or_email,
    list_audit_logs,
    list_faq_entries,
    list_feedbacks,
    save_clarification_state,
    update_faq_entry,
    update_user_admin,
)
from narsa_chatbot.security.auth import hash_password


def test_conversation_messages_feedback_crud(tracked_sessions):
    sid = f"repo-{uuid4()}"
    tracked_sessions.append(sid)

    conv = create_conversation(ConversationRecord(session_id=sid, language="fr"))
    assert conv["session_id"] == sid

    m1 = add_message(MessageRecord(session_id=sid, sender="user", content="Bonjour"))
    m2 = add_message(
        MessageRecord(
            session_id=sid,
            sender="assistant",
            content="Bonjour !",
            sources=[{"document": "guide.pdf", "page_start": 1, "page_end": 1, "chunk_id": "c1"}],
            response_time_ms=12.5,
            engine_mode="rag-extractive",
            status="success",
        )
    )
    assert m1["sender"] == "user"
    assert m2["sources"][0]["document"] == "guide.pdf"

    history = get_conversation_history(sid)
    assert [m["id"] for m in history] == [m1["id"], m2["id"]]

    fb = create_feedback(
        FeedbackRecord(session_id=sid, rating=5, comment="Excellent", message_id=m2["id"])
    )
    assert fb["sentiment"] == "positive"

    state = {"initial_question": "changer permis", "ambiguity": {"reason": "x", "options": ["renewal"], "language": "fr"}, "prompt": "?", "replies": []}
    save_clarification_state(sid, state)
    assert get_conversation(sid)["clarification_state"]["initial_question"] == "changer permis"
    save_clarification_state(sid, None)
    assert get_conversation(sid)["clarification_state"] is None

    fb_items, fb_total = list_feedbacks(rating=5)
    assert fb_total >= 1
    assert any(item["id"] == fb["id"] for item in fb_items)

    assert delete_conversation(sid) is True
    assert get_conversation(sid) is None


def test_repository_integrity_errors():
    with pytest.raises(ValueError):
        add_message(MessageRecord(session_id="missing-xyz", sender="bot", content="hi"))
    with pytest.raises(ValueError):
        add_message(MessageRecord(session_id="missing-xyz", sender="user", content="hi"))
    with pytest.raises(ValueError):
        create_feedback(FeedbackRecord(session_id="missing-xyz", rating=6))
    with pytest.raises(ValueError):
        create_feedback(FeedbackRecord(session_id="missing-xyz", rating=4))


def test_session_auto_expiry(tracked_sessions):
    sid = f"exp-{uuid4()}"
    tracked_sessions.append(sid)
    past = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=5)
    create_session(SessionRecord(session_id=sid, language="fr", expires_at=past))
    sess = get_session(sid)
    assert sess is not None
    assert sess["status"] == "expired"


def test_user_duplicate_and_audit_and_faq_crud(make_user, tracked_faqs):
    user, _, _ = make_user("user")
    with pytest.raises(ValueError):
        create_user(
            UserRecord(
                username=user["username"],
                email="other@narsa.local",
                password_hash=hash_password("Password123!"),
            )
        )
    found = get_user_by_username_or_email(user["email"].upper())
    assert found["id"] == user["id"]
    updated = update_user_admin(user["id"], is_active=False)
    assert updated["is_active"] is False

    create_audit_log(
        AuditLogRecord(
            actor_user_id=user["id"],
            action="test_action",
            resource_type="user",
            resource_id=str(user["id"]),
        )
    )
    logs, total_logs = list_audit_logs(limit=10)
    assert total_logs >= 1
    assert any(entry["action"] == "test_action" for entry in logs)

    faq = create_faq_entry(
        FaqRecord(
            question="FAQ test ?",
            answer="Réponse test.",
            language="fr",
            category="permis",
            validated=False,
        )
    )
    tracked_faqs.append(faq["id"])
    faq_upd = update_faq_entry(faq["id"], {"validated": True})
    assert faq_upd["validated"] is True
    items, _ = list_faq_entries(validated_only=True, active_only=True, search="FAQ test")
    assert any(item["id"] == faq["id"] for item in items)
    assert delete_faq_entry(faq["id"]) is True
    tracked_faqs.remove(faq["id"])

    stats = get_admin_stats()
    assert "total_conversations" in stats
    assert "avg_response_time_ms" in stats
