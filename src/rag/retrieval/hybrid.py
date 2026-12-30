"""Fuse dense semantic and BM25F lexical search with deterministic multi-signal reranking."""

from rag.chunking import Chunk
from rag.config.settings import MINIMUM_COSINE
from rag.embeddings import EmbeddingEncoder
from rag.vectorstore.chroma_store import ChromaStore

from .language import ARABIC, normalize_text
from .lexical import STOP_WORDS, WORDS, LexicalRetriever, terms_for
from .procedures import (
    exact_procedure_passages,
    has_location_evidence,
    location_kind,
    structured_question_evidence,
)
from .query import EXTRA_FRENCH_FILLERS, prepare_query
from .reranker import build_document_vocab, rerank_candidates

VENUE_QUERY_TERMS = frozenset([
    "demande", "dossier", "deposer", "depot", "adresse", "exact", "exacte",
    "rendre", "permi", "conduire",
])
LEXICAL_STOP_WORDS = STOP_WORDS | EXTRA_FRENCH_FILLERS


def _clean_lexical_query(text: str) -> str:
    """Strip conversational fillers before BM25F without double-stemming tokens."""
    tokens = [word for word in WORDS.findall(normalize_text(text)) if word not in LEXICAL_STOP_WORDS]
    return " ".join(tokens) if len(tokens) >= 2 else text


class HybridRetriever:
    def __init__(
        self, store: ChromaStore, encoder: EmbeddingEncoder, *,
        minimum_similarity: float = MINIMUM_COSINE,
    ) -> None:
        if store.settings != encoder.settings:
            raise ValueError("Encoder settings must match the collection.")
        if not 0 <= minimum_similarity <= 1:
            raise ValueError("minimum_similarity must be between 0 and 1.")
        self.store = store
        self.encoder = encoder
        self.minimum_similarity = minimum_similarity

    def _encode_query(self, query: str, canonical: str, *, is_darija: bool) -> list[float] | None:
        target = canonical if (is_darija and canonical.strip()) else query
        try:
            lengths = self.encoder.token_lengths([target], role="query")
        except KeyError:
            target = query
            lengths = self.encoder.token_lengths([target], role="query")
        if lengths[0] > self.encoder.settings.max_tokens:
            return None
        vector, = self.encoder.encode([target], role="query")
        return vector

    def search(self, query: str, *, top_k: int = 4) -> list[Chunk]:
        if top_k < 1:
            raise ValueError("top_k must be positive.")
        terms = set(terms_for(query))
        if len(terms) < 2:
            return []

        prepared = prepare_query(query)
        vector = self._encode_query(query, prepared.canonical_query, is_darija=prepared.is_darija)
        if vector is None:
            return []

        full_corpus = self.store.chunks()
        exact = exact_procedure_passages(query, full_corpus)
        if exact is not None:
            return exact[:top_k]

        location = location_kind(prepared.canonical_query if prepared.is_darija else query)
        corpus = full_corpus
        if location:
            corpus = [c for c in corpus if has_location_evidence(location, c.content)]
        if structured_question_evidence(query, "") is not None:
            corpus = [c for c in corpus if structured_question_evidence(query, c.content)]
        allowed = {chunk.chunk_id for chunk in corpus}
        if not allowed:
            return []

        # Full-corpus BM25F tuned for bounded RAG chunks (b=0.35 length norm, k1=0.6 TF saturation)
        # so repeating a low-IDF term cannot outweigh matching distinct high-IDF concepts.
        lexical = LexicalRetriever(
            full_corpus, use_stemming=True, title_weight=0.35, b=0.35, k1=0.6
        )
        candidates = max(32, top_k * 8)

        raw_lexical_query = prepared.canonical_query if prepared.is_darija else query
        lexical_query = _clean_lexical_query(raw_lexical_query)
        hints = prepared.hints
        clean_hints = _clean_lexical_query(hints) if hints else ""
        hinted_terms = set(terms_for(hints))

        strict_scored = lexical.search_scored(
            lexical_query, top_k=top_k, minimum_coverage=1.0, allowed_ids=allowed
        )
        strict_hints_scored = (
            lexical.search_scored(
                clean_hints, top_k=top_k, minimum_coverage=1.0, allowed_ids=allowed
            )
            if clean_hints and (not ARABIC.search(query) or prepared.hint_coverage_ratio >= 0.45)
            else []
        )
        partial_scored = lexical.search_scored(
            lexical_query, top_k=candidates, minimum_coverage=0.2, allowed_ids=allowed
        )
        hinted_scored = (
            lexical.search_scored(
                clean_hints, top_k=candidates, minimum_coverage=0.2, allowed_ids=allowed
            )
            if clean_hints
            else []
        )

        similar: list[tuple[Chunk, float]] = []
        for chunk, distance in self.store.search(vector, candidates):
            sources = chunk.metadata.get("sources", [])
            if chunk.chunk_id in allowed and (
                not sources or any(source["content_type"] != "heading" for source in sources)
            ):
                similar.append((chunk, distance))

        strict_ids = {chunk.chunk_id for chunk, _ in strict_scored}
        hint_eligible_ids: set[str] = set()
        if hints and not prepared.is_cross_lingual:
            hint_eligible_ids.update(chunk.chunk_id for chunk, _ in strict_hints_scored)
        elif prepared.language == "ar" and len(hinted_terms) >= 2:
            for chunk, _ in hinted_scored:
                coverage = hinted_terms & set(terms_for(chunk.content + " " + chunk.document_name))
                if 3 * len(coverage) >= 2 * len(hinted_terms):
                    hint_eligible_ids.add(chunk.chunk_id)

        extra_deposit: list[tuple[Chunk, float]] = []
        if location == "deposit":
            topic = (hinted_terms or set(terms_for(lexical_query))) - VENUE_QUERY_TERMS
            if topic:
                seen_lex = {c.chunk_id for c, _ in hinted_scored + partial_scored}
                for chunk in corpus:
                    context = set(terms_for(chunk.document_name + " " + chunk.content))
                    if 2 * len(topic & context) >= len(topic):
                        hint_eligible_ids.add(chunk.chunk_id)
                        if chunk.chunk_id not in seen_lex:
                            extra_deposit.append((chunk, 0.0))

        lexical_scores: dict[str, float] = {}
        lexical_order: list[Chunk] = []
        seen_ids: set[str] = set()
        for chunk, score in (
            strict_scored + strict_hints_scored + hinted_scored + partial_scored + extra_deposit
        ):
            lexical_scores[chunk.chunk_id] = max(lexical_scores.get(chunk.chunk_id, 0.0), score)
            if chunk.chunk_id not in seen_ids:
                seen_ids.add(chunk.chunk_id)
                lexical_order.append(chunk)

        lexical_ranks = {chunk.chunk_id: rank for rank, chunk in enumerate(lexical_order, 1)}
        dense_scores = {chunk.chunk_id: 1.0 - distance for chunk, distance in similar}
        dense_ranks = {chunk.chunk_id: rank for rank, (chunk, _) in enumerate(similar, 1)}

        doc_vocab = build_document_vocab(full_corpus)
        pool = list({c.chunk_id: c for c in lexical_order + [c for c, _ in similar]}.values())
        ranked = rerank_candidates(
            prepared,
            pool,
            lexical=lexical,
            doc_vocab=doc_vocab,
            dense_scores=dense_scores,
            dense_ranks=dense_ranks,
            lexical_scores=lexical_scores,
            lexical_ranks=lexical_ranks,
            strict_ids=strict_ids,
            hint_eligible_ids=hint_eligible_ids,
            minimum_similarity=self.minimum_similarity,
            corpus_size=len(full_corpus),
            top_k=top_k,
        )
        return [item.chunk for item in ranked]
