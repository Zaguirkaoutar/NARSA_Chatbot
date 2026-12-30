"""Normalisation des lignes extraites des PDF."""

BULLET_MARKERS = str.maketrans({"\uf0b7": "•", "\x7f": "•"})


def normalize_pdf_line(line: str) -> str:
    """Uniformise les puces et les espaces d'une ligne de document."""
    return " ".join(line.translate(BULLET_MARKERS).split())


def line_separator(text: str, next_line: str) -> str:
    """Préserve la séparation des puces et les mots composés coupés."""
    if next_line.startswith("•"):
        return "\n"
    if text.endswith("-") and next_line[0].islower():
        return ""
    return " "
