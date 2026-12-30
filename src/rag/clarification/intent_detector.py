"""Recognize procedural intents without depending on the indexed documents."""

import re
from dataclasses import dataclass
from typing import Literal

from rag.retrieval.language import normalize_text

Language = Literal["fr", "ar"]


@dataclass(frozen=True)
class Intent:
    key: str
    french: str
    arabic: str
    vocabulary: str
    evidence: str

    def label(self, language: Language) -> str:
        return self.arabic if language == "ar" else self.french


RENEW = Intent(
    "renewal", "Renouveler le permis de conduire", "تجديد رخصة السياقة",
    r"\b(?:renouvel\w*|expir\w*|perim\w*)\b|تجديد|انتهت|انتهاء",
    r"\brenouvel\w*\s+(?:(?:du|de|le|mon|son|votre|support)\s+)*permis\b"
    r"|تجديد\s+رخص",
)
DUPLICATE = Intent(
    "duplicate", "Demander un duplicata du permis de conduire",
    "طلب نسخة من رخصة السياقة",
    r"\b(?:duplicata|perte|perdu\w*|vol|vole\w*)\b|نسخة|ضياع|فقد|سرق",
    r"\b(?:demander\s+(?:un|le)\s+duplicata|duplicata\s+(?:est\s+)?delivr\w*)\b"
    r"|طلب\s+نسخة",
)
UPDATE = Intent(
    "update", "Modifier les informations du permis de conduire",
    "تعديل البيانات في رخصة السياقة",
    r"\b(?:information\w*|donnee\w*|rectifi\w*|corrig\w*|adresse|prenom|nom)\b"
    r"|البيانات|المعلومات|تصحيح",
    r"(?:modifi|rectifi|corrig)\w*|تعديل|تصحيح",
)
MILITARY = Intent(
    "military_conversion", "Convertir un brevet militaire en permis de conduire",
    "تحويل شهادة القيادة العسكرية إلى رخصة سياقة",
    r"\bmilitaire\w*\b|عسكري",
    r"militaire\w*|عسكري",
)
EXCHANGE = Intent(
    "foreign_exchange", "Échanger un permis de conduire étranger",
    "استبدال رخصة السياقة الأجنبية",
    r"\betranger\w*\b|(?:الاجنبية|اجنبية)",
    r"\bechang\w*\b|استبدال",
)
INTENTS = (RENEW, DUPLICATE, UPDATE, MILITARY, EXCHANGE)

PERMIT = re.compile(r"\bpermis\b|رخص(?:ة|تي|تك)\b")
CHANGE = re.compile(r"\b(?:chang\w*|remplac\w*|refair\w*)\b|تغيير|تبديل|استبدال|اغير")
LOSS = re.compile(r"\b(?:perte|perdu\w*)\b|ضياع|فقد")
THEFT = re.compile(r"\b(?:vol|vole\w*)\b|سرق")
EXPIRY = re.compile(r"\b(?:expir\w*|perim\w*)\b|انتهت|انتهاء")


def detect_intents(text: str) -> tuple[Intent, ...]:
    """Return the stable catalog order, regardless of term order in the question."""
    normalized = normalize_text(text)
    return tuple(intent for intent in INTENTS if re.search(intent.vocabulary, normalized))


def evidence_matches(intent: Intent, user_text: str, evidence: str) -> bool:
    """Require the selected intent and explicit cause in the returned excerpt."""
    normalized = normalize_text(evidence)
    if not PERMIT.search(normalized) or not re.search(intent.evidence, normalized):
        return False
    context = normalize_text(user_text)
    numbers = set(re.findall(r"\b\d+\b", context))
    if not numbers <= set(re.findall(r"\b\d+\b", normalized)):
        return False
    causes = {DUPLICATE: (LOSS, THEFT), RENEW: (EXPIRY,)}.get(intent, ())
    return all(not cause.search(context) or cause.search(normalized) for cause in causes)
