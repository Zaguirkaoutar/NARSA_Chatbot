"""Conservative structure detection from fixed-width PDF layout."""

import re
from collections.abc import Iterator
from dataclasses import dataclass

from rag.ingestion.normalization import normalize_pdf_line
from rag.rules.layout import TEXT_COLUMN_TOLERANCE

NUMBER = re.compile(r"^(?:\d+[.)]|\(\d+\))\s+")
BULLET = re.compile(r"^[•◦▪‣–-]\s+")
CELL = re.compile(r"\S(?:.*?\S)?(?= {3,}|$)")


@dataclass
class Segment:
    kind: str
    text: str
    metadata: dict | None = None


def grid_row(line: str) -> list[re.Match[str]]:
    if NUMBER.match(line.strip()) or BULLET.match(normalize_pdf_line(line)):
        return []
    return list(CELL.finditer(line.rstrip()))


def table_segment(lines: list[str]) -> Segment:
    cells = [grid_row(line) for line in lines]
    first = cells[0]
    rectangular = len(cells) > 1 and all(len(row) == len(first) for row in cells)
    aligned = rectangular and all(
        all(abs(a.start() - b.start()) <= TEXT_COLUMN_TOLERANCE or abs(a.end() - b.end()) <= TEXT_COLUMN_TOLERANCE
            for a, b in zip(first, row))
        for row in cells[1:]
    )
    metadata = {"status": "aligned" if aligned else "uncertain"}
    if aligned:
        metadata["rows"] = [[cell.group() for cell in row] for row in cells]
        # Positional columns are preserved even if the header role is ambiguous.
        header = metadata["rows"][0]
        if any(
            not re.search(r"\d", title)
            and any(re.search(r"\d", row[col]) for row in metadata["rows"][1:])
            for col, title in enumerate(header)
        ):
            metadata["headers"] = header
        else:
            metadata["header_status"] = "uncertain"
            return Segment("layout_region", "\n".join(lines), metadata)
    return Segment("table", "\n".join(lines), metadata)


def detect_structure(text: str) -> Iterator[Segment]:
    """Recognize visually separated headings, list markers and aligned columns."""
    lines = text.splitlines()
    index = 0
    while index < len(lines):
        original = lines[index]
        line = normalize_pdf_line(original)
        if len(grid_row(original)) > 1:
            end = index + 1
            while end < len(lines) and len(grid_row(lines[end])) > 1:
                end += 1
            yield table_segment(lines[index:end])
            index = end
            continue
        before_gap = index == 0 or not lines[index - 1].strip()
        after_gap = index + 1 == len(lines) or not lines[index + 1].strip()
        next_line = (
            normalize_pdf_line(lines[index + 1]) if index + 1 < len(lines) else ""
        )
        if not line:
            kind = "gap"
        elif NUMBER.match(line):
            kind = "numbered_item"
        elif BULLET.match(line):
            kind = "bullet_item"
        elif (
            line[0].isupper()
            and len(line.split()) <= 10
            and not line.endswith((".", ";", ",", "-"))
            and len(lines) > 1
            and (
                (before_gap and (after_gap or NUMBER.match(next_line) or BULLET.match(next_line)))
                or (index + 1 == len(lines) and len(line.split()) <= 4)
            )
        ):
            kind = "heading"
        else:
            kind = "text"
        yield Segment(kind, line)
        index += 1
