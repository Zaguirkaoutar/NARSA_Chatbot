"""Read the original text of a PDF page by page."""

from collections import Counter
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import PyPdfError


class PdfExtractionError(ValueError):
    """A document could not be opened or yielded no usable text."""


def extract_pdf(pdf_path: Path) -> str:
    """Lit un PDF et renvoie tout son texte."""
    return "\n".join(read_pages(pdf_path))


def read_pages(pdf_path: Path) -> list[str]:
    """Return one text entry per page, including empty pages."""
    return extract_pages(pdf_path, layout=False)[0]


def extract_pages(
    pdf_path: Path, *, layout: bool = True
) -> tuple[list[str], list[str], list[str]]:
    """Return original text, layout text and page-level extraction diagnostics."""
    originals, layouts, issues = [], [], []
    try:
        for number, page in enumerate(PdfReader(pdf_path).pages, 1):
            text = page.extract_text() or ""
            originals.append(text)
            arranged = text
            if layout and text.strip():
                arranged = page.extract_text(extraction_mode="layout") or ""
                if Counter("".join(text.split())) != Counter("".join(arranged.split())):
                    issues.append(f"Page {number} : disposition incomplète ou divergente.")
                    arranged = text
            layouts.append(arranged)
    except (OSError, PyPdfError) as exc:
        raise PdfExtractionError(f"Impossible de lire {pdf_path} : {exc}") from exc
    return originals, layouts, issues
