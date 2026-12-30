"""Open a clarification only when grounded alternatives remain."""

import re
from dataclasses import dataclass

from rag.retrieval.language import ARABIC, normalize_text

from .intent_detector import (
    CHANGE,
    DUPLICATE,
    PERMIT,
    RENEW,
    UPDATE,
    Intent,
    Language,
    detect_intents,
)

ALTERNATIVE = re.compile(r"\bou\b|(?:أو|او)(?=\s)", re.IGNORECASE)
OTHER_PERMIT = re.compile(
    r"\bpermis (?:de construire|de chasse|de travail|de sejour)\b|رخص(?:ة|ه) (?:البناء|العمل)"
)
STANDALONE_QUESTION = re.compile(
    r"^(?:quel(?:le|s|les)?|comment|combien|pourquoi|ou|quand|est.ce)\b"
    r"|^(?:ما|كم|اين|كيف|متي|هل|لماذا)\b"
)


@dataclass(frozen=True)
class Ambiguity:
    reason: str
    options: tuple[Intent, ...]
    language: Language


def detect_ambiguity(question: str) -> Ambiguity | None:
    """Detect vague changes and explicit alternatives about a known document type."""
    text = normalize_text(question)
    if not PERMIT.search(text) or OTHER_PERMIT.search(text):
        return None
    language: Language = "ar" if ARABIC.search(question) else "fr"
    explicit = detect_intents(question)
    if len(explicit) > 1 and ALTERNATIVE.search(question):
        return Ambiguity("explicit_alternatives", explicit, language)
    if not explicit and CHANGE.search(text):
        return Ambiguity("unspecified_permit_change", (RENEW, DUPLICATE, UPDATE), language)
    return None


def is_new_question(text: str) -> bool:
    return bool(STANDALONE_QUESTION.search(normalize_text(text).strip()))
