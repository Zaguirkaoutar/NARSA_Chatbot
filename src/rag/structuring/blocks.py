"""Build document blocks without choosing document-specific rules."""

import re

from rag.ingestion.normalization import line_separator
from rag.models import PdfBlock
from rag.parsing.structure import Segment, detect_structure

SEPARATE_BLOCKS = {"heading", "table", "layout_region"}
ITEM_ORDINAL = re.compile(r"^(?:(\d+)[.)]|\((\d+)\))\s+")


def _ordinal_of(text: str) -> int | None:
    match = ITEM_ORDINAL.match(text.strip())
    if not match:
        return None
    return int(match.group(1) or match.group(2))


def build_blocks(
    document: str, pages: list[str], *, structured: dict[int, list[Segment]] | None = None,
) -> list[PdfBlock]:
    """Group detected structures, preserving hierarchical sections and page ranges."""
    blocks: list[PdfBlock] = []
    current: PdfBlock | None = None
    section: str | None = None
    section_stack: list[str] = []
    leaf_had_colon = False
    last_was_heading = False
    # Track active numbered sequence so local colon sub-headings (e.g. sub-groups
    # under item 3.) return cleanly to the parent section when item 4. resumes.
    numbered_parent_stack: list[str] | None = None
    numbered_last_ordinal: int | None = None
    in_local_sub_heading = False
    gap = False

    for page_number, page in enumerate(pages, start=1):
        first_on_page = True
        segments = structured.get(page_number) if structured else None
        for segment in detect_structure(page) if segments is None else segments:
            kind, line = segment.kind, segment.text
            if kind == "gap":
                gap = True
                continue

            starts_block = (
                current is None or kind in SEPARATE_BLOCKS or kind == "numbered_item"
            )
            if kind == "heading":
                title = line.rstrip(":").strip()
                has_colon = line.rstrip().endswith(":")
                if last_was_heading and section_stack:
                    if section_stack[-1] != title:
                        section_stack.append(title)
                elif has_colon and numbered_parent_stack is not None:
                    if in_local_sub_heading and len(section_stack) > len(numbered_parent_stack):
                        section_stack[-1] = title
                    else:
                        section_stack = [*numbered_parent_stack, title]
                    in_local_sub_heading = True
                elif has_colon and leaf_had_colon and len(section_stack) >= 2:
                    section_stack[-1] = title
                else:
                    section_stack = [title]
                    numbered_parent_stack = None
                    numbered_last_ordinal = None
                    in_local_sub_heading = False
                section = section_stack[-1]
                leaf_had_colon = has_colon
                last_was_heading = True
            else:
                if kind == "numbered_item":
                    ordinal = _ordinal_of(line)
                    if (
                        in_local_sub_heading
                        and numbered_parent_stack is not None
                        and ordinal is not None
                        and numbered_last_ordinal is not None
                        and ordinal == numbered_last_ordinal + 1
                    ):
                        section_stack = list(numbered_parent_stack)
                        section = section_stack[-1] if section_stack else None
                        leaf_had_colon = False
                        in_local_sub_heading = False
                    if ordinal is not None and not in_local_sub_heading:
                        if (
                            numbered_parent_stack is None
                            or ordinal == 1
                            or (
                                numbered_last_ordinal is not None
                                and ordinal != numbered_last_ordinal + 1
                            )
                        ):
                            numbered_parent_stack = list(section_stack)
                        numbered_last_ordinal = ordinal
                elif (
                    kind != "bullet_item"
                    and not (kind == "text" and line and line[0].islower())
                    and not in_local_sub_heading
                ):
                    numbered_parent_stack = None
                    numbered_last_ordinal = None
                last_was_heading = False

            if current is not None and kind == "bullet_item":
                starts_block = current.type_contenu != "numbered_item"
            if current is not None and kind == "text":
                if first_on_page:
                    # Across adjacent pages, require a continuation cue in the
                    # new line as well as an open clause in the previous block.
                    continues = (
                        current.page_fin == page_number - 1
                        and current.type_contenu in {"paragraph", "numbered_item", "bullet_item"}
                        and not gap and line[0].islower()
                        and current.texte.endswith("-")
                    )
                    starts_block = not continues
                else:
                    starts_block = gap or current.type_contenu in SEPARATE_BLOCKS

            if starts_block:
                metadata = dict(segment.metadata or {})
                if len(section_stack) > 1:
                    metadata["section_path"] = list(section_stack)
                if (
                    kind == "table" and current is not None
                    and current.page_fin == page_number
                    and current.type_contenu == "numbered_item"
                ):
                    metadata["parent_item"] = current.texte
                current = PdfBlock(
                    document, page_number, page_number, line, section,
                    "paragraph" if kind == "text" else kind, metadata,
                )
                blocks.append(current)
            else:
                separator = "\n" if kind == "bullet_item" else line_separator(current.texte, line)
                current.texte += separator + line
                current.page_fin = page_number
            first_on_page = False
            gap = False

        if first_on_page:
            current = None
            gap = False

    return blocks
