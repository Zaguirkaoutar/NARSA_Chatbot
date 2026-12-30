"""Explicit local command to encode and index the approved PDF corpus."""

import argparse
import json
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path

from rag.chunking import Chunk
from rag.config.settings import MULTILINGUAL_E5
from rag.corpus import CORPUS, read_corpus
from rag.embeddings import EmbeddingEncoder

from .chroma_store import ChromaStore


def index_chunks(chunks: Sequence[Chunk], encoder: EmbeddingEncoder, store: ChromaStore) -> int:
    """Write a validated batch and refuse to mix editions of a changed PDF."""
    if encoder.settings != store.settings:
        raise ValueError("Encoder settings must match the collection.")
    ids = {chunk.chunk_id for chunk in chunks}
    if len(ids) != len(chunks):
        raise ValueError("Duplicate chunk IDs in the input batch.")
    documents = {chunk.document_id for chunk in chunks}
    existing = {chunk.chunk_id: chunk for chunk in store.chunks()}
    if any(c.document_id in documents and c.chunk_id not in ids for c in existing.values()):
        raise ValueError("A PDF changed. Build the new edition in a fresh index directory.")
    pending = [
        chunk for chunk in chunks
        if chunk.chunk_id not in existing or (
            json.dumps(asdict(existing[chunk.chunk_id]), sort_keys=True)
            != json.dumps(asdict(chunk), sort_keys=True)
        )
    ]
    if pending:
        vectors = encoder.encode([chunk.content for chunk in pending])
        store.upsert(pending, vectors)
    return len(chunks)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--corpus", default=CORPUS, type=Path)
    args = parser.parse_args()
    encoder = EmbeddingEncoder(MULTILINGUAL_E5)
    chunks = read_corpus(args.corpus, sorted(args.corpus.rglob("*.pdf")), encoder=encoder)
    if not chunks:
        parser.error("Aucun passage exploitable.")
    store = ChromaStore(args.output_dir, encoder.settings, create=True)
    print(f"{index_chunks(chunks, encoder, store)} passages vérifiés dans l’index.")


if __name__ == "__main__":
    main()
