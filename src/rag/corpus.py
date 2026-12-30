"""Read approved PDFs and prepare deterministic chunks for either retrieval path."""

import warnings
from pathlib import Path

from rag.chunking import Chunk, chunk_blocks
from rag.embeddings import EmbeddingEncoder
from rag.ingestion.pdf_extractor import PdfExtractionError
from rag.ingestion.pipeline import inspect_pdf

CORPUS = Path("data/raw")


def read_corpus(
    root: Path, files: list[Path], *, encoder: EmbeddingEncoder | None = None,
) -> list[Chunk]:
    """Exclude unreadable or ambiguous documents and report the reason."""
    chunks = []
    for path in files:
        try:
            document = inspect_pdf(path)
        except PdfExtractionError as exc:
            if encoder is not None:
                raise
            warnings.warn(str(exc), stacklevel=2)
            continue
        if document.issues:
            message = f"{path.name} : {' | '.join(document.issues)}"
            if encoder is not None:
                raise PdfExtractionError(message)
            warnings.warn(message, stacklevel=2)
            continue
        budget = {}
        if encoder is not None:
            budget = {
                "count_tokens": lambda text: encoder.token_lengths([text])[0],
                "max_tokens": encoder.settings.max_tokens,
            }
        chunks.extend(chunk_blocks(
            document.blocks,
            document_id=path.relative_to(root).as_posix(),
            include_document_title=True,
            **budget,
        ))
    return chunks
