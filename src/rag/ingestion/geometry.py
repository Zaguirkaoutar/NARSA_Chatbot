"""Recover ruled table cells and surrounding text in page order."""

from pathlib import Path

import pdfplumber
from pdfplumber.page import Page
from pdfplumber.table import Table

from rag.parsing.structure import Segment, detect_structure
from rag.structuring.table_fragments import link_table_fragments
from rag.validation.documents import text_inventory

__all__ = ["detect_ruled_pages", "link_table_fragments", "text_inventory"]


def _table_segment(table: Table) -> Segment:
    rows = table.extract()
    columns = sorted({x for left, _, right, _ in table.cells for x in (left, right)})
    boundaries = sorted({y for _, top, _, bottom in table.cells for y in (top, bottom)})
    cells = []
    for row, content in zip(table.rows, rows):
        for bbox, value in zip(row.cells, content):
            if bbox is None:
                continue
            left, top, right, bottom = bbox
            cells.append({
                "row": boundaries.index(top),
                "column": columns.index(left),
                "rowspan": boundaries.index(bottom) - boundaries.index(top),
                "colspan": columns.index(right) - columns.index(left),
                "text": value,
            })
    # Keep values and the original line breaks inside each cell in metadata.
    text = "\n".join(" | ".join(" ".join((cell or "").split()) for cell in row)
                     for row in rows)
    # A visual grid establishes cell boundaries, but not the semantic role of row 0.
    return Segment("table", text, {
        "status": "ruled",
        "rows": rows,
        "cells": cells,
        "column_edges": columns,
        "header_candidate": rows[0],
        "bbox": table.bbox,
    })


def _segments_with_tables(page: Page) -> list[Segment] | None:
    tables = sorted(page.find_tables(), key=lambda table: table.bbox[1])
    if not tables:
        return None

    left, top, right, bottom = page.bbox
    segments = []
    for table in tables:
        _, start, _, end = table.bbox
        if start < top or end > bottom:
            raise ValueError("Tables superposées ou hors des limites de la page.")
        if start > top:
            segments.extend(_text_region(page, (left, top, right, start)))
        segments.append(_table_segment(table))
        top = end
    if top < bottom:
        segments.extend(_text_region(page, (left, top, right, bottom)))
    return segments


def _text_region(page: Page, bbox: tuple[float, float, float, float]) -> list[Segment]:
    lines = page.within_bbox(bbox).extract_text_lines(return_chars=False)
    text = [""]
    previous = None
    for line in lines:
        if previous is not None and line["top"] - previous["bottom"] > (
            previous["bottom"] - previous["top"]
        ) / 2:
            text.append("")
        text.append(line["text"])
        previous = line
    text.append("")
    return list(detect_structure("\n".join(text)))


def detect_ruled_pages(
    path: Path, originals: list[str],
) -> tuple[dict[int, list[Segment]], list[str]]:
    """Use geometric cells only when their region extraction covers the page."""
    pages = {}
    issues = []
    with pdfplumber.open(path) as document:
        if len(document.pages) != len(originals):
            return {}, ["Le lecteur géométrique ne retrouve pas toutes les pages."]
        for number, (page, original) in enumerate(zip(document.pages, originals), 1):
            if not original.strip():
                continue
            try:
                segments = _segments_with_tables(page)
            except ValueError as exc:
                issues.append(f"Page {number} : géométrie des tableaux ambiguë ({exc}).")
                continue
            if segments is None:
                continue
            texts = (
                "".join(c["text"] or "" for c in segment.metadata["cells"])
                if segment.kind == "table" and segment.metadata
                and segment.metadata.get("status") == "ruled" else segment.text
                for segment in segments
            )
            if text_inventory("".join(texts)) != text_inventory(original):
                issues.append(f"Page {number} : couverture des tableaux à vérifier.")
                continue
            pages[number] = segments
    return pages, issues
