"""Parameterized PostgreSQL repository for all NARSA Chatbot entities."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any, Literal
from uuid import UUID

from psycopg.types.json import Jsonb

from narsa_chatbot.db.database import db_session
from narsa_chatbot.db.models import (
    AuditLogRecord,
    AuthTokenRecord,
    ConversationRecord,
    FaqRecord,
    FeedbackRecord,
    MessageRecord,
    SessionRecord,
    UserRecord,
)

VALID_ROLES = frozenset({"user", "supervisor", "admin"})
VALID_SENDERS = frozenset({"user", "assistant"})
VALID_SESSION_STATUSES = frozenset({"active", "expired", "closed"})


def _utcnow_naive() -> datetime:
    """Return current UTC timestamp (naive, matching existing PostgreSQL columns)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------


def create_user(record: UserRecord, *, database_url: str | None = None) -> dict[str, Any]:
    """Create a user account. Raises ValueError on duplicate username/email or bad role."""
    if record.role not in VALID_ROLES:
        raise ValueError(f"Rôle invalide : {record.role}")
    username = record.username.strip()
    email = record.email.strip().lower()
    if not username or not email:
        raise ValueError("username et email sont obligatoires.")

    with db_session(database_url) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT 1 FROM users WHERE username = %s OR email = %s",
            (username, email),
        )
        if cur.fetchone() is not None:
            raise ValueError("Un utilisateur avec ce nom ou email existe déjà.")
        cur.execute(
            """
                INSERT INTO users
                    (username, email, password_hash, role, is_active, consent_given)
                VALUES (%s, %s, %s, %s, %s, %s)
                RETURNING id, username, email, role, is_active, consent_given,
                          created_at, updated_at, last_login_at
                """,
            (
                username,
                email,
                record.password_hash,
                record.role,
                record.is_active,
                record.consent_given,
            ),
        )
        row = cur.fetchone()
    return _row_to_user(row)


def get_user_by_username_or_email(
    identifier: str, *, include_password: bool = False, database_url: str | None = None
) -> dict[str, Any] | None:
    """Look up a user by username or email (case-insensitive for email)."""
    value = identifier.strip()
    if not value:
        return None
    with db_session(database_url) as conn, conn.cursor() as cur:
        cur.execute(
            """
                SELECT id, username, email, password_hash, role, is_active,
                       consent_given, created_at, updated_at, last_login_at
                FROM users
                WHERE username = %s OR LOWER(email) = LOWER(%s)
                LIMIT 1
                """,
            (value, value),
        )
        row = cur.fetchone()
    if row is None:
        return None
    user = {
        "id": row[0],
        "username": row[1],
        "email": row[2],
        "role": row[4],
        "is_active": row[5],
        "consent_given": row[6],
        "created_at": row[7],
        "updated_at": row[8],
        "last_login_at": row[9],
    }
    if include_password:
        user["password_hash"] = row[3]
    return user


def get_user_by_id(user_id: int, *, database_url: str | None = None) -> dict[str, Any] | None:
    with db_session(database_url) as conn, conn.cursor() as cur:
        cur.execute(
            """
                SELECT id, username, email, role, is_active, consent_given,
                       created_at, updated_at, last_login_at
                FROM users WHERE id = %s
                """,
            (user_id,),
        )
        row = cur.fetchone()
    return None if row is None else _row_to_user(row)


def touch_user_last_login(user_id: int, *, database_url: str | None = None) -> None:
    with db_session(database_url) as conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE users SET last_login_at = %s, updated_at = %s WHERE id = %s",
            (_utcnow_naive(), _utcnow_naive(), user_id),
        )


def _insert_auth_token(cur: Any, token: AuthTokenRecord) -> None:
    cur.execute(
        """
        INSERT INTO auth_tokens
            (jti, family_id, user_id, token_type, issued_at, expires_at)
        VALUES (%s, %s, %s, %s, %s, %s)
        """,
        (
            token.jti,
            token.family_id,
            token.user_id,
            token.token_type,
            token.issued_at,
            token.expires_at,
        ),
    )


def _validate_auth_token_pair(tokens: tuple[AuthTokenRecord, AuthTokenRecord]) -> None:
    access_token, refresh_token = tokens
    if (
        access_token.token_type != "access"
        or refresh_token.token_type != "refresh"
        or access_token.user_id != refresh_token.user_id
        or access_token.family_id != refresh_token.family_id
    ):
        raise ValueError("La paire de jetons d'authentification est invalide.")


def create_auth_token_pair(
    tokens: tuple[AuthTokenRecord, AuthTokenRecord],
    *,
    database_url: str | None = None,
) -> None:
    """Persist a newly issued access/refresh pair for an active user."""
    _validate_auth_token_pair(tokens)
    with db_session(database_url) as conn, conn.cursor() as cur:
        cur.execute("SELECT is_active FROM users WHERE id = %s FOR SHARE", (tokens[0].user_id,))
        user = cur.fetchone()
        if user is None or not user[0]:
            raise ValueError("Compte introuvable ou désactivé.")
        for token in tokens:
            _insert_auth_token(cur, token)


def get_active_auth_token(
    jti: UUID, *, database_url: str | None = None
) -> dict[str, Any] | None:
    """Return unrevoked, unexpired token metadata for access-token validation."""
    with db_session(database_url) as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT user_id, family_id, token_type
            FROM auth_tokens
            WHERE jti = %s
              AND revoked_at IS NULL
              AND expires_at > CURRENT_TIMESTAMP
            """,
            (jti,),
        )
        row = cur.fetchone()
    if row is None:
        return None
    return {"user_id": row[0], "family_id": row[1], "token_type": row[2]}


def revoke_auth_token_family(
    family_id: UUID,
    user_id: int,
    *,
    database_url: str | None = None,
) -> int:
    """Revoke all active access and refresh tokens in one authenticated session."""
    with db_session(database_url) as conn, conn.cursor() as cur:
        cur.execute(
            """
            UPDATE auth_tokens
            SET revoked_at = CURRENT_TIMESTAMP
            WHERE family_id = %s AND user_id = %s AND revoked_at IS NULL
            """,
            (family_id, user_id),
        )
        return cur.rowcount


def rotate_refresh_token_pair(
    old_jti: UUID,
    user_id: int,
    family_id: UUID,
    tokens: tuple[AuthTokenRecord, AuthTokenRecord],
    *,
    database_url: str | None = None,
) -> Literal["rotated", "invalid", "replayed", "inactive"]:
    """Atomically rotate a refresh token; replay revokes its complete token family."""
    _validate_auth_token_pair(tokens)
    if any(
        token.user_id != user_id or token.family_id != family_id for token in tokens
    ):
        raise ValueError("La paire de jetons ne correspond pas à la famille.")

    with db_session(database_url) as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT user_id, family_id, token_type, revoked_at,
                   expires_at <= CURRENT_TIMESTAMP
            FROM auth_tokens
            WHERE jti = %s
            FOR UPDATE
            """,
            (old_jti,),
        )
        old_token = cur.fetchone()
        if (
            old_token is None
            or old_token[0] != user_id
            or old_token[1] != family_id
            or old_token[2] != "refresh"
        ):
            return "invalid"

        if old_token[3] is not None:
            cur.execute(
                """
                UPDATE auth_tokens
                SET revoked_at = CURRENT_TIMESTAMP
                WHERE family_id = %s AND user_id = %s AND revoked_at IS NULL
                """,
                (family_id, user_id),
            )
            return "replayed"
        if old_token[4]:
            return "invalid"

        cur.execute("SELECT is_active FROM users WHERE id = %s FOR SHARE", (user_id,))
        user = cur.fetchone()
        if user is None or not user[0]:
            cur.execute(
                """
                UPDATE auth_tokens
                SET revoked_at = CURRENT_TIMESTAMP
                WHERE family_id = %s AND user_id = %s AND revoked_at IS NULL
                """,
                (family_id, user_id),
            )
            return "inactive"

        cur.execute(
            """
            UPDATE auth_tokens
            SET revoked_at = CURRENT_TIMESTAMP
            WHERE family_id = %s AND user_id = %s AND revoked_at IS NULL
            """,
            (family_id, user_id),
        )
        for token in tokens:
            _insert_auth_token(cur, token)
        cur.execute(
            "UPDATE auth_tokens SET replaced_by_jti = %s WHERE jti = %s",
            (tokens[1].jti, old_jti),
        )
        return "rotated"


def list_users(
    *,
    search: str | None = None,
    role: str | None = None,
    limit: int = 50,
    offset: int = 0,
    database_url: str | None = None,
) -> tuple[list[dict[str, Any]], int]:
    clauses: list[str] = []
    params: list[Any] = []
    if search and search.strip():
        like = f"%{search.strip()}%"
        clauses.append("(u.username ILIKE %s OR u.email ILIKE %s)")
        params.extend([like, like])
    if role and role in VALID_ROLES:
        clauses.append("u.role = %s")
        params.append(role)
    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""

    with db_session(database_url) as conn, conn.cursor() as cur:
        cur.execute(f"SELECT COUNT(*) FROM users u {where}", params)
        total = cur.fetchone()[0]
        cur.execute(
            f"""
                SELECT u.id, u.username, u.email, u.role, u.is_active,
                       u.consent_given, u.created_at, u.updated_at, u.last_login_at,
                       COUNT(DISTINCT c.id) AS conversation_count
                FROM users u
                LEFT JOIN conversations c ON c.user_id = u.id
                {where}
                GROUP BY u.id
                ORDER BY u.created_at DESC, u.id DESC
                LIMIT %s OFFSET %s
                """,
            [*params, limit, offset],
        )
        rows = cur.fetchall()
    items = [
        {**_row_to_user(row[:9]), "conversation_count": int(row[9])}
        for row in rows
    ]
    return items, int(total)


def update_user_admin(
    user_id: int,
    *,
    is_active: bool | None = None,
    role: str | None = None,
    database_url: str | None = None,
) -> dict[str, Any] | None:
    updates: list[str] = []
    params: list[Any] = []
    if is_active is not None:
        updates.append("is_active = %s")
        params.append(is_active)
    if role is not None:
        if role not in VALID_ROLES:
            raise ValueError(f"Rôle invalide : {role}")
        updates.append("role = %s")
        params.append(role)
    if not updates:
        return get_user_by_id(user_id, database_url=database_url)
    updates.append("updated_at = %s")
    params.append(_utcnow_naive())
    params.append(user_id)

    with db_session(database_url) as conn, conn.cursor() as cur:
        cur.execute(
            f"""
                UPDATE users SET {', '.join(updates)}
                WHERE id = %s
                RETURNING id, username, email, role, is_active, consent_given,
                          created_at, updated_at, last_login_at
                """,
            params,
        )
        row = cur.fetchone()
    return None if row is None else _row_to_user(row)


def _row_to_user(row: tuple[Any, ...]) -> dict[str, Any]:
    return {
        "id": row[0],
        "username": row[1],
        "email": row[2],
        "role": row[3],
        "is_active": row[4],
        "consent_given": row[5],
        "created_at": row[6],
        "updated_at": row[7],
        "last_login_at": row[8],
    }


# ---------------------------------------------------------------------------
# User Sessions
# ---------------------------------------------------------------------------


def create_session(
    record: SessionRecord, *, ttl_minutes: int = 60, database_url: str | None = None
) -> dict[str, Any]:
    now = _utcnow_naive()
    expires_at = record.expires_at or (now + timedelta(minutes=ttl_minutes))
    with db_session(database_url) as conn, conn.cursor() as cur:
        cur.execute(
            """
                INSERT INTO user_sessions
                    (session_id, user_id, language, status, consent_given,
                     created_at, last_activity_at, expires_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (session_id) DO UPDATE SET
                    language = EXCLUDED.language,
                    last_activity_at = EXCLUDED.last_activity_at
                RETURNING id, session_id, user_id, language, status, consent_given,
                          created_at, last_activity_at, expires_at
                """,
            (
                record.session_id,
                record.user_id,
                record.language,
                record.status,
                record.consent_given,
                now,
                now,
                expires_at,
            ),
        )
        row = cur.fetchone()
    return _row_to_session(row)


def get_session(session_id: str, *, database_url: str | None = None) -> dict[str, Any] | None:
    with db_session(database_url) as conn, conn.cursor() as cur:
        cur.execute(
            """
                SELECT id, session_id, user_id, language, status, consent_given,
                       created_at, last_activity_at, expires_at
                FROM user_sessions WHERE session_id = %s
                """,
            (session_id,),
        )
        row = cur.fetchone()
    if row is None:
        return None
    sess = _row_to_session(row)
    if sess["status"] == "active" and sess["expires_at"] and sess["expires_at"] <= _utcnow_naive():
        mark_session_status(session_id, "expired", database_url=database_url)
        sess["status"] = "expired"
    return sess


def touch_session(
    session_id: str, *, ttl_minutes: int = 60, database_url: str | None = None
) -> None:
    now = _utcnow_naive()
    expires_at = now + timedelta(minutes=ttl_minutes)
    with db_session(database_url) as conn, conn.cursor() as cur:
        cur.execute(
            """
                UPDATE user_sessions
                SET last_activity_at = %s, expires_at = %s
                WHERE session_id = %s AND status = 'active'
                """,
            (now, expires_at, session_id),
        )
        cur.execute(
            """
                UPDATE conversations
                SET updated_at = %s, expires_at = %s
                WHERE session_id = %s AND status = 'active'
                """,
            (now, expires_at, session_id),
        )


def mark_session_status(
    session_id: str, status: str, *, database_url: str | None = None
) -> bool:
    if status not in VALID_SESSION_STATUSES:
        raise ValueError(f"Statut de session invalide : {status}")
    with db_session(database_url) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE user_sessions SET status = %s, last_activity_at = %s
                WHERE session_id = %s
                """,
                (status, _utcnow_naive(), session_id),
            )
            updated = cur.rowcount > 0
            cur.execute(
                "UPDATE conversations SET status = %s, updated_at = %s WHERE session_id = %s",
                (status, _utcnow_naive(), session_id),
            )
    return updated


def expire_stale_sessions(*, database_url: str | None = None) -> int:
    now = _utcnow_naive()
    with db_session(database_url) as conn, conn.cursor() as cur:
        cur.execute(
            """
                UPDATE user_sessions SET status = 'expired'
                WHERE status = 'active' AND expires_at <= %s
                """,
            (now,),
        )
        count = cur.rowcount
        cur.execute(
            """
                UPDATE conversations SET status = 'expired'
                WHERE status = 'active' AND expires_at IS NOT NULL AND expires_at <= %s
                """,
            (now,),
        )
    return int(count)


def _row_to_session(row: tuple[Any, ...]) -> dict[str, Any]:
    return {
        "id": row[0],
        "session_id": row[1],
        "user_id": row[2],
        "language": row[3],
        "status": row[4],
        "consent_given": row[5],
        "created_at": row[6],
        "last_activity_at": row[7],
        "expires_at": row[8],
    }


# ---------------------------------------------------------------------------
# Conversations & Clarification State
# ---------------------------------------------------------------------------


def create_conversation(
    record: ConversationRecord, *, database_url: str | None = None
) -> dict[str, Any]:
    """Créer une conversation ou récupérer une session existante."""
    now = _utcnow_naive()
    with db_session(database_url) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO conversations
                    (session_id, language, user_id, title, status, updated_at, expires_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (session_id) DO UPDATE SET
                    language = EXCLUDED.language,
                    user_id = COALESCE(conversations.user_id, EXCLUDED.user_id),
                    title = COALESCE(conversations.title, EXCLUDED.title),
                    updated_at = EXCLUDED.updated_at,
                    expires_at = COALESCE(EXCLUDED.expires_at, conversations.expires_at)
                RETURNING id, session_id, language, user_id, title, status,
                          created_at, updated_at, expires_at
                """,
                (
                    record.session_id,
                    record.language,
                    record.user_id,
                    record.title,
                    record.status,
                    now,
                    record.expires_at,
                ),
            )
            row = cur.fetchone()
    return _row_to_conversation(row)


def get_conversation(
    session_id: str, *, database_url: str | None = None
) -> dict[str, Any] | None:
    with db_session(database_url) as conn, conn.cursor() as cur:
        cur.execute(
            """
                SELECT id, session_id, language, user_id, title, status,
                       created_at, updated_at, expires_at, clarification_state_json
                FROM conversations WHERE session_id = %s
                """,
            (session_id,),
        )
        row = cur.fetchone()
    if row is None:
        return None
    conv = _row_to_conversation(row[:9])
    conv["clarification_state"] = row[9]
    return conv


def save_clarification_state(
    session_id: str,
    state: dict[str, Any] | None,
    *,
    database_url: str | None = None,
) -> None:
    payload = Jsonb(state) if state is not None else None
    with db_session(database_url) as conn, conn.cursor() as cur:
        cur.execute(
            """
                UPDATE conversations
                SET clarification_state_json = %s, updated_at = %s
                WHERE session_id = %s
                """,
            (payload, _utcnow_naive(), session_id),
        )


def delete_conversation(session_id: str, *, database_url: str | None = None) -> bool:
    """Delete a conversation together with its messages, feedbacks, and session."""
    with db_session(database_url) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT id FROM conversations WHERE session_id = %s",
            (session_id,),
        )
        row = cur.fetchone()
        if row is None:
            return False
        conv_id = row[0]
        cur.execute("DELETE FROM feedbacks WHERE conversation_id = %s", (conv_id,))
        cur.execute("DELETE FROM messages WHERE conversation_id = %s", (conv_id,))
        cur.execute("DELETE FROM conversations WHERE id = %s", (conv_id,))
        cur.execute("DELETE FROM user_sessions WHERE session_id = %s", (session_id,))
    return True


def list_conversations(
    *,
    search: str | None = None,
    language: str | None = None,
    status: str | None = None,
    user_id: int | None = None,
    has_feedback: bool | None = None,
    limit: int = 50,
    offset: int = 0,
    database_url: str | None = None,
) -> tuple[list[dict[str, Any]], int]:
    clauses: list[str] = []
    params: list[Any] = []
    if search and search.strip():
        like = f"%{search.strip()}%"
        clauses.append(
            "(c.session_id ILIKE %s OR COALESCE(c.title, '') ILIKE %s "
            "OR EXISTS (SELECT 1 FROM messages ms WHERE ms.conversation_id = c.id "
            "AND ms.content ILIKE %s))"
        )
        params.extend([like, like, like])
    if language and language.strip():
        clauses.append("c.language = %s")
        params.append(language.strip())
    if status and status.strip():
        clauses.append("c.status = %s")
        params.append(status.strip())
    if user_id is not None:
        clauses.append("c.user_id = %s")
        params.append(user_id)
    if has_feedback is True:
        clauses.append(
            "EXISTS (SELECT 1 FROM feedbacks f2 WHERE f2.conversation_id = c.id)"
        )
    elif has_feedback is False:
        clauses.append(
            "NOT EXISTS (SELECT 1 FROM feedbacks f2 WHERE f2.conversation_id = c.id)"
        )
    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""

    with db_session(database_url) as conn, conn.cursor() as cur:
        cur.execute(f"SELECT COUNT(*) FROM conversations c {where}", params)
        total = cur.fetchone()[0]
        cur.execute(
            f"""
                SELECT c.id, c.session_id, c.language, c.user_id, c.title, c.status,
                       c.created_at, c.updated_at, c.expires_at,
                       u.username,
                       COUNT(DISTINCT m.id) AS message_count,
                       ROUND(AVG(f.rating)::numeric, 2) AS avg_rating,
                       COUNT(DISTINCT f.id) AS feedback_count
                FROM conversations c
                LEFT JOIN users u ON u.id = c.user_id
                LEFT JOIN messages m ON m.conversation_id = c.id
                LEFT JOIN feedbacks f ON f.conversation_id = c.id
                {where}
                GROUP BY c.id, u.username
                ORDER BY COALESCE(c.updated_at, c.created_at) DESC, c.id DESC
                LIMIT %s OFFSET %s
                """,
            [*params, limit, offset],
        )
        rows = cur.fetchall()
    items = [
        {
            **_row_to_conversation(row[:9]),
            "username": row[9],
            "message_count": int(row[10]),
            "avg_rating": float(row[11]) if row[11] is not None else None,
            "feedback_count": int(row[12]),
        }
        for row in rows
    ]
    return items, int(total)


def _row_to_conversation(row: tuple[Any, ...]) -> dict[str, Any]:
    return {
        "id": row[0],
        "session_id": row[1],
        "language": row[2] or "fr",
        "user_id": row[3],
        "title": row[4],
        "status": row[5] or "active",
        "created_at": row[6],
        "updated_at": row[7] or row[6],
        "expires_at": row[8],
    }


# ---------------------------------------------------------------------------
# Messages
# ---------------------------------------------------------------------------


def add_message(record: MessageRecord, *, database_url: str | None = None) -> dict[str, Any]:
    """Enregistrer un message dans une conversation existante."""
    if record.sender not in VALID_SENDERS:
        raise ValueError("sender doit être user ou assistant")
    sources_payload = Jsonb(record.sources) if record.sources else None

    with db_session(database_url) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT id FROM conversations WHERE session_id = %s",
            (record.session_id,),
        )
        conversation = cur.fetchone()
        if conversation is None:
            raise ValueError("Conversation introuvable")
        cur.execute(
            """
                INSERT INTO messages
                    (conversation_id, sender, content, language, intent, confidence,
                     sources_json, response_time_ms, engine_mode, status)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id, conversation_id, sender, content, language, intent,
                          confidence, sources_json, response_time_ms, engine_mode,
                          status, created_at
                """,
            (
                conversation[0],
                record.sender,
                record.content,
                record.language,
                record.intent,
                record.confidence,
                sources_payload,
                record.response_time_ms,
                record.engine_mode,
                record.status,
            ),
        )
        row = cur.fetchone()
        cur.execute(
            "UPDATE conversations SET updated_at = %s WHERE id = %s",
            (_utcnow_naive(), conversation[0]),
        )
    return _row_to_message(row)


def get_conversation_history(
    session_id: str,
    *,
    limit: int = 200,
    offset: int = 0,
    database_url: str | None = None,
) -> list[dict[str, Any]]:
    """Récupérer l'historique ordonné d'une conversation."""
    with db_session(database_url) as conn, conn.cursor() as cur:
        cur.execute(
            """
                SELECT m.id, m.conversation_id, m.sender, m.content, m.language,
                       m.intent, m.confidence, m.sources_json, m.response_time_ms,
                       m.engine_mode, m.status, m.created_at
                FROM messages m
                JOIN conversations c ON m.conversation_id = c.id
                WHERE c.session_id = %s
                ORDER BY m.created_at ASC, m.id ASC
                LIMIT %s OFFSET %s
                """,
            (session_id, limit, offset),
        )
        rows = cur.fetchall()
    return [_row_to_message(row) for row in rows]


def _row_to_message(row: tuple[Any, ...]) -> dict[str, Any]:
    sources = row[7]
    if isinstance(sources, str):
        try:
            sources = json.loads(sources)
        except json.JSONDecodeError:
            sources = []
    return {
        "id": row[0],
        "conversation_id": row[1],
        "sender": row[2],
        "content": row[3],
        "language": row[4] or "fr",
        "intent": row[5],
        "confidence": float(row[6]) if row[6] is not None else None,
        "sources": sources if isinstance(sources, list) else [],
        "response_time_ms": float(row[8]) if row[8] is not None else None,
        "engine_mode": row[9],
        "status": row[10] or "success",
        "created_at": row[11],
    }


# ---------------------------------------------------------------------------
# Feedbacks
# ---------------------------------------------------------------------------


def create_feedback(
    record: FeedbackRecord, *, database_url: str | None = None
) -> dict[str, Any]:
    """Enregistrer un feedback utilisateur lié à une conversation."""
    if not 1 <= record.rating <= 5:
        raise ValueError("La note doit être comprise entre 1 et 5")
    sentiment = record.sentiment
    if sentiment is None:
        sentiment = (
            "positive" if record.rating >= 4 else ("neutral" if record.rating == 3 else "negative")
        )

    with db_session(database_url) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT id FROM conversations WHERE session_id = %s",
            (record.session_id,),
        )
        conversation = cur.fetchone()
        if conversation is None:
            raise ValueError("Conversation introuvable")
        if record.message_id is not None:
            cur.execute(
                "SELECT 1 FROM messages WHERE id = %s AND conversation_id = %s",
                (record.message_id, conversation[0]),
            )
            if cur.fetchone() is None:
                raise ValueError("Message introuvable dans cette conversation")
        cur.execute(
            """
                INSERT INTO feedbacks
                    (conversation_id, message_id, user_id, rating, comment, sentiment)
                VALUES (%s, %s, %s, %s, %s, %s)
                RETURNING id, conversation_id, message_id, user_id, rating,
                          comment, sentiment, created_at
                """,
            (
                conversation[0],
                record.message_id,
                record.user_id,
                record.rating,
                record.comment,
                sentiment,
            ),
        )
        row = cur.fetchone()
    return _row_to_feedback(row)


def list_feedbacks_for_conversation(
    session_id: str, *, database_url: str | None = None
) -> list[dict[str, Any]]:
    with db_session(database_url) as conn, conn.cursor() as cur:
        cur.execute(
            """
                SELECT f.id, f.conversation_id, f.message_id, f.user_id, f.rating,
                       f.comment, f.sentiment, f.created_at, c.session_id
                FROM feedbacks f
                JOIN conversations c ON f.conversation_id = c.id
                WHERE c.session_id = %s
                ORDER BY f.created_at DESC, f.id DESC
                """,
            (session_id,),
        )
        rows = cur.fetchall()
    return [{**_row_to_feedback(row[:8]), "session_id": row[8]} for row in rows]


def list_feedbacks(
    *,
    rating: int | None = None,
    limit: int = 50,
    offset: int = 0,
    database_url: str | None = None,
) -> tuple[list[dict[str, Any]], int]:
    clauses: list[str] = []
    params: list[Any] = []
    if rating is not None:
        clauses.append("f.rating = %s")
        params.append(rating)
    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    with db_session(database_url) as conn, conn.cursor() as cur:
        cur.execute(f"SELECT COUNT(*) FROM feedbacks f {where}", params)
        total = cur.fetchone()[0]
        cur.execute(
            f"""
                SELECT f.id, f.conversation_id, f.message_id, f.user_id, f.rating,
                       f.comment, f.sentiment, f.created_at, c.session_id
                FROM feedbacks f
                JOIN conversations c ON f.conversation_id = c.id
                {where}
                ORDER BY f.created_at DESC, f.id DESC
                LIMIT %s OFFSET %s
                """,
            [*params, limit, offset],
        )
        rows = cur.fetchall()
    return [{**_row_to_feedback(row[:8]), "session_id": row[8]} for row in rows], int(total)


def _row_to_feedback(row: tuple[Any, ...]) -> dict[str, Any]:
    return {
        "id": row[0],
        "conversation_id": row[1],
        "message_id": row[2],
        "user_id": row[3],
        "rating": row[4],
        "comment": row[5] or "",
        "sentiment": row[6],
        "created_at": row[7],
    }


# ---------------------------------------------------------------------------
# FAQ Entries
# ---------------------------------------------------------------------------


def create_faq_entry(record: FaqRecord, *, database_url: str | None = None) -> dict[str, Any]:
    with db_session(database_url) as conn, conn.cursor() as cur:
        cur.execute(
            """
                INSERT INTO faq_entries
                    (question, answer, language, category, source, validated, is_active)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                RETURNING id, question, answer, language, category, source,
                          validated, is_active, created_at, updated_at
                """,
            (
                record.question.strip(),
                record.answer.strip(),
                record.language.strip(),
                record.category.strip(),
                record.source.strip(),
                record.validated,
                record.is_active,
            ),
        )
        row = cur.fetchone()
    return _row_to_faq(row)


def list_faq_entries(
    *,
    language: str | None = None,
    category: str | None = None,
    search: str | None = None,
    validated_only: bool = False,
    active_only: bool = False,
    limit: int = 100,
    offset: int = 0,
    database_url: str | None = None,
) -> tuple[list[dict[str, Any]], int]:
    clauses: list[str] = []
    params: list[Any] = []
    if language and language.strip():
        clauses.append("language = %s")
        params.append(language.strip())
    if category and category.strip():
        clauses.append("category = %s")
        params.append(category.strip())
    if search and search.strip():
        like = f"%{search.strip()}%"
        clauses.append("(question ILIKE %s OR answer ILIKE %s)")
        params.extend([like, like])
    if validated_only:
        clauses.append("validated = TRUE")
    if active_only:
        clauses.append("is_active = TRUE")
    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""

    with db_session(database_url) as conn, conn.cursor() as cur:
        cur.execute(f"SELECT COUNT(*) FROM faq_entries {where}", params)
        total = cur.fetchone()[0]
        cur.execute(
            f"""
                SELECT id, question, answer, language, category, source,
                       validated, is_active, created_at, updated_at
                FROM faq_entries
                {where}
                ORDER BY category ASC, id ASC
                LIMIT %s OFFSET %s
                """,
            [*params, limit, offset],
        )
        rows = cur.fetchall()
    return [_row_to_faq(row) for row in rows], int(total)


def update_faq_entry(
    faq_id: int,
    fields: dict[str, Any],
    *,
    database_url: str | None = None,
) -> dict[str, Any] | None:
    allowed = {"question", "answer", "language", "category", "source", "validated", "is_active"}
    updates: list[str] = []
    params: list[Any] = []
    for key, value in fields.items():
        if key in allowed and value is not None:
            updates.append(f"{key} = %s")
            params.append(value.strip() if isinstance(value, str) else value)
    if not updates:
        return get_faq_entry(faq_id, database_url=database_url)
    updates.append("updated_at = %s")
    params.append(_utcnow_naive())
    params.append(faq_id)

    with db_session(database_url) as conn, conn.cursor() as cur:
        cur.execute(
            f"""
                UPDATE faq_entries SET {', '.join(updates)}
                WHERE id = %s
                RETURNING id, question, answer, language, category, source,
                          validated, is_active, created_at, updated_at
                """,
            params,
        )
        row = cur.fetchone()
    return None if row is None else _row_to_faq(row)


def get_faq_entry(faq_id: int, *, database_url: str | None = None) -> dict[str, Any] | None:
    with db_session(database_url) as conn, conn.cursor() as cur:
        cur.execute(
            """
                SELECT id, question, answer, language, category, source,
                       validated, is_active, created_at, updated_at
                FROM faq_entries WHERE id = %s
                """,
            (faq_id,),
        )
        row = cur.fetchone()
    return None if row is None else _row_to_faq(row)


def delete_faq_entry(faq_id: int, *, database_url: str | None = None) -> bool:
    with db_session(database_url) as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM faq_entries WHERE id = %s", (faq_id,))
        return cur.rowcount > 0


def _row_to_faq(row: tuple[Any, ...]) -> dict[str, Any]:
    return {
        "id": row[0],
        "question": row[1],
        "answer": row[2],
        "language": row[3],
        "category": row[4],
        "source": row[5] or "",
        "validated": bool(row[6]),
        "is_active": bool(row[7]),
        "created_at": row[8],
        "updated_at": row[9],
    }


# ---------------------------------------------------------------------------
# Audit Logs
# ---------------------------------------------------------------------------


def create_audit_log(
    record: AuditLogRecord, *, database_url: str | None = None
) -> dict[str, Any]:
    with db_session(database_url) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO audit_logs
                    (actor_user_id, action, resource_type, resource_id, details_json, ip_address)
                VALUES (%s, %s, %s, %s, %s, %s)
                RETURNING id, actor_user_id, action, resource_type, resource_id,
                          details_json, ip_address, created_at
                """,
                (
                    record.actor_user_id,
                    record.action,
                    record.resource_type,
                    record.resource_id,
                    Jsonb(record.details) if record.details else None,
                    record.ip_address,
                ),
            )
            row = cur.fetchone()
    return _row_to_audit(row)


def list_audit_logs(
    *, limit: int = 50, offset: int = 0, database_url: str | None = None
) -> tuple[list[dict[str, Any]], int]:
    with db_session(database_url) as conn, conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM audit_logs")
        total = cur.fetchone()[0]
        cur.execute(
            """
                SELECT a.id, a.actor_user_id, a.action, a.resource_type, a.resource_id,
                       a.details_json, a.ip_address, a.created_at, u.username
                FROM audit_logs a
                LEFT JOIN users u ON u.id = a.actor_user_id
                ORDER BY a.created_at DESC, a.id DESC
                LIMIT %s OFFSET %s
                """,
            (limit, offset),
        )
        rows = cur.fetchall()
    return [{**_row_to_audit(row[:8]), "actor_username": row[8]} for row in rows], int(total)


def _row_to_audit(row: tuple[Any, ...]) -> dict[str, Any]:
    return {
        "id": row[0],
        "actor_user_id": row[1],
        "action": row[2],
        "resource_type": row[3],
        "resource_id": row[4],
        "details": row[5] or {},
        "ip_address": row[6],
        "created_at": row[7],
    }


# ---------------------------------------------------------------------------
# Analytics / Back-office Statistics
# ---------------------------------------------------------------------------


def get_admin_stats(*, database_url: str | None = None) -> dict[str, Any]:
    """Compute real-time statistics from PostgreSQL for the admin back-office."""
    with db_session(database_url) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*), COUNT(*) FILTER (WHERE is_active) FROM users")
            total_users, active_users = cur.fetchone()

            cur.execute(
                """
                SELECT COUNT(*),
                       COUNT(*) FILTER (WHERE status = 'active'),
                       COUNT(*) FILTER (WHERE status = 'expired'),
                       COUNT(*) FILTER (WHERE status = 'closed')
                FROM conversations
                """
            )
            total_conv, active_conv, expired_conv, closed_conv = cur.fetchone()

            cur.execute(
                """
                SELECT COUNT(*),
                       COUNT(*) FILTER (WHERE sender = 'user'),
                       COUNT(*) FILTER (WHERE sender = 'assistant'),
                       ROUND(AVG(response_time_ms) FILTER (WHERE sender = 'assistant')::numeric, 2),
                       COUNT(*) FILTER (WHERE sender = 'assistant' AND status = 'fallback'),
                       COUNT(*) FILTER (WHERE sender = 'assistant' AND status = 'error'),
                       COUNT(*) FILTER (WHERE sender = 'assistant' AND status = 'clarification')
                FROM messages
                """
            )
            (
                total_msgs,
                user_msgs,
                assistant_msgs,
                avg_latency,
                fallback_msgs,
                error_msgs,
                clarification_msgs,
            ) = cur.fetchone()

            cur.execute(
                """
                SELECT COUNT(*), ROUND(AVG(rating)::numeric, 2)
                FROM feedbacks
                """
            )
            total_feedbacks, avg_rating = cur.fetchone()

            cur.execute(
                """
                SELECT rating, COUNT(*) FROM feedbacks
                GROUP BY rating ORDER BY rating ASC
                """
            )
            rating_distribution = {str(r[0]): int(r[1]) for r in cur.fetchall()}

            cur.execute(
                """
                SELECT COALESCE(language, 'fr'), COUNT(*)
                FROM conversations
                GROUP BY COALESCE(language, 'fr')
                ORDER BY COUNT(*) DESC
                """
            )
            language_distribution = {str(r[0]): int(r[1]) for r in cur.fetchall()}

            cur.execute(
                """
                SELECT DATE(created_at)::text AS day, COUNT(*)
                FROM messages
                WHERE created_at >= CURRENT_DATE - INTERVAL '13 days'
                GROUP BY DATE(created_at)
                ORDER BY day ASC
                """
            )
            daily_messages = [
                {"date": r[0], "count": int(r[1])} for r in cur.fetchall()
            ]

            cur.execute(
                """
                SELECT COUNT(*), COUNT(*) FILTER (WHERE validated AND is_active)
                FROM faq_entries
                """
            )
            total_faq, validated_faq = cur.fetchone()

            cur.execute(
                """
                SELECT COUNT(*),
                       COUNT(*) FILTER (WHERE status = 'active' AND expires_at > %s),
                       COUNT(*) FILTER (WHERE status = 'expired' OR expires_at <= %s)
                FROM user_sessions
                """,
                (_utcnow_naive(), _utcnow_naive()),
            )
            total_sessions, active_sessions, expired_sessions = cur.fetchone()

    fallback_rate = (
        round((int(fallback_msgs) / int(assistant_msgs)) * 100, 2)
        if assistant_msgs
        else 0.0
    )
    return {
        "total_users": int(total_users),
        "active_users": int(active_users),
        "total_conversations": int(total_conv),
        "active_conversations": int(active_conv),
        "expired_conversations": int(expired_conv),
        "closed_conversations": int(closed_conv),
        "total_sessions": int(total_sessions),
        "active_sessions": int(active_sessions),
        "expired_sessions": int(expired_sessions),
        "total_messages": int(total_msgs),
        "user_messages": int(user_msgs),
        "assistant_messages": int(assistant_msgs),
        "avg_response_time_ms": float(avg_latency) if avg_latency is not None else 0.0,
        "fallback_count": int(fallback_msgs),
        "error_count": int(error_msgs),
        "clarification_count": int(clarification_msgs),
        "fallback_rate_pct": fallback_rate,
        "total_feedbacks": int(total_feedbacks),
        "avg_rating": float(avg_rating) if avg_rating is not None else 0.0,
        "rating_distribution": rating_distribution,
        "language_distribution": language_distribution,
        "daily_messages": daily_messages,
        "total_faq": int(total_faq),
        "validated_faq": int(validated_faq),
    }
