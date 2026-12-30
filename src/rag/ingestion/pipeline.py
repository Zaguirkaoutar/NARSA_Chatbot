"""Compose generic PDF reading, OCR and block validation."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from rag.models import PdfBlock
from rag.structuring.blocks import build_blocks
from rag.structuring.table_fragments import link_table_fragments
from rag.validation.documents import validate_document

from .geometry import detect_ruled_pages
from .pdf_extractor import PdfExtractionError, extract_pages

Ocr = Callable[[Path, int], str]


@dataclass
class PdfExtraction:
    pages: list[str]
    blocks: list[PdfBlock]
    issues: list[str]


def inspect_pdf(
    path: Path, *, ocr: Ocr | None = None, use_extensions: bool = True
) -> PdfExtraction:
    """Read a PDF and report issues alongside its recoverable blocks.

    The historical use_extensions argument is accepted for compatibility.
    """
    pages, layouts, issues = extract_pages(path)
    recovered = set()
    for index, page in enumerate(pages):
        if page.strip():
            continue
        if ocr is not None:
            layouts[index] = ocr(path, index + 1)
            if layouts[index].strip():
                recovered.add(index + 1)
                continue
        issues.append(f"Page {index + 1} : aucun texte extractible.")
    if not any(page.strip() for page in layouts):
        raise PdfExtractionError(f"{path} : aucun texte exploitable, OCR requis.")

    structured, geometry_issues = detect_ruled_pages(path, pages)
    issues.extend(geometry_issues)
    blocks = build_blocks(path.name, layouts, structured=structured)
    link_table_fragments(blocks)
    issues.extend(validate_document(path, layouts, blocks, len(pages)))
    for block in blocks:
        if recovered.intersection(range(block.page_debut, block.page_fin + 1)):
            block.metadata["ocr"] = True
    return PdfExtraction(pages, blocks, list(dict.fromkeys(issues)))
