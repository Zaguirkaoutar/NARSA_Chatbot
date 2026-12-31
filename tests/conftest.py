"""Shared pytest configuration and fixtures with clean PostgreSQL teardown."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_PATH = PROJECT_ROOT / "src"
if str(SRC_PATH) not in sys.path:
    sys.path.insert(0, str(SRC_PATH))

# Ensure generous rate limit during functional test suite runs.
os.environ.setdefault("RATE_LIMIT_PER_MINUTE", "10000")

from narsa_chatbot.api.main import app
from narsa_chatbot.db.database import db_session, init_db
from narsa_chatbot.db.models import UserRecord
from narsa_chatbot.db.repository import create_user
from narsa_chatbot.security.auth import hash_password, issue_token_pair


@pytest.fixture(scope="session", autouse=True)
def _bootstrap_schema():
    """Initialize PostgreSQL schema once before running tests."""
    init_db()


@pytest.fixture()
def client():
    """FastAPI TestClient with fresh rate-limiter window per test."""
    app.state.rate_limiter.reset()
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def tracked_sessions():
    """Track session IDs created during a test and delete them afterwards."""
    session_ids: list[str] = []
    yield session_ids
    if session_ids:
        with db_session() as conn, conn.cursor() as cur:
            cur.execute(
                "DELETE FROM feedbacks WHERE conversation_id IN "
                "(SELECT id FROM conversations WHERE session_id = ANY(%s))",
                (session_ids,),
            )
            cur.execute(
                "DELETE FROM messages WHERE conversation_id IN "
                "(SELECT id FROM conversations WHERE session_id = ANY(%s))",
                (session_ids,),
            )
            cur.execute(
                "DELETE FROM conversations WHERE session_id = ANY(%s)",
                (session_ids,),
            )
            cur.execute(
                "DELETE FROM user_sessions WHERE session_id = ANY(%s)",
                (session_ids,),
            )


@pytest.fixture()
def make_user():
    """Create temporary users with guaranteed teardown."""
    created_ids: list[int] = []

    def _create(role: str = "user", password: str = "StrongPass!123"):
        suffix = uuid4().hex[:8]
        user = create_user(
            UserRecord(
                username=f"test_{role}_{suffix}",
                email=f"test_{role}_{suffix}@narsa.local",
                password_hash=hash_password(password),
                role=role,
                is_active=True,
                consent_given=True,
            )
        )
        created_ids.append(user["id"])
        token = issue_token_pair(user)["access_token"]
        return user, token, password

    yield _create

    if created_ids:
        with db_session() as conn, conn.cursor() as cur:
            cur.execute(
                "DELETE FROM audit_logs WHERE actor_user_id = ANY(%s)",
                (created_ids,),
            )
            cur.execute("DELETE FROM users WHERE id = ANY(%s)", (created_ids,))


@pytest.fixture()
def tracked_faqs():
    """Track FAQ entry IDs created during a test and delete them afterwards."""
    faq_ids: list[int] = []
    yield faq_ids
    if faq_ids:
        with db_session() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM faq_entries WHERE id = ANY(%s)", (faq_ids,))
