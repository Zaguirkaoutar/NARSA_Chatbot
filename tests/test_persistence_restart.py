"""Verify conversation & message persistence across fresh app instances."""

from __future__ import annotations

from fastapi.testclient import TestClient

from narsa_chatbot.api.main import create_app


def test_data_persists_after_app_restart(tracked_sessions):
    app1 = create_app()
    with TestClient(app1) as c1:
        r = c1.post("/chat", json={"message": "Bonjour", "language": "fr"})
        assert r.status_code == 200
        sid = r.json()["session_id"]
        tracked_sessions.append(sid)

    # Simulate restart with a brand new FastAPI app instance & fresh DB connections.
    app2 = create_app()
    with TestClient(app2) as c2:
        hist = c2.get(f"/conversations/{sid}/history")
        assert hist.status_code == 200
        msgs = hist.json()["messages"]
        assert len(msgs) == 2
        assert msgs[0]["content"] == "Bonjour"
        assert msgs[1]["sender"] == "assistant"
