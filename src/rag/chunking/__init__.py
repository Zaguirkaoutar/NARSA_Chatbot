"""Convert parsed document blocks to passages for retrieval."""

from .chunker import DEFAULT_PROFILE, ChunkingProfile, chunk_blocks
from .models import Chunk

__all__ = ["DEFAULT_PROFILE", "Chunk", "ChunkingProfile", "chunk_blocks"]
