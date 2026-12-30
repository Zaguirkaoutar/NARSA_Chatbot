"""Document metadata shared by ingestion components."""

from dataclasses import dataclass, field


@dataclass
class PdfBlock:
    document: str
    page_debut: int
    page_fin: int
    texte: str
    section: str | None = None

    type_contenu: str = "paragraph"
    metadata: dict = field(default_factory=dict)

    @property
    def document_source(self) -> str:
        """Canonical source name, with the legacy document field retained."""
        return self.document
