"""Use the same versioned text encoder for documents and queries."""

from collections.abc import Sequence
from functools import cached_property
from math import isfinite
from typing import Literal

from rag.config.settings import EmbeddingSettings

Role = Literal["passage", "query"]

_DEFAULT_SETTINGS = EmbeddingSettings()


class EmbeddingEncoder:
    """Measure input lengths and reject truncation before producing vectors."""

    def __init__(self, settings: EmbeddingSettings = _DEFAULT_SETTINGS) -> None:
        if settings.max_tokens < 1 or settings.dimension < 1:
            raise ValueError("Embedding token limit and dimension must be positive.")
        self.settings = settings

    @cached_property
    def _tokenizer(self):
        from transformers import AutoTokenizer

        return AutoTokenizer.from_pretrained(
            self.settings.model_name, revision=self.settings.revision
        )

    @cached_property
    def _model(self):
        from sentence_transformers import SentenceTransformer

        return SentenceTransformer(
            self.settings.model_name, revision=self.settings.revision
        )

    def _prepare(self, texts: Sequence[str], role: Role) -> list[str]:
        prefix = self.settings.query_prefix if role == "query" else self.settings.passage_prefix
        return [prefix + text for text in texts]

    def token_lengths(self, texts: Sequence[str], *, role: Role = "passage") -> list[int]:
        """Count tokens including special tokens, without truncation."""
        if not texts:
            return []
        encoded = self._tokenizer(
            self._prepare(texts, role), add_special_tokens=True, truncation=False, padding=False
        )
        return [len(ids) for ids in encoded["input_ids"]]

    def encode(self, texts: Sequence[str], *, role: Role = "passage") -> list[list[float]]:
        """Encode a complete batch of nonempty passages or questions."""
        if not texts:
            return []
        if any(not text.strip() for text in texts):
            raise ValueError("Cannot encode blank text.")
        lengths = self.token_lengths(texts, role=role)
        limit = self.settings.max_tokens
        oversized = [f"{i} ({length})" for i, length in enumerate(lengths) if length > limit]
        if oversized:
            raise ValueError(f"Token limit {limit} exceeded at batch indices: {', '.join(oversized)}")

        model = self._model
        if model.max_seq_length < limit:
            raise ValueError("Configured token limit exceeds the loaded model's capacity.")
        vectors = model.encode(
            self._prepare(texts, role), normalize_embeddings=self.settings.normalize,
            show_progress_bar=False,
        ).tolist()
        if len(vectors) != len(texts) or any(
            len(vector) != self.settings.dimension or not all(map(isfinite, vector))
            for vector in vectors
        ):
            raise ValueError("Encoder returned invalid vectors.")
        return vectors
