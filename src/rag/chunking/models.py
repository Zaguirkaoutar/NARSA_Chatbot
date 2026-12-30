"""Passage and source-reference contracts for downstream RAG stages."""

from dataclasses import dataclass
from typing import TypedDict


class BlockSource(TypedDict):
    block_id: str
    block_index: int
    page_start: int
    page_end: int
    content_type: str
    metadata: dict[str, object]


class ChunkMetadata(TypedDict, total=False):
    sources: list[BlockSource]
    oversized: bool
    overlap_chars: int
    table_row_range: tuple[int, int]
    table_header_role: str
    token_count: int
    token_oversized: bool
    document_title: str
    section_path: list[str]
    chunk_type: str
    parent_id: str
    chunk_size_limit: int


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    document_id: str
    document_name: str
    page_start: int
    page_end: int
    section: str | None
    content: str
    block_ids: tuple[str, ...]
    metadata: ChunkMetadata
