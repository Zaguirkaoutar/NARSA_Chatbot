"""Transactional, checksummed PostgreSQL schema migrations."""

from __future__ import annotations

import hashlib
import logging
import re
from pathlib import Path

from narsa_chatbot.db.database import SCHEMA_PATH, db_session

logger = logging.getLogger(__name__)
MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"
BASELINE_VERSION = "0001_initial_schema"
MIGRATION_NAME = re.compile(r"^\d{4}_[a-z0-9_]+\.sql$")
MIGRATION_LOCK_ID = 741_029_551


class MigrationError(RuntimeError):
    """Raised when migration history is inconsistent with the available files."""


def _migration_checksum(path: Path) -> str:
    content = path.read_bytes().replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    return hashlib.sha256(content).hexdigest()


def _migration_files() -> list[tuple[str, Path]]:
    files = [(BASELINE_VERSION, SCHEMA_PATH)]
    if MIGRATIONS_DIR.exists():
        for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
            if not MIGRATION_NAME.fullmatch(path.name):
                raise MigrationError(f"Nom de migration invalide : {path.name}")
            files.append((path.stem, path))

    versions = [version for version, _ in files]
    if len(versions) != len(set(versions)):
        raise MigrationError("Versions de migration dupliquées.")
    return files


def apply_migrations(database_url: str | None = None) -> None:
    """Apply unapplied migrations atomically, preserving data on existing schemas."""
    migrations = _migration_files()
    checksums = {
        version: _migration_checksum(path) for version, path in migrations
    }

    with db_session(database_url) as conn, conn.cursor() as cur:
        cur.execute("SELECT pg_advisory_xact_lock(%s)", (MIGRATION_LOCK_ID,))
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version VARCHAR(100) PRIMARY KEY,
                checksum CHAR(64) NOT NULL,
                applied_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        cur.execute("SELECT version, checksum FROM schema_migrations")
        applied = dict(cur.fetchall())

        unknown = set(applied) - set(checksums)
        if unknown:
            raise MigrationError(
                "La base contient des migrations plus récentes que cette version : "
                + ", ".join(sorted(unknown))
            )

        for version, path in migrations:
            expected_checksum = checksums[version]
            previous_checksum = applied.get(version)
            if previous_checksum is not None:
                if previous_checksum.strip() != expected_checksum:
                    raise MigrationError(
                        f"La migration appliquée {version} a été modifiée."
                    )
                continue

            cur.execute(path.read_text(encoding="utf-8"))
            cur.execute(
                """
                INSERT INTO schema_migrations (version, checksum)
                VALUES (%s, %s)
                """,
                (version, expected_checksum),
            )
            logger.info("Applied PostgreSQL migration %s.", version)
