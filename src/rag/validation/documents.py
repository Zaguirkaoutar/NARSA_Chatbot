"""Validate assembled document blocks and report uncertain structures."""

from collections import Counter
from pathlib import Path

from rag.ingestion.normalization import BULLET_MARKERS
from rag.ingestion.pdf_extractor import PdfExtractionError
from rag.models import PdfBlock


def text_inventory(text: str) -> Counter[str]:
    """Check character coverage independently of reading order and spacing."""
    return Counter("".join(text.translate(BULLET_MARKERS).split()))


def validate_document(
    path: Path, layouts: list[str], blocks: list[PdfBlock], page_count: int,
) -> list[str]:
    """Check page ranges and character coverage and return layout diagnostics."""
    issues: list[str] = []
    source = text_inventory("".join(layouts))
    extracted = text_inventory("".join(
        "".join(c["text"] or "" for c in b.metadata["cells"])
        if b.metadata.get("status") == "ruled" else b.texte
        for b in blocks
    ))
    if source != extracted:
        issues.append("Les blocs ne couvrent pas intégralement le texte de la disposition.")
    for block in blocks:
        if not 1 <= block.page_debut <= block.page_fin <= page_count or not block.texte:
            raise PdfExtractionError(f"{path} : bloc invalide.")
        if block.type_contenu == "table" and block.metadata.get("status") == "uncertain":
            issues.append(f"Page {block.page_debut} : tableau à vérifier.")
        if block.type_contenu == "layout_region":
            issues.append(f"Page {block.page_debut} : ordre de lecture des colonnes à vérifier.")
    return issues
