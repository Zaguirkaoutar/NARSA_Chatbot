"""Answer by returning exact excerpts from official PDF passages."""

import logging
import os
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path

from rag.chunking import Chunk
from rag.clarification import ClarificationState, TurnResult
from rag.clarification.ambiguity_detector import detect_ambiguity, is_new_question
from rag.clarification.conversation_state import reformulate, resolve_choice
from rag.clarification.intent_detector import evidence_matches
from rag.clarification.question_generator import clarification_prompt
from rag.config.settings import (
    MINIMUM_COSINE,
    MULTILINGUAL_E5,
    LlmSettings,
    load_llm_settings,
)
from rag.corpus import CORPUS, read_corpus
from rag.embeddings import EmbeddingEncoder
from rag.generation import (
    AnswerGenerator,
    GenerationError,
    PassageReference,
    build_generator,
)
from rag.retrieval import LexicalRetriever
from rag.retrieval.hybrid import HybridRetriever
from rag.retrieval.language import ARABIC, normalize_text, search_hints
from rag.retrieval.lexical import terms_for
from rag.retrieval.procedures import (
    dated_table_question,
    exact_procedure_passages,
    has_location_evidence,
    location_kind,
    matches_requested_relation,
    permit_fee_evidence,
    structured_question_evidence,
)
from rag.retrieval.query import prepare_query
from rag.vectorstore.chroma_store import ChromaStore

logger = logging.getLogger(__name__)

FALLBACK = (
    "Je n’ai pas trouvé de passage suffisamment pertinent. "
    "Vous pouvez reformuler votre question ou contacter la NARSA."
)
GREETINGS = {"bonjour", "bonsoir", "salut"}
NUMBERED_LIST_PREFIX = re.compile(r"^\d+[.)][^\S\r\n]+(?=[^\W\d_])")
WEATHER_QUESTION = re.compile(
    r"^(?:quelle\s+(?:est\s+la\s+)?meteo\b|quel\s+temps\s+(?:fait|fera)[ -]il\b"
    r"|كيف\s+(?:سيكون\s+)?الطقس\b|ما\s+(?:حاله\s+)?الطقس\b)"
)
ARABIC_FALLBACK = "لم أجد مقتطفًا مناسبًا. يمكنك إعادة صياغة السؤال أو التواصل مع نارسا."


@dataclass(frozen=True)
class Source:
    document: str
    page_start: int
    page_end: int
    chunk_id: str


@dataclass(frozen=True)
class RagResult:
    answer: str
    sources: list[Source]
    confident: bool


@lru_cache(maxsize=1)
def _load_corpus(
    root: Path, files: tuple[tuple[Path, int, int], ...]
) -> tuple[list[Chunk], LexicalRetriever]:
    chunks = list(read_corpus(root, [path for path, _, _ in files]))
    return chunks, LexicalRetriever(chunks)


@lru_cache(maxsize=1)
def _open_hybrid(directory: Path, minimum_similarity: float) -> HybridRetriever:
    encoder = EmbeddingEncoder(MULTILINGUAL_E5)
    return HybridRetriever(
        ChromaStore(directory, encoder.settings), encoder, minimum_similarity=minimum_similarity
    )


def _excerpt(question: str, chunk: Chunk) -> str | None:
    """Preserve continuous text or select one unambiguous multicolumn row."""
    if permit_fee_evidence(question, chunk.content, chunk.document_name) is False:
        return None
    prepared = prepare_query(question)
    effective_question = prepared.canonical_query if prepared.is_darija else question
    location = location_kind(effective_question)
    if location is not None and not has_location_evidence(location, chunk.content):
        return None
    terms = set(terms_for(effective_question + " " + search_hints(question)))
    content_terms = set(terms_for(chunk.content))
    structured = structured_question_evidence(question, chunk.content)
    if structured is False:
        return None
    clauses = re.split(r"\bet\b|(?<=\s)و(?=ال)", question.casefold())
    if not dated_table_question(question) and len(clauses) > 1:
        for clause in clauses:
            hints = search_hints(clause)
            required = set(terms_for(hints or clause))
            if not required or 2 * len(required & content_terms) < len(required):
                return None
    sources = chunk.metadata.get("sources", [])
    if len(sources) != 1 or sources[0]["content_type"] != "table":
        return chunk.content
    metadata = sources[0]["metadata"]
    rows = metadata.get("rows")
    if not rows or metadata.get("status") not in {"ruled", "aligned"}:
        return None
    if all(len(row) == 1 for row in rows):
        # Layout rows may be wrapped lines of the same passage.
        return chunk.content
    if any(
        cell.get("rowspan", 1) > 1 or cell.get("colspan", 1) > 1
        for cell in metadata.get("cells", [])
    ):
        return chunk.content
    header = metadata.get("headers") or metadata.get("header_candidate")
    if header != rows[0]:
        return chunk.content
    shared_terms = set(terms_for(" ".join((cell or "") for cell in header)))
    terms -= shared_terms
    start, end = chunk.metadata.get("table_row_range", (1, len(rows)))
    lines = [" | ".join(" ".join((cell or "").split()) for cell in row) for row in rows[start:end]]
    candidates = [(terms & set(terms_for(line)), line) for line in lines]
    anchors = set().union(*(found for found, _ in candidates))
    matches = [line for found, line in candidates if anchors and found == anchors]
    if anchors and not matches:
        return None
    if len(matches) != 1:
        return chunk.content
    labels = " | ".join(" ".join((cell or "").split()) for cell in header)
    if labels not in chunk.content or matches[0] not in chunk.content:
        return chunk.content
    return chunk.content[:chunk.content.index(labels)] + labels + "\n" + matches[0]


@lru_cache(maxsize=4)
def _cached_generator(settings: LlmSettings) -> AnswerGenerator:
    return build_generator(settings)


def _configured_generator() -> AnswerGenerator | None:
    try:
        settings = load_llm_settings()
    except ValueError as exc:
        logger.warning("Invalid LLM configuration; using extractive mode: %s", exc)
        return None
    return None if settings is None else _cached_generator(settings)


def _fallback_result(question: str) -> RagResult:
    return RagResult(ARABIC_FALLBACK if ARABIC.search(question) else FALLBACK, [], False)


def _validate_passages(
    question: str,
    passages: Iterable[Chunk],
    *,
    evidence_check: Callable[[str], bool] | None = None,
) -> list[PassageReference]:
    """Keep only excerpts that pass all deterministic documentary evidence checks."""
    if WEATHER_QUESTION.search(normalize_text(question).strip()):
        return []
    validated: list[PassageReference] = []
    for passage in passages:
        excerpt = _excerpt(question, passage)
        if excerpt is None or (evidence_check is not None and not evidence_check(excerpt)):
            continue
        if not matches_requested_relation(question, excerpt):
            continue
        evidence = [
            (source["page_start"], source["page_end"])
            for source in passage.metadata.get("sources", [])
            if source["content_type"] != "heading"
        ]
        start = min((pages[0] for pages in evidence), default=passage.page_start)
        end = max((pages[1] for pages in evidence), default=passage.page_end)
        section_path = passage.metadata.get("section_path")
        section_label = (
            " — ".join(section_path)
            if isinstance(section_path, list) and section_path
            else passage.section
        )
        validated.append(
            PassageReference(
                passage.document_name, start, end, passage.chunk_id, excerpt, section=section_label
            )
        )
    return validated


def answer_from_passages(
    question: str, passages: Iterable[Chunk], *,
    evidence_check: Callable[[str], bool] | None = None,
) -> RagResult:
    """Apply deterministic extractive evidence checks (used by offline evaluation)."""
    validated = _validate_passages(question, passages, evidence_check=evidence_check)
    if not validated:
        return _fallback_result(question)
    first = validated[0]
    source = Source(first.document, first.page_start, first.page_end, first.chunk_id)
    return RagResult(first.content, [source], True)


def generate_answer(
    question: str,
    passages: Iterable[Chunk],
    *,
    evidence_check: Callable[[str], bool] | None = None,
    generator: AnswerGenerator | None = None,
) -> RagResult:
    """Generate a grounded final answer when an LLM is active, with extractive fallback."""
    validated = _validate_passages(question, passages, evidence_check=evidence_check)
    if not validated:
        return _fallback_result(question)
    first = validated[0]
    extractive = RagResult(
        first.content,
        [Source(first.document, first.page_start, first.page_end, first.chunk_id)],
        True,
    )
    active = generator if generator is not None else _configured_generator()
    if active is None:
        return extractive
    try:
        generated = active.generate(question, validated)
    except (GenerationError, TimeoutError, OSError) as exc:
        logger.warning(
            "LLM generation unavailable; falling back to extractive excerpt: %s", exc
        )
        return extractive
    if not generated.sufficient:
        return _fallback_result(question)
    if not generated.used_indices or any(
        not 1 <= index <= len(validated) for index in generated.used_indices
    ):
        logger.warning(
            "LLM generator returned invalid passage indices; falling back to extractive excerpt."
        )
        return extractive
    sources = [
        Source(ref.document, ref.page_start, ref.page_end, ref.chunk_id)
        for ref in (validated[index - 1] for index in generated.used_indices)
    ]
    return RagResult(generated.answer, sources, True)


def _retrieve(query: str) -> list[Chunk]:
    configured = os.getenv("NARSA_CHROMA_DIR")
    if configured:
        threshold = float(os.getenv("NARSA_MIN_COSINE", str(MINIMUM_COSINE)))
        return _open_hybrid(Path(configured).resolve(), threshold).search(query)

    files = []
    for path in sorted(CORPUS.rglob("*.pdf")):
        stat = path.stat()
        files.append((path, stat.st_mtime_ns, stat.st_size))
    chunks, retriever = _load_corpus(CORPUS, tuple(files))
    exact = exact_procedure_passages(query, chunks)
    if exact is not None:
        return exact[:4]

    passages = retriever.search(query)
    if passages:
        return passages

    prepared = prepare_query(query)
    if prepared.language == "fr" and prepared.hints:
        return retriever.search(prepared.hints)
    return []


def answer(question: str, history=None) -> RagResult:
    """Return a standalone grounded answer. Accept history for API compatibility."""
    query = NUMBERED_LIST_PREFIX.sub("", question.strip(), count=1)
    if query.casefold().rstrip(" !.") in GREETINGS:
        return RagResult("Bonjour, quelle est votre question sur les services NARSA ?", [], False)
    if not query:
        return RagResult(FALLBACK, [], False)
    return generate_answer(query, _retrieve(query))


def answer_turn(question: str, state: ClarificationState | None = None) -> TurnResult:
    """Answer or open a bounded clarification for the caller's own conversation."""
    if state is None or state.result is not None or is_new_question(question):
        ambiguity = detect_ambiguity(question)
        if ambiguity is not None:
            prompt = clarification_prompt(ambiguity)
            current = ClarificationState(question, ambiguity, prompt)
            return TurnResult("clarification", RagResult(prompt, [], False), current)
        result = answer(question)
        is_greeting = question.strip().casefold().rstrip(" !.") in GREETINGS
        return TurnResult("answer" if result.confident or is_greeting else "abstention", result)

    replies = (*state.replies, question)
    choice = resolve_choice(question, state.ambiguity.options)
    if choice is None:
        if not state.replies:
            prompt = clarification_prompt(state.ambiguity, retry=True)
            return TurnResult(
                "clarification", RagResult(prompt, [], False),
                replace(state, replies=replies),
            )
        result = answer_from_passages(state.initial_question, [])
        return TurnResult("abstention", result, replace(state, replies=replies, result=result))

    option, ordinal = choice
    query = reformulate(state, option, question, ordinal)
    result = generate_answer(
        query, _retrieve(query), evidence_check=lambda excerpt: evidence_matches(option, query, excerpt)
    )
    completed = replace(state, replies=replies, reformulated_query=query, result=result)
    return TurnResult("answer" if result.confident else "abstention", result, completed)
