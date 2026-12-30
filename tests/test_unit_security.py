"""Unit tests for password hashing, JWT tokens, PII redaction, and rate limiting."""

from __future__ import annotations

import pytest
from fastapi import HTTPException

from narsa_chatbot.security.auth import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from narsa_chatbot.security.privacy import check_consent, redact_pii, sanitize_message
from narsa_chatbot.security.rate_limit import SlidingWindowRateLimiter


def test_password_hash_and_verify():
    hashed = hash_password("NarsaSecret#2026")
    assert hashed.startswith("scrypt$")
    assert verify_password("NarsaSecret#2026", hashed) is True
    assert verify_password("WrongPassword", hashed) is False
    assert verify_password("NarsaSecret#2026", "invalid-hash") is False


def test_short_password_rejected():
    with pytest.raises(ValueError):
        hash_password("short")


def test_jwt_lifecycle_and_errors():
    user = {"id": 42, "username": "kaoutar", "role": "admin"}
    token = create_access_token(user, expires_minutes=15)
    payload = decode_access_token(token)
    assert payload["sub"] == "42"
    assert payload["username"] == "kaoutar"
    assert payload["role"] == "admin"

    with pytest.raises(HTTPException) as tampered:
        decode_access_token(token + "x")
    assert tampered.value.status_code == 401

    expired = create_access_token(user, expires_minutes=-1)
    with pytest.raises(HTTPException) as exp_exc:
        decode_access_token(expired)
    assert exp_exc.value.status_code == 401


def test_consent_and_pii_redaction():
    assert check_consent(True) is True
    assert check_consent(False) is False

    raw = "Mon email est test@example.com, tel 0612345678, CNIE AB123456."
    redacted = redact_pii(raw)
    assert "test@example.com" not in redacted
    assert "0612345678" not in redacted
    assert "AB123456" not in redacted
    assert "[EMAIL]" in redacted
    assert "[PHONE]" in redacted
    assert "[CNIE]" in redacted


def test_sanitize_message():
    assert sanitize_message("  Bonjour\x00 NARSA  ") == "Bonjour NARSA"
    with pytest.raises(ValueError):
        sanitize_message("   ")
    with pytest.raises(ValueError):
        sanitize_message("a" * 50, max_length=20)


def test_sliding_window_rate_limiter():
    limiter = SlidingWindowRateLimiter(max_requests=2, window_seconds=10)
    assert limiter.allow("1.2.3.4", now=100.0) is True
    assert limiter.allow("1.2.3.4", now=101.0) is True
    assert limiter.allow("1.2.3.4", now=102.0) is False
    # Different IP is unaffected.
    assert limiter.allow("5.6.7.8", now=102.0) is True
    # After window expires, IP is allowed again.
    assert limiter.allow("1.2.3.4", now=111.0) is True
