"""Store precomputed vectors and losslessly serialize documentary metadata."""

import json
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path

from rag.chunking import Chunk
from rag.config.settings import EmbeddingSettings

COLLECTION = "narsa-passages"


def _chunk(chunk_id: str, content: str, metadata: dict) -> Chunk:
    details = json.loads(metadata["details"])
    extra = details["metadata"]
    if "table_row_range" in extra:
        extra["table_row_range"] = tuple(extra["table_row_range"])
    return Chunk(
        chunk_id, metadata["document_id"], metadata["document_name"],
        metadata["page_start"], metadata["page_end"], metadata.get("section"),
        content, tuple(details["block_ids"]), extra,
    )


class ChromaStore:
    """Use explicit vectors and one compatible encoder configuration per collection."""

    def __init__(self, directory: Path, settings: EmbeddingSettings, *, create: bool = False):
        import chromadb
        from chromadb.config import Settings

        if not create and not (directory / "chroma.sqlite3").is_file():
            raise ValueError(f"No ChromaDB index at {directory}.")
        client = chromadb.PersistentClient(
            path=str(directory.resolve()), settings=Settings(anonymized_telemetry=False)
        )
        profile = json.dumps(asdict(settings), sort_keys=True)
        if create:
            self._collection = client.get_or_create_collection(
                COLLECTION, embedding_function=None,
                configuration={"hnsw": {"space": "cosine"}},
                metadata={"encoder": profile, "schema": 1},
            )
        else:
            self._collection = client.get_collection(COLLECTION, embedding_function=None)
        if self._collection.metadata != {"encoder": profile, "schema": 1}:
            raise ValueError("The ChromaDB encoder configuration or schema is incompatible.")
        self.settings = settings

    def upsert(self, chunks: Sequence[Chunk], vectors: list[list[float]]) -> None:
        if len(chunks) != len(vectors):
            raise ValueError("Each chunk requires one vector.")
        if not chunks:
            return
        rows = []
        for chunk in chunks:
            metadata = {
                "document_id": chunk.document_id, "document_name": chunk.document_name,
                "page_start": chunk.page_start, "page_end": chunk.page_end,
                "details": json.dumps(
                    {"block_ids": chunk.block_ids, "metadata": chunk.metadata},
                    ensure_ascii=False,
                ),
            }
            if chunk.section is not None:
                metadata["section"] = chunk.section
            rows.append(metadata)
        self._collection.upsert(
            ids=[c.chunk_id for c in chunks], documents=[c.content for c in chunks],
            embeddings=vectors, metadatas=rows,
        )

    def chunks(self) -> list[Chunk]:
        batch = self._collection.get(include=["documents", "metadatas"])
        return [_chunk(*row) for row in zip(batch["ids"], batch["documents"], batch["metadatas"])]

    def search(self, vector: list[float], top_k: int) -> list[tuple[Chunk, float]]:
        count = self._collection.count()
        if not count:
            return []
        batch = self._collection.query(
            query_embeddings=[vector], n_results=min(count, top_k),
            include=["documents", "metadatas", "distances"],
        )
        return [
            (_chunk(chunk_id, text, data), distance)
            for chunk_id, text, data, distance in zip(
                batch["ids"][0], batch["documents"][0], batch["metadatas"][0],
                batch["distances"][0],
            )
        ]
