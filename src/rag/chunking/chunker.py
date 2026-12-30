"""Group prose and coherent lists by structure while preserving tables and boundaries."""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterable, Iterator
from copy import deepcopy
from dataclasses import asdict, dataclass
from hashlib import sha256

from rag.models import PdfBlock
from rag.validation.chunks import validate_chunk_input, validate_chunks

from .models import Chunk, ChunkMetadata

DEFAULT_CHUNK_SIZE = 800
DEFAULT_OVERLAP = 100
ATOMIC_TYPES = {"table", "layout_region"}
SENTENCE_END = re.compile(r"(?<=[.!?…])\s+|\n+")
ITEM_ORDINAL = re.compile(r"^(?:(\d+)[.)]|\((\d+)\))\s+")
SUB_BULLET = re.compile(r"\n\s*[•◦▪‣–-]\s+")


@dataclass(frozen=True)
class ChunkingProfile:
    """Content-adaptive size and token budgets bounded by the embedding model."""

    prose_size: int = 950
    list_size: int = 1350
    table_size: int = 1200
    overlap: int = 160
    prose_max_tokens: int = 320
    list_max_tokens: int = 400
    table_max_tokens: int = 420

    def char_limit(self, chunk_type: str) -> int:
        if chunk_type == "list":
            return self.list_size
        if chunk_type in ATOMIC_TYPES:
            return self.table_size
        return self.prose_size

    def token_limit(self, chunk_type: str, hard_max_tokens: int | None) -> int | None:
        if hard_max_tokens is None:
            return None
        if chunk_type == "list":
            return min(hard_max_tokens, self.list_max_tokens)
        if chunk_type in ATOMIC_TYPES:
            return min(hard_max_tokens, self.table_max_tokens)
        return min(hard_max_tokens, self.prose_max_tokens)


DEFAULT_PROFILE = ChunkingProfile()


def _identifier(*values: object) -> str:
    encoded = json.dumps(values, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return sha256(encoded).hexdigest()


def _ordinal_of(text: str) -> int | None:
    match = ITEM_ORDINAL.match(text.strip())
    if not match:
        return None
    return int(match.group(1) or match.group(2))


def _section_path_for(block: PdfBlock) -> list[str]:
    raw = block.metadata.get("section_path")
    if isinstance(raw, list) and raw:
        return [str(part).strip() for part in raw if str(part).strip()]
    if block.section and block.section.strip():
        return [block.section.strip()]
    return []


def _format_context(
    document_title: str,
    section_path: list[str],
    *,
    include_document_title: bool,
) -> str:
    deduped: list[str] = []
    for part in section_path:
        if not deduped or part.casefold() != deduped[-1].casefold():
            deduped.append(part)
    section_label = " — ".join(deduped)
    if not include_document_title or not document_title:
        return section_label
    if not section_label:
        return document_title
    if section_label.casefold() == document_title.casefold():
        return section_label
    return f"{section_label} [{document_title}]"


def _with_context(context: str, text: str) -> str:
    if not context:
        return text
    first_line = text.splitlines()[0].strip().rstrip(":")
    section_part = context.split(" [", 1)[0]
    leaf = section_part.split(" — ")[-1].strip().rstrip(":")
    if first_line.casefold() in {context.casefold(), section_part.casefold(), leaf.casefold()}:
        if len(text.splitlines()) == 1:
            return context
        return f"{context}\n\n{text}" if context.casefold() != first_line.casefold() else text
    return f"{context}\n\n{text}"


def _is_complex_independent_item(block: PdfBlock) -> bool:
    """Identify self-contained multi-clause numbered cases that must not be merged."""
    if block.type_contenu != "numbered_item":
        return False
    text = block.texte.strip()
    if len(text) >= 350:
        return True
    sub_bullets = SUB_BULLET.findall(text)
    return len(sub_bullets) >= 2 or (len(sub_bullets) == 1 and len(text) >= 240)


def _is_single_row_table_caption(source: list[PdfBlock], index: int) -> bool:
    """True when a numbered_item is solely the caption of an immediate 1-row table."""
    if index + 1 >= len(source):
        return False
    current = source[index]
    nxt = source[index + 1]
    if current.type_contenu != "numbered_item" or nxt.type_contenu != "table":
        return False
    if nxt.page_debut != current.page_fin:
        return False
    if nxt.metadata.get("parent_item") != current.texte:
        return False
    rows = nxt.metadata.get("rows")
    return isinstance(rows, list) and len(rows) <= 2


def _chunk_type_for(blocks: list[PdfBlock]) -> str:
    types = {block.type_contenu for block in blocks}
    if "table" in types:
        return "table"
    if "layout_region" in types:
        return "layout_region"
    if types & {"numbered_item", "bullet_item"}:
        return "list"
    return "prose"


def _text_windows(
    text: str, size: int, overlap: int, fits: Callable[[str], bool],
) -> Iterator[tuple[str, int]]:
    """Split at sentence boundaries when possible, with sentence-aligned bounded overlap."""
    sentence_matches = list(SENTENCE_END.finditer(text))
    sentence_ends = {match.start() for match in sentence_matches}
    sentence_starts = [match.end() for match in sentence_matches if match.end() < len(text)]

    start = previous_end = 0
    while start < len(text):
        limit = min(start + size, len(text))
        while limit > start and not fits(text[start:limit].rstrip()):
            limit = start + (limit - start) // 2
        if limit <= previous_end and start < previous_end:
            start = previous_end
            while start < len(text) and text[start].isspace():
                start += 1
            continue
        if limit == start:
            raise ValueError("The token budget cannot fit the text and its context.")
        if limit == len(text):
            end = limit
        else:
            lower = max(start + 1, previous_end + 1)
            end = next(
                (
                    i for i in range(limit, lower - 1, -1)
                    if i in sentence_ends and fits(text[start:i].rstrip())
                ),
                0,
            )
            if not end:
                end = next(
                    (
                        i for i in range(limit, lower - 1, -1)
                        if text[i].isspace() and fits(text[start:i].rstrip())
                    ),
                    limit,
                )
        piece = text[start:end].rstrip()
        if piece:
            yield piece, max(0, min(previous_end, start + len(piece)) - start)
        if end == len(text):
            break
        previous_end = end
        if overlap <= 0:
            start = end
            while start < len(text) and text[start].isspace():
                start += 1
            continue

        floor = max(start + 1, end - overlap)
        # Prefer starting the overlap cleanly at a complete sentence boundary inside [floor, end).
        sentence_start = next((pos for pos in sentence_starts if floor <= pos < end), None)
        if sentence_start is not None:
            start = sentence_start
        else:
            start = floor
            while start < end and not (text[start].isspace() or text[start - 1].isspace()):
                start += 1
        while start < len(text) and text[start].isspace():
            start += 1


def _table_windows(
    block: PdfBlock, context: str, fits: Callable[[str], bool]
) -> Iterator[tuple[str, ChunkMetadata]]:
    text = block.texte.strip()
    whole_table = _with_context(context, text)
    rows = block.metadata.get("rows")
    cells = block.metadata.get("cells", [])
    # A span can relate several rows or make a repeated header misleading.
    merged = any(cell.get("rowspan", 1) > 1 or cell.get("colspan", 1) > 1 for cell in cells)
    header = block.metadata.get("headers") or block.metadata.get("header_candidate")
    if (
        fits(whole_table) or merged or not rows or len(rows) < 2
        or block.metadata.get("status") not in {"ruled", "aligned"}
        or header != rows[0] or not all(len(row) == len(header) for row in rows)
    ):
        yield whole_table, {}
        return

    lines = [" | ".join(" ".join((cell or "").split()) for cell in row) for row in rows]
    normalized = " ".join(text.split())
    if normalized not in {
        " ".join(" ".join(lines).split()),
        " ".join(" ".join(cell or "" for row in rows for cell in row).split()),
    }:
        yield whole_table, {}
        return

    prefix = _with_context(context, lines[0])
    first = 1
    passage = prefix
    role = "candidate" if not block.metadata.get("headers") else "detected"
    for index, row in enumerate(lines[1:], start=1):
        if index > first and not fits(passage + "\n" + row):
            yield passage, {"table_row_range": (first, index), "table_header_role": role}
            first, passage = index, prefix
        passage += "\n" + row
    yield passage, {"table_row_range": (first, len(lines)), "table_header_role": role}


def _can_group(
    pending_blocks: list[PdfBlock],
    next_block: PdfBlock,
    source: list[PdfBlock],
    next_index: int,
) -> bool:
    """Decide structurally whether next_block belongs to the same semantic group."""
    if next_block.type_contenu in ATOMIC_TYPES:
        return False
    prev = pending_blocks[-1]
    if not (prev.page_fin <= next_block.page_debut <= prev.page_fin + 1):
        return False

    prev_path = _section_path_for(prev)
    next_path = _section_path_for(next_block)

    # Consecutive parent -> child headings with no content yet are merged together
    # so parent headings are never emitted as empty orphan chunks.
    if next_block.type_contenu == "heading":
        if all(b.type_contenu == "heading" for b in pending_blocks):
            is_child = len(next_path) > len(prev_path) and next_path[: len(prev_path)] == prev_path
            if is_child:
                # Only absorb if the child heading is followed by a non-table block.
                lookahead = next_index + 1
                while lookahead < len(source) and source[lookahead].type_contenu == "heading":
                    lookahead += 1
                return lookahead < len(source) and source[lookahead].type_contenu not in ATOMIC_TYPES
        return False

    if prev.section != next_block.section or prev_path != next_path:
        return False

    if prev.type_contenu == "heading":
        return not _is_single_row_table_caption(source, next_index)

    next_text = next_block.texte.strip()
    if next_block.type_contenu == "paragraph":
        # Lowercase start signals a broken sentence continuation across a page break.
        if next_text and next_text[0].islower():
            return True
        # Uppercase paragraph after a list begins a new sub-topic or independent list.
        return prev.type_contenu == "paragraph"

    if next_block.type_contenu == "bullet_item":
        return prev.type_contenu in {"paragraph", "bullet_item"}

    if next_block.type_contenu == "numbered_item":
        if _is_single_row_table_caption(source, next_index):
            return False
        next_ord = _ordinal_of(next_text)
        if prev.type_contenu == "paragraph":
            return next_ord == 1 and not _is_complex_independent_item(next_block)
        if prev.type_contenu == "numbered_item":
            prev_ord = _ordinal_of(prev.texte)
            return (
                prev_ord is not None
                and next_ord is not None
                and next_ord == prev_ord + 1
                and not _is_complex_independent_item(prev)
                and not _is_complex_independent_item(next_block)
            )
    return False


def chunk_blocks(
    blocks: Iterable[PdfBlock],
    *,
    document_id: str | None = None,
    chunk_size: int | None = None,
    overlap: int | None = None,
    count_tokens: Callable[[str], int] | None = None,
    max_tokens: int | None = None,
    profile: ChunkingProfile | None = None,
    include_document_title: bool = False,
) -> list[Chunk]:
    """Chunk one document's ordered blocks with structure-aware adaptive sizing.

    When chunk_size is omitted, uses content-adaptive limits from ChunkingProfile
    (prose / lists / tables) strictly bounded by max_tokens when provided.
    When chunk_size is explicitly passed, enforces that exact uniform character limit.
    """
    active_profile = profile or DEFAULT_PROFILE
    explicit_size = chunk_size is not None
    if explicit_size:
        effective_overlap = DEFAULT_OVERLAP if overlap is None else overlap
        validation_size = chunk_size
    else:
        effective_overlap = active_profile.overlap if overlap is None else overlap
        validation_size = min(
            active_profile.prose_size, active_profile.list_size, active_profile.table_size
        )

    indexed = validate_chunk_input(blocks, validation_size, effective_overlap)
    if (count_tokens is None) != (max_tokens is None) or (
        max_tokens is not None and max_tokens < 1
    ):
        raise ValueError("A tokenizer and a positive token budget must be provided together.")

    def limits_for(chunk_type: str) -> tuple[int, int | None]:
        if explicit_size:
            assert chunk_size is not None
            return chunk_size, max_tokens
        return (
            active_profile.char_limit(chunk_type),
            active_profile.token_limit(chunk_type, max_tokens),
        )

    def make_fits(char_limit: int, token_limit: int | None) -> Callable[[str], bool]:
        def _fits(text: str) -> bool:
            if len(text) > char_limit:
                return False
            if count_tokens is not None and token_limit is not None:
                return count_tokens(text) <= token_limit
            return True

        return _fits

    source = [block for _, block in indexed]
    if not source:
        return []
    name = source[0].document
    document_title = name.removesuffix(".pdf").strip()

    document_id = document_id or _identifier([asdict(block) for block in source])
    ids = [_identifier(document_id, index, asdict(block)) for index, block in indexed]
    chunks: list[Chunk] = []

    def emit(
        content: str,
        positions: list[int],
        extra: ChunkMetadata,
        *,
        chunk_type: str,
        char_limit: int,
    ) -> None:
        selected = [source[i] for i in positions]
        block_ids = tuple(ids[i] for i in positions)
        # Prefer the most specific section (last non-empty block) for hierarchical heading+content chunks.
        anchor = next(
            (b for b in reversed(selected) if b.type_contenu != "heading"),
            selected[-1],
        )
        section_path = _section_path_for(anchor)
        parent_id = _identifier(document_id, "parent", section_path)
        metadata: ChunkMetadata = {
            "sources": [
                {
                    "block_id": ids[i],
                    "block_index": indexed[i][0],
                    "page_start": source[i].page_debut,
                    "page_end": source[i].page_fin,
                    "content_type": source[i].type_contenu,
                    "metadata": deepcopy(source[i].metadata),
                }
                for i in positions
            ],
            "oversized": len(content) > char_limit,
            "document_title": document_title,
            "section_path": section_path,
            "chunk_type": chunk_type,
            "parent_id": parent_id,
            "chunk_size_limit": char_limit,
            **extra,
        }
        if count_tokens is not None:
            metadata["token_count"] = count_tokens(content)
            # token_oversized strictly reflects exceeding the embedding model hard budget.
            metadata["token_oversized"] = metadata["token_count"] > max_tokens
        chunks.append(
            Chunk(
                _identifier(document_id, block_ids, len(chunks), content),
                document_id,
                name,
                min(b.page_debut for b in selected),
                max(b.page_fin for b in selected),
                anchor.section,
                content,
                block_ids,
                metadata,
            )
        )

    pending: list[int] = []
    combined = ""
    pending_list_intro: str | None = None
    index = 0

    def flush_pending() -> None:
        nonlocal pending, combined
        if not pending:
            return
        selected = [source[i] for i in pending]
        ctype = _chunk_type_for(selected)
        char_limit, _ = limits_for(ctype)
        emit(combined, pending, {}, chunk_type=ctype, char_limit=char_limit)
        pending = []
        combined = ""

    while index < len(source):
        block = source[index]
        text = block.texte.strip()
        section_path = _section_path_for(block)
        context = _format_context(
            document_title, section_path, include_document_title=include_document_title
        )

        # Absorb a single-row table caption directly into its immediately following table chunk.
        if _is_single_row_table_caption(source, index):
            flush_pending()
            pending_list_intro = None
            table_block = source[index + 1]
            table_path = _section_path_for(table_block)
            table_ctx = _format_context(
                document_title, table_path, include_document_title=include_document_title
            )
            parent_item = table_block.metadata.get("parent_item")
            full_ctx = f"{table_ctx}\n{parent_item}".strip() if parent_item else table_ctx
            char_limit, token_limit = limits_for("table")
            fits = make_fits(char_limit, token_limit)
            for passage, extra in _table_windows(table_block, full_ctx, fits):
                emit(
                    passage,
                    [index, index + 1],
                    extra,
                    chunk_type="table",
                    char_limit=char_limit,
                )
            index += 2
            continue

        if pending:
            pending_blocks = [source[i] for i in pending]
            if _can_group(pending_blocks, block, source, index):
                candidate_blocks = [*pending_blocks, block]
                candidate_type = _chunk_type_for(candidate_blocks)
                char_limit, token_limit = limits_for(candidate_type)
                fits = make_fits(char_limit, token_limit)

                if all(b.type_contenu == "heading" for b in pending_blocks):
                    candidate_text = _with_context(context, text)
                elif (
                    block.type_contenu == "paragraph"
                    and text
                    and text[0].islower()
                ):
                    candidate_text = f"{combined} {text}"
                else:
                    candidate_text = f"{combined}\n\n{text}"

                if fits(candidate_text):
                    # Remember a short introductory paragraph that opened a numbered list
                    # so continuation chunks keep the condition/audience context if the list splits.
                    if (
                        block.type_contenu == "numbered_item"
                        and pending_blocks[-1].type_contenu == "paragraph"
                        and len(pending_blocks[-1].texte.strip()) <= 200
                    ):
                        pending_list_intro = pending_blocks[-1].texte.strip()
                    pending.append(index)
                    combined = candidate_text
                    index += 1
                    continue

                # Budget reached within the same list: preserve list intro on continuation chunk.
                same_list_continuation = (
                    block.type_contenu == "numbered_item"
                    and pending_blocks[-1].type_contenu == "numbered_item"
                )
                saved_intro = pending_list_intro if same_list_continuation else None
                flush_pending()
                pending_list_intro = saved_intro
            else:
                flush_pending()
                pending_list_intro = None

        if block.type_contenu in ATOMIC_TYPES:
            pending_list_intro = None
            parent = block.metadata.get("parent_item")
            full_ctx = f"{context}\n{parent}".strip() if parent else context
            char_limit, token_limit = limits_for(block.type_contenu)
            fits = make_fits(char_limit, token_limit)
            windows = (
                _table_windows(block, full_ctx, fits)
                if block.type_contenu == "table"
                else [(_with_context(full_ctx, text), {})]
            )
            for passage, extra in windows:
                emit(
                    passage,
                    [index],
                    extra,
                    chunk_type=block.type_contenu,
                    char_limit=char_limit,
                )
            index += 1
            continue

        ctype = _chunk_type_for([block])
        char_limit, token_limit = limits_for(ctype)
        fits = make_fits(char_limit, token_limit)
        effective_ctx = (
            f"{context}\n\n{pending_list_intro}".strip()
            if pending_list_intro and block.type_contenu == "numbered_item"
            else context
        )
        candidate = _with_context(effective_ctx, text)
        if fits(candidate):
            pending = [index]
            combined = candidate
            index += 1
            continue

        # Fallback: drop list intro first if it prevented a single item from fitting.
        if effective_ctx != context:
            candidate = _with_context(context, text)
            if fits(candidate):
                pending = [index]
                combined = candidate
                index += 1
                continue

        # Split single oversized prose/list block on sentence boundaries with structural overlap.
        prefix_length = len(context) + 2 if context and _with_context(context, text) != text else 0
        if 0 < prefix_length <= char_limit // 2 and fits(context + "\n\n" + text[0]):
            split_ctx = context
            budget = char_limit - prefix_length
        else:
            split_ctx = ""
            budget = char_limit
        window_overlap = min(effective_overlap, max(0, budget - 1))
        for piece, repeated in _text_windows(
            text,
            budget,
            window_overlap,
            lambda piece, sctx=split_ctx, fn=fits: not piece or fn(_with_context(sctx, piece)),
        ):
            emit(
                _with_context(split_ctx, piece),
                [index],
                {"overlap_chars": repeated},
                chunk_type=ctype,
                char_limit=char_limit,
            )
        index += 1

    flush_pending()
    validate_chunks(chunks, validation_size)
    return chunks
