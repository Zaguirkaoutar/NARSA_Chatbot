"""Security and functional tests for authentication and admin back-office APIs."""

from __future__ import annotations

from narsa_chatbot.security.auth import create_access_token


def test_register_login_and_me(client):
    from uuid import uuid4

    from narsa_chatbot.db.database import db_session

    suffix = uuid4().hex[:8]
    username = f"citizen_{suffix}"
    email = f"citizen_{suffix}@narsa.local"
    password = "CitizenPass!2026"

    reg = client.post(
        "/auth/register",
        json={
            "username": username,
            "email": email,
            "password": password,
            "consent_given": True,
        },
    )
    assert reg.status_code == 201
    user_id = reg.json()["user"]["id"]
    assert reg.json()["user"]["role"] == "user"
    assert reg.json()["refresh_token"]
    assert reg.json()["expires_in"] > 0

    try:
        # Duplicate register must conflict.
        dup = client.post(
            "/auth/register",
            json={"username": username, "email": email, "password": password},
        )
        assert dup.status_code == 409

        # Bad password must return 401.
        bad = client.post(
            "/auth/login", json={"identifier": username, "password": "WrongPassword!"}
        )
        assert bad.status_code == 401

        login = client.post(
            "/auth/login", json={"identifier": email, "password": password}
        )
        assert login.status_code == 200
        token = login.json()["access_token"]
        assert login.headers["Cache-Control"] == "no-store"

        me = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert me.status_code == 200
        assert me.json()["username"] == username

        my_convs = client.get(
            "/auth/conversations", headers={"Authorization": f"Bearer {token}"}
        )
        assert my_convs.status_code == 200
        assert "items" in my_convs.json()
    finally:
        with db_session() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM users WHERE id = %s", (user_id,))


def test_refresh_rotates_tokens_and_replay_revokes_family(client, make_user):
    user, _, password = make_user("user")
    login = client.post(
        "/auth/login",
        json={"identifier": user["username"], "password": password},
    )
    assert login.status_code == 200
    original = login.json()

    refreshed = client.post(
        "/auth/refresh", json={"refresh_token": original["refresh_token"]}
    )
    assert refreshed.status_code == 200
    rotated = refreshed.json()
    assert rotated["refresh_token"] != original["refresh_token"]
    assert (
        client.get(
            "/auth/me",
            headers={"Authorization": f"Bearer {rotated['access_token']}"},
        ).status_code
        == 200
    )
    assert (
        client.get(
            "/auth/me",
            headers={"Authorization": f"Bearer {original['access_token']}"},
        ).status_code
        == 401
    )

    replay = client.post(
        "/auth/refresh", json={"refresh_token": original["refresh_token"]}
    )
    assert replay.status_code == 401
    assert (
        client.get(
            "/auth/me",
            headers={"Authorization": f"Bearer {rotated['access_token']}"},
        ).status_code
        == 401
    )


def test_logout_revokes_access_and_refresh_tokens(client, make_user):
    user, _, password = make_user("user")
    login = client.post(
        "/auth/login",
        json={"identifier": user["username"], "password": password},
    )
    tokens = login.json()
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}

    assert client.post("/auth/logout", headers=headers).status_code == 200
    assert client.get("/auth/me", headers=headers).status_code == 401
    assert (
        client.post(
            "/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
        ).status_code
        == 401
    )


def test_refresh_rejects_access_token(client, make_user):
    _, access_token, _ = make_user("user")
    response = client.post(
        "/auth/refresh", json={"refresh_token": access_token}
    )
    assert response.status_code == 401


def test_admin_endpoints_reject_unauthorized_and_non_admin(client, make_user):
    # No token -> 401.
    assert client.get("/admin/api/stats").status_code == 401
    assert client.get("/admin/api/users").status_code == 401
    assert client.get("/admin/api/conversations").status_code == 401

    # Invalid token -> 401.
    assert (
        client.get(
            "/admin/api/stats", headers={"Authorization": "Bearer invalid.jwt.token"}
        ).status_code
        == 401
    )

    # Expired token -> 401.
    user, _, _ = make_user("admin")
    expired = create_access_token(user, expires_minutes=-5)
    assert (
        client.get(
            "/admin/api/stats", headers={"Authorization": f"Bearer {expired}"}
        ).status_code
        == 401
    )

    # Standard citizen -> 403.
    _, user_token, _ = make_user("user")
    assert (
        client.get(
            "/admin/api/stats", headers={"Authorization": f"Bearer {user_token}"}
        ).status_code
        == 403
    )

    # Supervisor can read stats, cannot mutate FAQ.
    _, sup_token, _ = make_user("supervisor")
    assert (
        client.get(
            "/admin/api/stats", headers={"Authorization": f"Bearer {sup_token}"}
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/admin/api/faq",
            headers={"Authorization": f"Bearer {sup_token}"},
            json={"question": "Q ?", "answer": "Rep", "language": "fr"},
        ).status_code
        == 403
    )


def test_admin_full_backoffice_workflow(client, make_user, tracked_sessions, tracked_faqs):
    admin, admin_token, _ = make_user("admin")
    target_user, _, _ = make_user("user")
    headers = {"Authorization": f"Bearer {admin_token}"}

    # Create a conversation + feedback.
    chat_resp = client.post("/chat", json={"message": "Bonjour", "language": "fr"})
    sid = chat_resp.json()["session_id"]
    tracked_sessions.append(sid)
    client.post("/feedback", json={"session_id": sid, "rating": 5, "comment": "Super"})

    stats = client.get("/admin/api/stats", headers=headers)
    assert stats.status_code == 200
    assert stats.json()["total_conversations"] >= 1

    users = client.get("/admin/api/users", headers=headers)
    assert users.status_code == 200
    assert any(u["id"] == target_user["id"] for u in users.json()["items"])

    # Admin cannot deactivate themselves.
    self_deact = client.patch(
        f"/admin/api/users/{admin['id']}", headers=headers, json={"is_active": False}
    )
    assert self_deact.status_code == 400

    # Deactivate target user.
    deact = client.patch(
        f"/admin/api/users/{target_user['id']}",
        headers=headers,
        json={"is_active": False},
    )
    assert deact.status_code == 200
    assert deact.json()["is_active"] is False

    # Conversations list & detail.
    convs = client.get("/admin/api/conversations", headers=headers)
    assert convs.status_code == 200
    assert any(c["session_id"] == sid for c in convs.json()["items"])

    detail = client.get(f"/admin/api/conversations/{sid}", headers=headers)
    assert detail.status_code == 200
    assert len(detail.json()["messages"]) == 2
    assert len(detail.json()["feedbacks"]) == 1

    # Export CSV.
    export = client.get("/admin/api/export/conversations", headers=headers)
    assert export.status_code == 200
    assert "text/csv" in export.headers["content-type"]
    assert sid in export.text

    # Feedbacks.
    fbs = client.get("/admin/api/feedbacks", headers=headers, params={"rating": 5})
    assert fbs.status_code == 200

    # FAQ CRUD.
    created_faq = client.post(
        "/admin/api/faq",
        headers=headers,
        json={
            "question": "Comment renouveler le permis ?",
            "answer": "Déposer le dossier en agence NARSA.",
            "language": "fr",
            "category": "permis",
            "validated": False,
        },
    )
    assert created_faq.status_code == 201
    faq_id = created_faq.json()["id"]
    tracked_faqs.append(faq_id)

    upd_faq = client.put(
        f"/admin/api/faq/{faq_id}", headers=headers, json={"validated": True}
    )
    assert upd_faq.status_code == 200
    assert upd_faq.json()["validated"] is True

    del_faq = client.delete(f"/admin/api/faq/{faq_id}", headers=headers)
    assert del_faq.status_code == 200
    tracked_faqs.remove(faq_id)

    # Delete conversation.
    del_conv = client.delete(f"/admin/api/conversations/{sid}", headers=headers)
    assert del_conv.status_code == 200

    # Audit logs must record actions.
    audit = client.get("/admin/api/audit-logs", headers=headers)
    assert audit.status_code == 200
    actions = {item["action"] for item in audit.json()["items"]}
    assert {"update_user", "create_faq", "delete_conversation", "export_conversations"} <= actions
