"""Centralized application configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env", override=False)


def _parse_origins(raw: str) -> tuple[str, ...]:
    items = [item.strip().rstrip("/") for item in raw.split(",") if item.strip()]
    return tuple(items) or ("http://localhost:5173", "http://127.0.0.1:5173")


def _parse_int(name: str, default: int, *, minimum: int = 1) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    value = int(raw.strip())
    if value < minimum:
        raise ValueError(f"{name} must be >= {minimum}.")
    return value


def _parse_float(name: str, default: float, *, minimum: float = 0.1) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    value = float(raw.strip())
    if value < minimum:
        raise ValueError(f"{name} must be >= {minimum}.")
    return value


@dataclass(frozen=True)
class Settings:
    """Immutable runtime settings for the NARSA Chatbot backend."""

    app_name: str = "NARSA Intelligent Chatbot"
    app_env: str = "development"
    log_level: str = "INFO"
    database_url: str = field(default="", repr=False)
    cors_origins: tuple[str, ...] = (
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    )
    session_ttl_minutes: int = 60
    max_message_length: int = 2000
    rate_limit_per_minute: int = 120
    admin_jwt_secret: str = field(default="", repr=False)
    admin_jwt_expire_minutes: int = 120
    admin_refresh_token_expire_days: int = 7
    admin_username: str = "admin"
    admin_email: str = "admin@narsa.local"
    admin_password: str = field(default="", repr=False)
    rag_timeout_seconds: float = 20.0
    corpus_dir: Path = PROJECT_ROOT / "data" / "raw"

    @property
    def is_production(self) -> bool:
        return self.app_env.casefold() in {"prod", "production"}


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Read settings from environment variables (cached per process)."""
    load_dotenv(PROJECT_ROOT / ".env", override=False)
    app_env = os.getenv("APP_ENV", "development").strip() or "development"
    jwt_secret = os.getenv("ADMIN_JWT_SECRET", "").strip()
    if not jwt_secret:
        if app_env.casefold() in {"prod", "production"}:
            raise ValueError("ADMIN_JWT_SECRET is required in production.")
        jwt_secret = "dev-insecure-change-me-narsa-jwt-secret-key"

    return Settings(
        app_name=os.getenv("APP_NAME", "NARSA Intelligent Chatbot").strip(),
        app_env=app_env,
        log_level=os.getenv("LOG_LEVEL", "INFO").strip().upper(),
        database_url=os.getenv("DATABASE_URL", "").strip(),
        cors_origins=_parse_origins(
            os.getenv(
                "CORS_ORIGINS",
                "http://localhost:5173,http://127.0.0.1:5173",
            )
        ),
        session_ttl_minutes=_parse_int("SESSION_TTL_MINUTES", 60, minimum=1),
        max_message_length=_parse_int("MAX_MESSAGE_LENGTH", 2000, minimum=10),
        rate_limit_per_minute=_parse_int("RATE_LIMIT_PER_MINUTE", 120, minimum=1),
        admin_jwt_secret=jwt_secret,
        admin_jwt_expire_minutes=_parse_int(
            "ADMIN_JWT_EXPIRE_MINUTES", 120, minimum=5
        ),
        admin_refresh_token_expire_days=_parse_int(
            "ADMIN_REFRESH_TOKEN_EXPIRE_DAYS", 7, minimum=1
        ),
        admin_username=os.getenv("ADMIN_USERNAME", "admin").strip(),
        admin_email=os.getenv("ADMIN_EMAIL", "admin@narsa.local").strip(),
        admin_password=os.getenv("ADMIN_PASSWORD", "").strip(),
        rag_timeout_seconds=_parse_float("RAG_TIMEOUT_SECONDS", 20.0, minimum=1.0),
        corpus_dir=Path(os.getenv("NARSA_CORPUS_DIR", str(PROJECT_ROOT / "data" / "raw"))),
    )


def reset_settings_cache() -> None:
    """Clear cached settings (useful in tests)."""
    get_settings.cache_clear()
