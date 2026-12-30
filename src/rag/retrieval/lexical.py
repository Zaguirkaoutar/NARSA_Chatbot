"""Local lexical ranking for French documentary questions."""

import re
from collections import Counter
from collections.abc import Iterable
from math import log

from rag.chunking.models import Chunk

from .language import normalize_text

_STOP_WORD_TEXT = (
    "a au aux avec ce ces cet cette d de des dois du elle en est et il j je l la le les "
    "leur lui me mon ne nos notre nous on ou par pour qu que quel quelle quelles quels "
    "qui s se ses son sous sur tu un une vos votre vous combien comment faut peut "
    "puis dois faire savoir svp merci هل كم ما من في علي الي التي الذي عن او و"
)
STOP_WORDS = frozenset(_STOP_WORD_TEXT.split())
WORDS = re.compile(r"[^\W_]+", re.UNICODE)


def terms_for(text: str) -> list[str]:
    plain = normalize_text(text)
    return [
        word[:-1] if len(word) > 3 and word.endswith("s") else word
        for word in WORDS.findall(plain)
        if word not in STOP_WORDS
    ]


class LexicalRetriever:
    """Rank term matches with BM25 / BM25F in a read-only in-memory corpus."""

    def __init__(
        self,
        chunks: Iterable[Chunk],
        *,
        use_stemming: bool = False,
        title_weight: float = 0.0,
        b: float = 0.75,
        k1: float = 1.2,
    ) -> None:
        self._use_stemming = use_stemming
        self._title_weight = title_weight
        self._b = b
        self._k1 = k1
        self._entries: list[tuple[Chunk, Counter[str], Counter[str], int]] = []
        document_frequency: Counter[str] = Counter()
        for chunk in chunks:
            sources = chunk.metadata.get("sources", [])
            if sources and all(source["content_type"] == "heading" for source in sources):
                continue
            body_terms = self._tokenize(chunk.content)
            if not body_terms:
                continue
            body_freq = Counter(body_terms)
            title_freq: Counter[str] = Counter()
            if title_weight > 0:
                title_text = chunk.document_name.removesuffix(".pdf")
                title_freq = Counter(self._tokenize(title_text))
            self._entries.append((chunk, body_freq, title_freq, len(body_terms)))
            document_frequency.update(body_freq.keys() | title_freq.keys())
        self._size = len(self._entries)
        self._average_length = (
            sum(length for _, _, _, length in self._entries) / max(1, self._size)
        )
        self._weights = {
            term: log(1 + (self._size - count + 0.5) / (count + 0.5))
            for term, count in document_frequency.items()
        }
        self._default_idf = log(1 + (self._size + 0.5) / 0.5)

    def _tokenize(self, text: str) -> list[str]:
        if not self._use_stemming:
            return terms_for(text)
        from .query import stem_french

        return [stem_french(term) for term in terms_for(text)]

    @property
    def default_idf(self) -> float:
        return self._default_idf

    def idf(self, term: str) -> float:
        return self._weights.get(term, self._default_idf)

    def has_term(self, term: str) -> bool:
        return term in self._weights

    def search_scored(
        self,
        query: str,
        *,
        top_k: int = 4,
        minimum_coverage: float = 1.0,
        allowed_ids: set[str] | frozenset[str] | None = None,
    ) -> list[tuple[Chunk, float]]:
        """Rank passages with BM25F scores meeting a minimum query term coverage."""
        if top_k < 1:
            raise ValueError("top_k must be positive.")
        if not 0 < minimum_coverage <= 1:
            raise ValueError("minimum_coverage must be in (0, 1].")
        terms = set(self._tokenize(query))
        if len(terms) < 2:
            return []
        matches: list[tuple[float, Chunk]] = []
        for chunk, body_freq, title_freq, length in self._entries:
            if allowed_ids is not None and chunk.chunk_id not in allowed_ids:
                continue
            combined_keys = body_freq.keys() | title_freq.keys()
            matched = terms & combined_keys
            if len(matched) / len(terms) < minimum_coverage:
                continue
            denominator = self._k1 * ((1.0 - self._b) + self._b * length / self._average_length)
            score = 0.0
            for term in sorted(matched):
                body_tf = body_freq.get(term, 0)
                # Use document title only as fallback context when the term is absent from body,
                # avoiding double-counting headings already repeated inside chunk content.
                weighted_tf = (
                    float(body_tf) if body_tf > 0 else self._title_weight * title_freq.get(term, 0)
                )
                score += (
                    self._weights[term] * weighted_tf * (self._k1 + 1.0) / (weighted_tf + denominator)
                )
            matches.append((score, chunk))
        matches.sort(key=lambda match: (-match[0], match[1].chunk_id))
        return [(chunk, score) for score, chunk in matches[:top_k]]

    def search(
        self, query: str, *, top_k: int = 4, minimum_coverage: float = 1.0,
    ) -> list[Chunk]:
        """Rank passages meeting a minimum query term coverage."""
        return [
            chunk
            for chunk, _ in self.search_scored(
                query, top_k=top_k, minimum_coverage=minimum_coverage
            )
        ]
