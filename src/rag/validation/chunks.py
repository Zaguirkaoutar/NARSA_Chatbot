"""Check chunk configuration and output provenance."""

from collections.abc import Iterable
from typing import TYPE_CHECKING

from rag.models import PdfBlock

if TYPE_CHECKING:
    from rag.chunking.models import Chunk


def validate_chunk_input(
    blocks: Iterable[PdfBlock], chunk_size: int, overlap: int,
) -> list[tuple[int, PdfBlock]]:
    """Validate settings and return nonempty blocks with original indices."""
    if chunk_size < 1 or not 0 <= overlap < chunk_size:
        raise ValueError("Expected chunk_size > 0 and 0 <= overlap < chunk_size.")
    indexed = [(index, block) for index, block in enumerate(blocks) if block.texte.strip()]
    if indexed:
        name = indexed[0][1].document
        if any(block.document != name for _, block in indexed):
            raise ValueError("chunk_blocks expects blocks from a single document.")
        if any(not 1 <= block.page_debut <= block.page_fin for _, block in indexed):
            raise ValueError("Invalid source page range.")
    return indexed


def validate_chunks(chunks: Iterable["Chunk"], chunk_size: int) -> None:
    """Require source references, coherent page ranges and explicit size exceptions."""
    for chunk in chunks:
        sources = chunk.metadata.get("sources", [])
        if not chunk.content.strip() or not sources:
            raise ValueError("Chunk requires content and source references.")
        if (
            chunk.block_ids != tuple(source["block_id"] for source in sources)
            or chunk.page_start != min(source["page_start"] for source in sources)
            or chunk.page_end != max(source["page_end"] for source in sources)
        ):
            raise ValueError("Chunk provenance does not match its source blocks.")
        limit = chunk.metadata.get("chunk_size_limit", chunk_size)
        if chunk.metadata.get("oversized", False) != (len(chunk.content) > limit):
            raise ValueError("Chunk size does not match its oversized flag.")
