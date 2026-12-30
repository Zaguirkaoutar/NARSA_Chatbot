"""Safe database seeding (initial admin account from environment variables)."""

from __future__ import annotations

import logging

from narsa_chatbot.config import get_settings
from narsa_chatbot.db.database import init_db
from narsa_chatbot.db.models import UserRecord
from narsa_chatbot.db.repository import create_user, get_user_by_username_or_email
from narsa_chatbot.security.auth import hash_password

logger = logging.getLogger(__name__)


def ensure_admin_user(*, database_url: str | None = None) -> dict | None:
    """Create the initial admin account if ADMIN_PASSWORD is configured and absent."""
    settings = get_settings()
    if not settings.admin_password:
        logger.info("ADMIN_PASSWORD not set; skipping automatic admin seed.")
        return None
    existing = get_user_by_username_or_email(
        settings.admin_username, database_url=database_url
    )
    if existing is not None:
        return existing
    user = create_user(
        UserRecord(
            username=settings.admin_username,
            email=settings.admin_email,
            password_hash=hash_password(settings.admin_password),
            role="admin",
            is_active=True,
            consent_given=True,
        ),
        database_url=database_url,
    )
    logger.info("Created initial admin user '%s'.", user["username"])
    return user


def main() -> None:
    init_db()
    ensure_admin_user()
    print("Database schema initialized.")


if __name__ == "__main__":
    main()
