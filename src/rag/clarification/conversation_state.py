"""Immutable clarification state and deterministic interpretation of replies."""

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from rag.retrieval.language import normalize_text

from .ambiguity_detector import Ambiguity
from .intent_detector import Intent, detect_intents

if TYPE_CHECKING:
    from rag.service import RagResult


@dataclass(frozen=True)
class ClarificationState:
    initial_question: str
    ambiguity: Ambiguity
    prompt: str
    replies: tuple[str, ...] = ()
    reformulated_query: str | None = None
    result: "RagResult | None" = None


@dataclass(frozen=True)
class TurnResult:
    kind: Literal["answer", "clarification", "abstention"]
    result: "RagResult"
    state: ClarificationState | None = None


ORDINALS = {
    "premier": 1, "premiere": 1, "deuxieme": 2, "second": 2, "seconde": 2,
    "troisieme": 3, "quatrieme": 4,
    "الاول": 1, "الاولي": 1, "الثاني": 2, "الثانية": 2,
    "الثالث": 3, "الثالثة": 3, "الرابع": 4, "الرابعة": 4,
}
ORDINAL = re.compile(
    r"(?:(?:le|la|choix|option|رقم|الخيار|الاختيار)\s+)*("
    + "|".join(ORDINALS) + r"|\d{1,2})(?:\s+(?:choix|option|الخيار|الاختيار))?"
)


def resolve_choice(text: str, options: tuple[Intent, ...]) -> tuple[Intent, bool] | None:
    """Return an option and whether the reply only specifies its position."""
    normalized = normalize_text(text).strip(" .!?؟")
    ordinal = ORDINAL.fullmatch(normalized)
    if ordinal:
        key = ordinal[1]
        index = int(key) if key.isdecimal() else ORDINALS[key]
        return (options[index - 1], True) if 1 <= index <= len(options) else None
    if re.search(r"\b(?:pas|jamais|non|لا|ليس)\b", normalized):
        return None
    matches = detect_intents(text)
    if len(matches) == 1 and matches[0] in options:
        return matches[0], False
    return None


def reformulate(state: ClarificationState, option: Intent, reply: str, ordinal: bool) -> str:
    """Add the chosen intent while preserving the original wording and supplied details."""
    parts = [option.label(state.ambiguity.language), state.initial_question]
    if not ordinal:
        parts.append(reply)
    return "\n".join(parts)
