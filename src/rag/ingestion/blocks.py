"""Compatibility imports for page-aware block assembly."""

import warnings
from pathlib import Path

from rag.models import PdfBlock
from rag.structuring.blocks import build_blocks

from .pipeline import inspect_pdf

__all__ = ["build_blocks", "extract_blocks"]


def extract_blocks(pdf_path: Path) -> list[PdfBlock]:
    """Compatibility entry point for the configured extraction pipeline."""
    result = inspect_pdf(pdf_path)
    for issue in result.issues:
        warnings.warn(f"{pdf_path.name} : {issue}", stacklevel=2)
    return result.blocks
