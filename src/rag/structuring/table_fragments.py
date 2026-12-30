"""Preserve evidence of possible table continuations across pages."""

from itertools import pairwise

from rag.models import PdfBlock
from rag.rules.layout import TABLE_COLUMN_TOLERANCE


def link_table_fragments(blocks: list[PdfBlock]) -> None:
    """Record possible continuation without merging page-local rows or headers."""
    for previous, current in pairwise(blocks):
        if (
            current.page_debut != previous.page_fin + 1
            or previous.metadata.get("status") != "ruled"
            or current.metadata.get("status") != "ruled"
            or previous.metadata["header_candidate"] != current.metadata["header_candidate"]
            or not any(current.metadata["header_candidate"])
        ):
            continue
        left = previous.metadata["column_edges"]
        right = current.metadata["column_edges"]
        if len(left) == len(right) and all(abs(a - b) <= TABLE_COLUMN_TOLERANCE for a, b in zip(left, right)):
            previous.metadata["possible_continuation_on"] = current.page_debut
            current.metadata["possible_continuation_from"] = previous.page_fin
