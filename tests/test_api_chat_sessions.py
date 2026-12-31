"""API integration tests for sessions, chat, history, feedback, FAQ, and errors."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4

from narsa_chatbot.db.models import FaqRecord, SessionRecord
from narsa_chatbot.db.repository import create_faq_entry, create_session


def test_root_and_health_and_security_headers(client):
    root = client.get("/")
    assert root.status_code == 200
    assert "message" in root.json()
    assert root.headers["X-Content-Type-Options"] == "nosniff"
    assert root.headers["X-Frame-Options"] == "DENY"
    assert "X-Request-ID" in root.headers

    health = client.get("/health")
    assert health.status_code == 200
    body = health.json()
    assert body["status"] == "ok"
    assert body["database"]["status"] == "ok"
    assert body["database"]["pooled"] is True
    assert body["ai_engine"]["status"] == "ok"
    assert body["ai_engine"]["corpus_pdfs"] >= 10


def test_session_lifecycle_and_chat_continuity(client, tracked_sessions):
    sess_resp = client.post("/sessions", json={"language": "fr", "consent": True})
    assert sess_resp.status_code == 201
    sid = sess_resp.json()["session_id"]
    tracked_sessions.append(sid)

    get_resp = client.get(f"/sessions/{sid}")
    assert get_resp.status_code == 200
    assert get_resp.json()["status"] == "active"

    # Turn 1: ambiguous permit question -> triggers Hajar's clarification flow.
    c1 = client.post(
        "/chat",
        json={
            "message": "Je veux changer mon permis de conduire",
            "language": "fr",
            "session_id": sid,
        },
    )
    assert c1.status_code == 200
    assert c1.json()["status"] == "clarification"
    assert c1.json()["session_id"] == sid

    # Turn 2: reply "1" -> continues same conversation using persisted state.
    c2 = client.post(
        "/chat", json={"message": "1", "language": "fr", "session_id": sid}
    )
    assert c2.status_code == 200
    assert c2.json()["session_id"] == sid

    hist = client.get(f"/conversations/{sid}/history")
    assert hist.status_code == 200
    msgs = hist.json()["messages"]
    assert len(msgs) == 4
    assert [m["sender"] for m in msgs] == ["user", "assistant", "user", "assistant"]

    # Submit feedback.
    fb = client.post(
        "/feedback",
        json={"session_id": sid, "rating": 4, "comment": "Clair et rapide"},
    )
    assert fb.status_code == 200
    assert fb.json()["sentiment"] == "positive"

    # Close session -> subsequent chat must return 410 Gone.
    closed = client.delete(f"/sessions/{sid}")
    assert closed.status_code == 200
    after_close = client.post(
        "/chat", json={"message": "Bonjour", "language": "fr", "session_id": sid}
    )
    assert after_close.status_code == 410


def test_expired_session_returns_410(client, tracked_sessions):
    sid = f"api-exp-{uuid4()}"
    tracked_sessions.append(sid)
    past = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=10)
    create_session(SessionRecord(session_id=sid, language="fr", expires_at=past))

    resp = client.post(
        "/chat", json={"message": "Bonjour", "language": "fr", "session_id": sid}
    )
    assert resp.status_code == 410


def test_chat_consent_false_and_invalid_inputs(client):
    assert (
        client.post(
            "/chat", json={"message": "Bonjour", "language": "fr", "consent": False}
        ).status_code
        == 400
    )
    assert client.post("/chat", json={"message": "", "language": "fr"}).status_code == 422
    assert (
        client.post("/feedback", json={"session_id": "x", "rating": 9}).status_code == 422
    )
    assert (
        client.post(
            "/feedback", json={"session_id": "missing-session", "rating": 5}
        ).status_code
        == 404
    )
    assert client.get("/conversations/missing-session/history").status_code == 404
    assert client.get("/sessions/missing-session").status_code == 404


def test_public_faq_only_returns_validated_entries(client, tracked_faqs):
    pub = create_faq_entry(
        FaqRecord(
            question="Question publique validée ?",
            answer="Réponse officielle.",
            language="fr",
            category="permis",
            validated=True,
            is_active=True,
        )
    )
    draft = create_faq_entry(
        FaqRecord(
            question="Question brouillon privée ?",
            answer="Brouillon.",
            language="fr",
            category="permis",
            validated=False,
            is_active=True,
        )
    )
    tracked_faqs.extend([pub["id"], draft["id"]])

    resp = client.get("/faq", params={"category": "permis", "language": "fr"})
    assert resp.status_code == 200
    ids = [item["id"] for item in resp.json()]
    assert pub["id"] in ids
    assert draft["id"] not in ids


def test_chat_returns_sourced_excerpt_from_real_pdf(client, tracked_sessions):
    session = client.post("/sessions", json={"language": "fr", "consent": True})
    assert session.status_code == 201
    sid = session.json()["session_id"]
    tracked_sessions.append(sid)

    chat = client.post(
        "/chat",
        json={
            "message": (
                "Quel est le capital de points pendant la periode probatoire "
                "des categories A1 A et B ?"
            ),
            "language": "fr",
            "session_id": sid,
        },
    )
    assert chat.status_code == 200
    body = chat.json()
    assert body["status"] == "success"
    assert body["confident"] is True
    assert body["sources"]
    assert "Permis" in body["sources"][0]["document"]
    assert "vingt" in body["answer"].casefold() or "20" in body["answer"]

    missing = client.post(
        "/chat",
        json={
            "message": "Quelle est la capitale de la Norvege ?",
            "language": "fr",
            "session_id": sid,
        },
    )
    assert missing.status_code == 200
    assert missing.json()["status"] == "fallback"
    assert "Norvege" not in missing.json()["answer"]


def test_conversation_erasure(client, tracked_sessions):
    chat_resp = client.post("/chat", json={"message": "Bonjour", "language": "fr"})
    sid = chat_resp.json()["session_id"]
    tracked_sessions.append(sid)
    assert client.delete(f"/conversations/{sid}").status_code == 200
    assert client.get(f"/conversations/{sid}/history").status_code == 404
    assert client.delete(f"/conversations/{sid}").status_code == 404
