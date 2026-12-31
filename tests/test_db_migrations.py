"""Tests for PostgreSQL schema migration history."""

from narsa_chatbot.db.database import db_session, init_db
from narsa_chatbot.db.migrations import _migration_checksum
from narsa_chatbot.db.repository import get_user_by_id


def test_migration_checksum_is_stable_across_line_endings(tmp_path):
    migration = tmp_path / "0003_test.sql"
    migration.write_bytes(b"CREATE TABLE test (id INT);\r\n")
    crlf_checksum = _migration_checksum(migration)

    migration.write_bytes(b"CREATE TABLE test (id INT);\n")
    assert _migration_checksum(migration) == crlf_checksum


def test_migrations_are_versioned_idempotent_and_preserve_users(make_user):
    user, _, _ = make_user("user")

    with db_session() as conn, conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM auth_tokens WHERE user_id = %s", (user["id"],))
        token_count_before = cur.fetchone()[0]

    init_db()
    init_db()

    with db_session() as conn, conn.cursor() as cur:
        cur.execute("SELECT version FROM schema_migrations ORDER BY version")
        versions = [row[0] for row in cur.fetchall()]
        cur.execute("SELECT COUNT(*) FROM auth_tokens WHERE user_id = %s", (user["id"],))
        token_count_after = cur.fetchone()[0]

    assert versions == ["0001_initial_schema", "0002_auth_tokens"]
    assert token_count_after == token_count_before
    assert get_user_by_id(user["id"]) is not None
