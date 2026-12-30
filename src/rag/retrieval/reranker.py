"""General deterministic multi-signal reranker and topic-coherence relevance gate."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from rag.chunking import Chunk

from .language import normalize_text
from .lexical import LexicalRetriever, terms_for
from .query import PreparedQuery, content_stems, stem_french, stemmed_terms

MONETARY_CONTENT = re.compile(
    r"\b(?:tarif\w*|prix|cout\w*|taxe\w*|droits?\s+de\s+timbre|bulletin\s+offic\w*|"
    r"redevance\w*|amende\w*|dh|mad|dirhams?|ht|ttc)\b"
)
MONETARY_AMOUNT = re.compile(
    r"\b\d[\d\s.,]*\s*(?:dh|mad|dirhams?)\b|\|\s*\d[\d\s.,]*(?:\s*\||$)"
    r"|\bbulletin\s+offic\w*",
    re.MULTILINE,
)
MONETARY_CONCEPTS = frozenset(
    stem_french(word)
    for word in (
        "prix", "tarif", "tarification", "cout", "couter", "paiement",
        "frais", "montant", "taxe", "droit", "timbre",
    )
)
FORMAT_CONCEPTS = frozenset(
    stem_french(word)
    for word in (
        "grille", "tableau", "liste", "bareme", "information", "detail",
        "etape", "demarche", "procedure", "piece", "papier", "document",
        "dossier", "justificatif",
    )
)
FILE_CONCEPTS = frozenset(
    stem_french(word)
    for word in ("piece", "papier", "dossier", "document", "justificatif")
)
FILE_EVIDENCE = re.compile(
    r"\b(?:pieces?\s+(?:a\s+fournir|suivantes|justificatives|requises)|"
    r"dossier\s+(?:se\s+compose|doit\s+(?:comprendre|comporter|contenir)|"
    r"administratif|de\s+candidature|d['’]echange)|"
    r"(?:une?\s+|deux\s+)?(?:copie|photocopie|imprime|justificatif|attestation|"
    r"recu\s+de\s+paiement|photos?\s+d['’]identite)\s+(?:de|du|d['’]|relatif))\b"
)
DOSSIER_SECTION = re.compile(r"^dossier\b")
LEGAL_QUERY_CUE = re.compile(
    r"\b(?:loi|decret|arrete|dahir|article|bulletin\s+offic\w*|juridiqu\w*|reglement\w*|"
    r"texte\w*\s+de\s+reference\w*)\b|(?:قانون|مرسوم|ظهير|مادة|قرار|نصوص)"
)
LEGAL_REF_SECTION = re.compile(r"^textes?\s+de\s+references?\b")
LEGAL_CITATION_MARKERS = re.compile(r"\b(?:loi\s+\d|decret\s+n|arrete\b|dahir\s+n|bo\s+n)\b")

# General scalar-unit threshold matching (e.g. user states "70 ans" or "17 ans",
# while the document states a comparative threshold rule like "plus de 65 ans" or "18 ans révolus").
UNIT_PATTERNS: dict[str, tuple[re.Pattern[str], re.Pattern[str]]] = {
    "ans": (
        re.compile(r"\b(\d+)\s*(?:ans?|annees?|سنة|سنوات|عام|اعوام|3am)\b"),
        re.compile(
            r"\b(?:plus\s+de|moins\s+de|au\s+moins|minimum|maximum|age\w*\s+de|revolus?|"
            r"superieur\w*|inferieur\w*|des\s+l['’]age)\b[^.!?;]{0,60}?\bans?\b"
            r"|\b\d+\s*ans?\s*(?:revolus?|et\s+plus|ou\s+plus|minimum|maximum)\b"
        ),
    ),
    "mois": (
        re.compile(r"\b(\d+)\s*(?:mois|شهر|اشهر)\b"),
        re.compile(
            r"\b(?:plus\s+de|moins\s+de|au\s+moins|delai\s+maximum|inferieur\w*|superieur\w*)"
            r"[^.!?;]{0,45}?\bmois\b"
        ),
    ),
    "jours": (
        re.compile(r"\b(\d+)\s*(?:jours?|يوم|ايام)\b"),
        re.compile(
            r"\b(?:plus\s+de|moins\s+de|au\s+moins|valable|delai\s+maximum)"
            r"[^.!?;]{0,45}?\bjours?\b"
        ),
    ),
    "kg": (
        re.compile(r"\b(\d+)\s*(?:kg|kilogrammes?|tonnes?)\b"),
        re.compile(
            r"\b(?:inferieur\w*|superieur\w*|plus\s+de|moins\s+de|>|<)"
            r"[^.!?;]{0,35}?\b(?:kg|tonnes?)\b"
        ),
    ),
    "cv": (
        re.compile(r"\b(\d+)\s*(?:cv|chevaux|احصنة)\b"),
        re.compile(
            r"\b(?:inferieur\w*|superieur\w*|plus\s+de|moins\s+de)"
            r"[^.!?;]{0,35}?\bcv\b"
        ),
    ),
}
EXISTENTIAL_NUMBER_QUERY = re.compile(
    r"\b(?:figure[- ]t[- ]il|existe[- ]t[- ]il|present\w*|mentionne\w*)\b|موجود"
)


@dataclass(frozen=True)
class RankedCandidate:
    chunk: Chunk
    score: float
    dense_similarity: float
    lexical_score: float
    idf_coverage: float


def has_monetary_evidence(content: str) -> bool:
    """Check whether a passage contains general tariff, fee, or monetary evidence."""
    return bool(MONETARY_CONTENT.search(normalize_text(content)))


def has_concrete_amount(content: str) -> bool:
    """Check whether a passage contains an explicit monetary amount, tariff cell, or BO ref."""
    return bool(MONETARY_AMOUNT.search(normalize_text(content)))


def has_file_evidence(chunk: Chunk) -> bool:
    """Check whether a passage describes required dossier items or supporting documents."""
    section = normalize_text(chunk.section or "").strip()
    if DOSSIER_SECTION.match(section):
        return True
    return bool(FILE_EVIDENCE.search(normalize_text(chunk.content)))


def is_legal_reference_appendix(chunk: Chunk) -> bool:
    """Identify bibliographic legal-reference appendix chunks structurally."""
    section = normalize_text(chunk.section or "").strip()
    content = normalize_text(chunk.content).strip()
    if LEGAL_REF_SECTION.match(section) or LEGAL_REF_SECTION.match(content):
        return True
    return len(LEGAL_CITATION_MARKERS.findall(content)) >= 2 and "arrete" in content


def _extract_number_units(prepared: PreparedQuery) -> dict[str, str]:
    """Map standalone query numbers to their general scalar unit when present."""
    combined = normalize_text(f"{prepared.original} {prepared.canonical_query}")
    units: dict[str, str] = {}
    for unit, (query_re, _) in UNIT_PATTERNS.items():
        for match in query_re.finditer(combined):
            if match.group(1) in prepared.required_numbers:
                units[match.group(1)] = unit
    return units


def _satisfies_numeric_constraints(
    prepared: PreparedQuery,
    chunk: Chunk,
    number_units: Mapping[str, str],
) -> bool:
    """Check exact numeric match or unit-matched comparative threshold rule."""
    if not prepared.required_numbers:
        return True
    content_norm = " ".join(normalize_text(chunk.content).split())
    content_raw_terms = set(terms_for(chunk.content))
    existential = bool(EXISTENTIAL_NUMBER_QUERY.search(normalize_text(prepared.original)))

    for num in prepared.required_numbers:
        unit = number_units.get(num)
        if num in content_raw_terms:
            # Avoid matching a Hijri/Gregorian calendar day inside a legal bibliography
            # when the user asked about a scalar quantity like "17 ans".
            if unit == "ans" and is_legal_reference_appendix(chunk):
                return False
            continue
        if not existential and unit is not None:
            _, passage_threshold_re = UNIT_PATTERNS[unit]
            if passage_threshold_re.search(content_norm):
                continue
        return False
    return True


def build_document_vocab(chunks: Sequence[Chunk]) -> dict[str, frozenset[str]]:
    """Build per-document stemmed vocabulary for parent-document topic alignment."""
    buckets: dict[str, set[str]] = {}
    for chunk in chunks:
        stems = buckets.setdefault(chunk.document_name, set())
        stems.update(stemmed_terms(chunk.content))
        stems.update(stemmed_terms(chunk.document_name.removesuffix(".pdf")))
    return {name: frozenset(stems) for name, stems in buckets.items()}


def idf_concept_coverage(
    concepts: frozenset[str],
    chunk: Chunk,
    lexical: LexicalRetriever,
    *,
    title_discount: float = 0.75,
) -> tuple[float, int, float]:
    """Compute IDF-weighted concept coverage across body and document title.

    Returns (weighted_coverage_ratio, matched_count, matched_idf_sum).
    """
    if not concepts:
        return 0.0, 0, 0.0
    body_stems = set(stemmed_terms(chunk.content))
    title_stems = set(stemmed_terms(chunk.document_name.removesuffix(".pdf")))
    body_has_monetary = has_monetary_evidence(chunk.content)
    body_has_file = has_file_evidence(chunk)

    total_idf = 0.0
    matched_idf = 0.0
    matched_count = 0
    for concept in concepts:
        weight = lexical.idf(concept)
        total_idf += weight
        if (
            concept in body_stems
            or (concept in MONETARY_CONCEPTS and body_has_monetary)
            or (concept in FILE_CONCEPTS and body_has_file)
        ):
            matched_idf += weight
            matched_count += 1
        elif concept in title_stems:
            matched_idf += weight * title_discount
            matched_count += 1
    return (matched_idf / total_idf if total_idf > 0 else 0.0), matched_count, matched_idf


def _heading_f1_for_text(
    concepts: frozenset[str],
    heading_text: str,
    lexical: LexicalRetriever,
) -> float:
    if not concepts or not heading_text:
        return 0.0
    sec_stems = content_stems(heading_text)
    if not sec_stems:
        return 0.0
    sec_norm = normalize_text(heading_text)
    sec_has_monetary = bool(MONETARY_CONTENT.search(sec_norm))

    query_idf = sum(lexical.idf(c) for c in concepts)
    sec_idf = sum(lexical.idf(s) for s in sec_stems)
    if query_idf <= 0 or sec_idf <= 0:
        return 0.0

    matched_query_idf = 0.0
    matched_sec_idf = 0.0
    for concept in concepts:
        if concept in sec_stems:
            w = lexical.idf(concept)
            matched_query_idf += w
            matched_sec_idf += w
        elif concept in MONETARY_CONCEPTS and sec_has_monetary:
            w = lexical.idf(concept)
            matched_query_idf += w
            matched_sec_idf += min(sec_idf, w)
    recall = matched_query_idf / query_idf
    precision = min(1.0, matched_sec_idf / sec_idf)
    if recall + precision <= 0:
        return 0.0
    return 2.0 * recall * precision / (recall + precision)


def _section_heading_f1(
    concepts: frozenset[str],
    chunk: Chunk,
    lexical: LexicalRetriever,
) -> float:
    """Compute best IDF-weighted F1 alignment across section heading and document+section hierarchy."""
    section_score = _heading_f1_for_text(concepts, chunk.section or "", lexical)
    title = chunk.document_name.removesuffix(".pdf")
    combined = f"{title} {chunk.section or ''}".strip()
    hierarchy_score = _heading_f1_for_text(concepts, combined, lexical)
    return max(section_score, hierarchy_score)


def _document_topic_coverage(
    topic_concepts: frozenset[str],
    doc_stems: frozenset[str],
    lexical: LexicalRetriever,
) -> tuple[float, int]:
    if not topic_concepts or not doc_stems:
        return 0.0, 0
    total_idf = 0.0
    matched_idf = 0.0
    matched = 0
    for concept in topic_concepts:
        weight = lexical.idf(concept)
        total_idf += weight
        if concept in doc_stems:
            matched_idf += weight
            matched += 1
    return (matched_idf / total_idf if total_idf > 0 else 0.0), matched


def passes_relevance_gate(
    prepared: PreparedQuery,
    chunk: Chunk,
    *,
    number_units: Mapping[str, str],
    dense_similarity: float,
    doc_max_dense: float,
    in_strict_lexical: bool,
    in_hint_eligible: bool,
    matched_idf: float,
    topic_coverage: float,
    topic_matched: int,
    doc_topic_coverage: float,
    minimum_similarity: float,
    corpus_size: int,
) -> bool:
    """General relevance and out-of-domain coherence filter (zero question hacks)."""
    if not _satisfies_numeric_constraints(prepared, chunk, number_units):
        return False
    if prepared.asks_monetary and not has_monetary_evidence(chunk.content):
        return False
    if prepared.asks_documents and not has_file_evidence(chunk):
        return False

    if in_strict_lexical or (in_hint_eligible and not prepared.is_cross_lingual):
        return True

    # For French and normalized Darija queries: require semantic relevance AND topic coherence
    # so out-of-domain queries sharing only generic verbs or monetary words ("prix", "tarif")
    # do not trigger confident false positives.
    if prepared.language in {"fr", "darija_ar", "darija_lat"}:
        if dense_similarity < minimum_similarity:
            # Short dossier bullet chunks often omit their document title from chunk text,
            # lowering standalone dense similarity even when their parent document is already
            # semantically relevant and topic-aligned.
            return (
                prepared.asks_documents
                and doc_max_dense >= minimum_similarity
                and topic_coverage >= 0.30
                and doc_topic_coverage >= 0.55
            )
        if corpus_size < 10 or not prepared.content_concepts:
            return True
        if topic_coverage >= 0.30 or topic_matched >= 2:
            return True
        if (
            prepared.asks_monetary
            and has_concrete_amount(chunk.content)
            and doc_topic_coverage >= 0.55
            and dense_similarity >= minimum_similarity + 0.02
        ):
            return True
        return dense_similarity >= min(0.92, minimum_similarity + 0.065) and topic_matched >= 1

    # Arabic (MSA) cross-lingual queries: dense semantic match OR distinctive bilingual hints.
    if dense_similarity >= minimum_similarity:
        return True
    return in_hint_eligible and matched_idf >= 2.0


def rerank_candidates(
    prepared: PreparedQuery,
    candidates: Sequence[Chunk],
    *,
    lexical: LexicalRetriever,
    doc_vocab: Mapping[str, frozenset[str]],
    dense_scores: Mapping[str, float],
    dense_ranks: Mapping[str, int],
    lexical_scores: Mapping[str, float],
    lexical_ranks: Mapping[str, int],
    strict_ids: set[str],
    hint_eligible_ids: set[str],
    minimum_similarity: float,
    corpus_size: int,
    top_k: int = 4,
) -> list[RankedCandidate]:
    """Combine RRF, dense similarity, BM25F, chunk & document IDF coverage, and informativeness."""
    if not candidates:
        return []
    max_bm25 = max((lexical_scores.get(c.chunk_id, 0.0) for c in candidates), default=0.0)
    lexical_trust = 1.0
    if prepared.language == "ar" and prepared.hint_coverage_ratio < 0.45:
        lexical_trust = 0.35

    number_units = _extract_number_units(prepared)
    # Exclude scalar threshold numbers (e.g. "70" in "70 ans") from OOV IDF penalty when
    # checking topic coherence, since threshold passages state the rule ("65 ans") not "70".
    scalar_nums = frozenset(number_units)
    base_concepts = prepared.content_concepts - scalar_nums
    topic_concepts = (
        base_concepts - MONETARY_CONCEPTS - FORMAT_CONCEPTS
        if prepared.asks_monetary
        else base_concepts - FORMAT_CONCEPTS
    ) or prepared.content_concepts

    asks_legal = bool(LEGAL_QUERY_CUE.search(normalize_text(prepared.original)))
    doc_max_dense_map: dict[str, float] = {}
    for chunk in candidates:
        sim_val = dense_scores.get(chunk.chunk_id, 0.0)
        if sim_val > doc_max_dense_map.get(chunk.document_name, 0.0):
            doc_max_dense_map[chunk.document_name] = sim_val

    ranked: list[RankedCandidate] = []
    seen: set[str] = set()
    for chunk in candidates:
        cid = chunk.chunk_id
        if cid in seen:
            continue
        seen.add(cid)

        sim = dense_scores.get(cid, 0.0)
        doc_max_dense = doc_max_dense_map.get(chunk.document_name, 0.0)
        bm25 = lexical_scores.get(cid, 0.0)
        cov, _, matched_idf = idf_concept_coverage(
            base_concepts or prepared.content_concepts, chunk, lexical
        )
        topic_cov, topic_matched, _ = idf_concept_coverage(topic_concepts, chunk, lexical)
        doc_topic_cov, _ = _document_topic_coverage(
            topic_concepts, doc_vocab.get(chunk.document_name, frozenset()), lexical
        )
        if not passes_relevance_gate(
            prepared,
            chunk,
            number_units=number_units,
            dense_similarity=sim,
            doc_max_dense=doc_max_dense,
            in_strict_lexical=cid in strict_ids,
            in_hint_eligible=cid in hint_eligible_ids,
            matched_idf=matched_idf,
            topic_coverage=topic_cov,
            topic_matched=topic_matched,
            doc_topic_coverage=doc_topic_cov,
            minimum_similarity=minimum_similarity,
            corpus_size=corpus_size,
        ):
            continue

        rrf = 0.0
        if cid in dense_ranks:
            rrf += 1.0 / (60 + dense_ranks[cid])
        if cid in lexical_ranks:
            rrf += lexical_trust / (60 + lexical_ranks[cid])
        rrf_norm = rrf / (2.0 / 61.0)

        bm25_norm = (bm25 / max_bm25) if max_bm25 > 0 else 0.0
        dense_norm = max(0.0, min(1.0, (sim - 0.70) / 0.25)) if sim > 0 else 0.0

        token_count = len(terms_for(chunk.content))
        fragment_penalty = 0.05 if token_count < 10 else 0.0
        legal_appendix_penalty = (
            0.20 if (not asks_legal and is_legal_reference_appendix(chunk)) else 0.0
        )
        monetary_bonus = (
            0.07 if prepared.asks_monetary and has_concrete_amount(chunk.content) else 0.0
        )
        section_bonus = 0.08 * lexical_trust * _section_heading_f1(
            topic_concepts, chunk, lexical
        )

        score = (
            0.36 * rrf_norm
            + 0.26 * dense_norm
            + 0.12 * lexical_trust * bm25_norm
            + 0.14 * lexical_trust * cov
            + 0.12 * lexical_trust * doc_topic_cov
            + monetary_bonus
            + section_bonus
            - fragment_penalty
            - legal_appendix_penalty
        )
        ranked.append(
            RankedCandidate(
                chunk=chunk,
                score=score,
                dense_similarity=sim,
                lexical_score=bm25,
                idf_coverage=cov,
            )
        )

    ranked.sort(
        key=lambda item: (
            -round(item.score, 6),
            lexical_ranks.get(item.chunk.chunk_id, len(candidates) + 1),
            item.chunk.chunk_id,
        )
    )
    return ranked[:top_k]
