"""Compatibility imports for document structure parsing."""

from rag.parsing.structure import (
    BULLET,
    CELL,
    NUMBER,
    Segment,
    detect_structure,
    grid_row,
    table_segment,
)

__all__ = [
    "BULLET", "CELL", "NUMBER", "Segment", "detect_structure", "grid_row", "table_segment",
]
