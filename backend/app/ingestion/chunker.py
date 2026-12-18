"""Heading-aware chunking with overlap; table rows stay together with their header."""
from __future__ import annotations

from dataclasses import dataclass

from app.ingestion.parsers import Block, ParsedDocument
from app.ingestion.textutil import estimate_tokens


@dataclass
class ChunkDraft:
    text: str
    page_start: int | None
    page_end: int | None
    section: str | None
    is_table: bool = False


def _windows(words: list[str], target_words: int, overlap_words: int) -> list[tuple[int, int]]:
    if len(words) <= target_words:
        return [(0, len(words))]
    out = []
    start = 0
    step = max(1, target_words - overlap_words)
    while start < len(words):
        end = min(len(words), start + target_words)
        out.append((start, end))
        if end == len(words):
            break
        start += step
    return out


def _table_chunks(block: Block, target_tokens: int) -> list[ChunkDraft]:
    header = " | ".join(block.header or [])
    prefix = f"[Table] {block.section or ''}".strip()
    chunks: list[ChunkDraft] = []
    current: list[str] = []
    for row in block.rows or []:
        line = " | ".join(str(c) for c in row)
        candidate = "\n".join([prefix, header, *current, line])
        if current and estimate_tokens(candidate) > target_tokens:
            chunks.append(ChunkDraft("\n".join([prefix, header, *current]), block.page, block.page, block.section, True))
            current = []
        current.append(line)  # a single row is never split
    if current:
        chunks.append(ChunkDraft("\n".join([prefix, header, *current]), block.page, block.page, block.section, True))
    return chunks


def chunk_document(doc: ParsedDocument, target_tokens: int = 400, overlap_tokens: int = 60, min_tokens: int = 40) -> list[ChunkDraft]:
    """Group consecutive narrative blocks by (section, page) and window them."""
    target_words = max(50, int(target_tokens / 1.33))
    overlap_words = max(0, int(overlap_tokens / 1.33))
    out: list[ChunkDraft] = []

    # Merge consecutive narrative blocks of the same section on the same page.
    groups: list[tuple[str | None, int | None, list[str]]] = []
    for b in doc.blocks:
        if b.is_table:
            groups.append((b.section, b.page, ["__TABLE__", str(id(b))]))
            continue
        if groups and groups[-1][0] == b.section and groups[-1][1] == b.page and groups[-1][2][:1] != ["__TABLE__"]:
            groups[-1][2].append(b.text)
        else:
            groups.append((b.section, b.page, [b.text]))

    table_by_id = {str(id(b)): b for b in doc.blocks if b.is_table}
    pending_small: ChunkDraft | None = None
    for section, page, texts in groups:
        if pending_small and (pending_small.section != section or texts[:1] == ["__TABLE__"]):
            out.append(pending_small)
            pending_small = None
        if texts[:1] == ["__TABLE__"]:
            out.extend(_table_chunks(table_by_id[texts[1]], target_tokens))
            continue
        body = "\n".join(t for t in texts if t.strip()).strip()
        if not body:
            continue
        words = body.split()
        heading = f"{section}\n" if section else ""
        for s, e in _windows(words, target_words, overlap_words):
            text = heading + " ".join(words[s:e])
            draft = ChunkDraft(text, page, page, section)
            # merge tiny fragments into the previous chunk of the same section
            if pending_small and pending_small.section == section:
                draft = ChunkDraft(pending_small.text + "\n" + " ".join(words[s:e]), pending_small.page_start, page, section)
                pending_small = None
            if estimate_tokens(draft.text) < min_tokens:
                pending_small = draft
                continue
            out.append(draft)
    if pending_small:
        out.append(pending_small)
    return out
