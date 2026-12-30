"""Privacy, consent, and PII redaction helpers (Moroccan Law 09-08 awareness)."""

from __future__ import annotations

import re

# Patterns for Moroccan and generic PII redacted before logging.
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"(?:\+212|00212|0)[5-7]\d{8}\b")
_CNIE_RE = re.compile(r"\b[A-Z]{1,2}\d{5,6}\b")
_CARD_RE = re.compile(r"\b(?:\d[ -]*?){13,16}\b")
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def check_consent(consent: bool) -> bool:
    """Vérification minimale du consentement fourni par l'utilisateur."""
    return consent is True


def redact_pii(text: str) -> str:
    """Mask emails, Moroccan phone numbers, CNIE IDs, and card numbers for logs."""
    if not text:
        return ""
    cleaned = _EMAIL_RE.sub("[EMAIL]", text)
    cleaned = _PHONE_RE.sub("[PHONE]", cleaned)
    cleaned = _CNIE_RE.sub("[CNIE]", cleaned)
    cleaned = _CARD_RE.sub("[CARD]", cleaned)
    return cleaned


def sanitize_message(text: str, *, max_length: int = 2000) -> str:
    """Strip unsafe control characters and enforce message length bounds."""
    cleaned = _CONTROL_CHARS_RE.sub("", text or "").strip()
    if not cleaned:
        raise ValueError("Le message ne peut pas être vide.")
    if len(cleaned) > max_length:
        raise ValueError(
            f"Le message dépasse la longueur maximale autorisée ({max_length} caractères)."
        )
    return cleaned
