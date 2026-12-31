"""Adapter integrating Hajar's RAG engine (`src/rag/`) into the backend safely.

This module does NOT modify `src/rag/`. It wraps `rag.service.answer_turn`,
handles ClarificationState JSON serialization for PostgreSQL persistence,
captures latency, detects query language, and degrades gracefully on errors.
"""

from __future__ import annotations

import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeoutError
from dataclasses import dataclass, field
from typing import Any

from narsa_chatbot.config import get_settings

logger = logging.getLogger(__name__)

_FALLBACK_FR = (
    "Je n’ai pas trouvé de passage suffisamment pertinent. "
    "Vous pouvez reformuler votre question ou contacter la NARSA."
)
_FALLBACK_AR = "لم أجد مقتطفًا مناسبًا. يمكنك إعادة صياغة السؤال أو التواصل مع نارسا."
_ERROR_FR = (
    "Le moteur d'assistance rencontre une indisponibilité temporaire. "
    "Veuillez réessayer dans quelques instants."
)


@dataclass(frozen=True)
class RagAdapterResult:
    """Normalized AI engine response consumed by `chat_service`."""

    answer: str
    status: str  # "success" | "clarification" | "fallback" | "error"
    kind: str  # "answer" | "clarification" | "abstention" | "error"
    confident: bool
    detected_language: str
    sources: list[dict[str, Any]] = field(default_factory=list)
    clarification_state: dict[str, Any] | None = None
    response_time_ms: float = 0.0
    engine_mode: str = "rag-extractive"


def _load_rag_modules() -> dict[str, Any]:
    """Import Hajar's RAG modules lazily so the backend reports status cleanly."""
    from rag.clarification.ambiguity_detector import Ambiguity
    from rag.clarification.conversation_state import ClarificationState
    from rag.clarification.intent_detector import INTENTS
    from rag.config.settings import load_llm_settings
    from rag.retrieval.query import detect_query_language
    from rag.service import answer_turn

    return {
        "Ambiguity": Ambiguity,
        "ClarificationState": ClarificationState,
        "INTENTS_BY_KEY": {intent.key: intent for intent in INTENTS},
        "load_llm_settings": load_llm_settings,
        "detect_query_language": detect_query_language,
        "answer_turn": answer_turn,
    }


def serialize_clarification_state(state: Any | None) -> dict[str, Any] | None:
    """Convert Hajar's immutable ClarificationState into JSON-safe dict for DB."""
    if state is None or getattr(state, "result", None) is not None:
        return None
    ambiguity = state.ambiguity
    return {
        "initial_question": state.initial_question,
        "ambiguity": {
            "reason": ambiguity.reason,
            "options": [opt.key for opt in ambiguity.options],
            "language": ambiguity.language,
        },
        "prompt": state.prompt,
        "replies": list(state.replies),
        "reformulated_query": state.reformulated_query,
    }


def deserialize_clarification_state(
    data: dict[str, Any] | None, modules: dict[str, Any]
) -> Any | None:
    """Rebuild Hajar's ClarificationState from persisted JSON dict."""
    if not data or not isinstance(data, dict):
        return None
    try:
        amb_data = data["ambiguity"]
        intents_by_key = modules["INTENTS_BY_KEY"]
        options = tuple(
            intents_by_key[key] for key in amb_data["options"] if key in intents_by_key
        )
        if not options:
            return None
        ambiguity = modules["Ambiguity"](
            reason=str(amb_data["reason"]),
            options=options,
            language="ar" if amb_data.get("language") == "ar" else "fr",
        )
        return modules["ClarificationState"](
            initial_question=str(data["initial_question"]),
            ambiguity=ambiguity,
            prompt=str(data["prompt"]),
            replies=tuple(str(r) for r in data.get("replies", [])),
            reformulated_query=data.get("reformulated_query"),
            result=None,
        )
    except (KeyError, TypeError, ValueError) as exc:
        logger.warning("Ignoring invalid persisted clarification state: %s", exc)
        return None


def get_rag_health() -> dict[str, Any]:
    """Return non-sensitive health information about Hajar's RAG engine."""
    settings = get_settings()
    try:
        modules = _load_rag_modules()
        llm = modules["load_llm_settings"]()
        mode = f"rag-llm:{llm.provider}" if llm is not None else "rag-extractive"
        corpus_exists = settings.corpus_dir.is_dir()
        pdf_count = (
            len(list(settings.corpus_dir.rglob("*.pdf"))) if corpus_exists else 0
        )
        chroma_dir = os.getenv("NARSA_CHROMA_DIR", "").strip()
        return {
            "status": "ok",
            "mode": mode,
            "corpus_pdfs": pdf_count,
            "vectorstore_configured": bool(chroma_dir),
        }
    except (ImportError, OSError, ValueError) as exc:  # pragma: no cover
        logger.warning("RAG engine health probe failed: %s", type(exc).__name__)
        return {"status": "degraded", "mode": "unavailable", "corpus_pdfs": 0}


def warm_rag_engine() -> None:
    """Load the document corpus before the first user request."""
    start = time.perf_counter()
    modules = _load_rag_modules()
    modules["answer_turn"]("Quelle est la météo demain à Rabat ?")
    logger.info(
        "RAG corpus initialized in %.2f ms",
        (time.perf_counter() - start) * 1000,
    )


def _detect_mode(modules: dict[str, Any]) -> str:
    try:
        llm = modules["load_llm_settings"]()
        if llm is not None:
            return f"rag-llm:{llm.provider}"
    except ValueError:
        pass
    return "rag-extractive"


def _format_sources(rag_result: Any) -> list[dict[str, Any]]:
    formatted: list[dict[str, Any]] = []
    for source in getattr(rag_result, "sources", []) or []:
        formatted.append(
            {
                "document": source.document,
                "page_start": int(source.page_start),
                "page_end": int(source.page_end),
                "chunk_id": source.chunk_id,
            }
        )
    return formatted


def ask_rag_engine(
    message: str,
    *,
    requested_language: str = "fr",
    clarification_state_data: dict[str, Any] | None = None,
    timeout_seconds: float | None = None,
) -> RagAdapterResult:
    """Invoke Hajar's `answer_turn` with timeout and safe error handling."""
    start = time.perf_counter()
    timeout = (
        timeout_seconds
        if timeout_seconds is not None
        else get_settings().rag_timeout_seconds
    )

    try:
        modules = _load_rag_modules()
    except (ImportError, OSError, ValueError) as exc:
        elapsed = round((time.perf_counter() - start) * 1000, 2)
        logger.error("Failed to load RAG engine: %s", type(exc).__name__)
        return RagAdapterResult(
            answer=_ERROR_FR,
            status="error",
            kind="error",
            confident=False,
            detected_language=requested_language if requested_language != "auto" else "fr",
            response_time_ms=elapsed,
            engine_mode="unavailable",
        )

    detected_lang = modules["detect_query_language"](message)
    mode = _detect_mode(modules)
    state = deserialize_clarification_state(clarification_state_data, modules)

    def _invoke():
        return modules["answer_turn"](message, state)

    executor = ThreadPoolExecutor(max_workers=1)
    try:
        future = executor.submit(_invoke)
        turn = future.result(timeout=timeout)
    except FuturesTimeoutError:
        elapsed = round((time.perf_counter() - start) * 1000, 2)
        logger.warning("RAG engine timed out after %.1fs", timeout)
        return RagAdapterResult(
            answer=_ERROR_FR,
            status="error",
            kind="error",
            confident=False,
            detected_language=detected_lang,
            clarification_state=clarification_state_data,
            response_time_ms=elapsed,
            engine_mode=mode,
        )
    except Exception as exc:
        elapsed = round((time.perf_counter() - start) * 1000, 2)
        logger.exception("RAG engine execution error: %s", type(exc).__name__)
        return RagAdapterResult(
            answer=_FALLBACK_AR if detected_lang in {"ar", "darija_ar"} else _FALLBACK_FR,
            status="error",
            kind="error",
            confident=False,
            detected_language=detected_lang,
            response_time_ms=elapsed,
            engine_mode=mode,
        )
    finally:
        executor.shutdown(wait=False, cancel_futures=True)

    elapsed = round((time.perf_counter() - start) * 1000, 2)
    rag_res = turn.result
    sources = _format_sources(rag_res)
    next_state = serialize_clarification_state(turn.state)

    if turn.kind == "clarification":
        status = "clarification"
    elif turn.kind == "answer":
        status = "success"
    else:
        status = "fallback"

    return RagAdapterResult(
        answer=rag_res.answer,
        status=status,
        kind=turn.kind,
        confident=bool(rag_res.confident),
        detected_language=detected_lang,
        sources=sources,
        clarification_state=next_state,
        response_time_ms=elapsed,
        engine_mode=mode,
    )
