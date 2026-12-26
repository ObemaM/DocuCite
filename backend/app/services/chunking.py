from __future__ import annotations

import re
from dataclasses import dataclass

TOKEN_RE = re.compile(r"\w+|[^\w\s]", re.UNICODE)
PARAGRAPH_RE = re.compile(r"[^\n]+(?:\n(?!\n)[^\n]+)*")
SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?…])\s+")
MD_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
NUM_HEADING_RE = re.compile(r"^(\d+(?:\.\d+){0,4})\.?\s+([^\n]{2,120})\s*$")


@dataclass(frozen=True)
class ChunkSpec:
    layer: str
    start_pos: int
    end_pos: int
    parent_index: int | None
    heading: str | None
    content: str


def tokenize_with_spans(text: str, base_offset: int = 0) -> list[tuple[int, int]]:
    return [(base_offset + m.start(), base_offset + m.end()) for m in TOKEN_RE.finditer(text)]


def count_tokens(text: str) -> int:
    return sum(1 for _ in TOKEN_RE.finditer(text))


def _make_chunk(
    body: str,
    start_pos: int,
    end_pos: int,
    *,
    layer: str = "single",
    parent_index: int | None = None,
    heading: str | None = None,
) -> ChunkSpec | None:
    while start_pos < end_pos and body[start_pos].isspace():
        start_pos += 1
    while end_pos > start_pos and body[end_pos - 1].isspace():
        end_pos -= 1
    if start_pos >= end_pos:
        return None
    content = body[start_pos:end_pos]
    if not content.strip():
        return None
    clean_heading = heading.strip() if heading and heading.strip() else None
    return ChunkSpec(
        layer=layer,
        start_pos=start_pos,
        end_pos=end_pos,
        parent_index=parent_index,
        heading=clean_heading,
        content=content,
    )


def _fixed_windows(
    body: str,
    slice_start: int,
    slice_end: int,
    window_size: int,
    overlap: int,
    *,
    layer: str = "single",
    parent_index: int | None = None,
    heading: str | None = None,
) -> list[ChunkSpec]:
    tokens = tokenize_with_spans(body[slice_start:slice_end], base_offset=slice_start)
    if not tokens:
        return []
    step = max(1, window_size - overlap)
    out: list[ChunkSpec] = []
    seen_starts: set[int] = set()
    i = 0
    n = len(tokens)
    while i < n:
        j = min(n, i + window_size)
        ch = _make_chunk(
            body,
            tokens[i][0],
            tokens[j - 1][1],
            layer=layer,
            parent_index=parent_index,
            heading=heading,
        )
        if ch is not None and ch.start_pos not in seen_starts:
            seen_starts.add(ch.start_pos)
            out.append(ch)
        if j >= n:
            break
        i += step
    return out


def _split_atomic_units(body: str, slice_start: int, slice_end: int, window_size: int) -> list[tuple[int, int]]:
    segment = body[slice_start:slice_end]
    units: list[tuple[int, int]] = []
    for pm in PARAGRAPH_RE.finditer(segment):
        ps, pe = slice_start + pm.start(), slice_start + pm.end()
        if not body[ps:pe].strip():
            continue
        if count_tokens(body[ps:pe]) <= window_size:
            units.append((ps, pe))
            continue
        cursor = ps
        parts = SENTENCE_SPLIT_RE.split(body[ps:pe])
        for part in parts:
            idx = body.find(part, cursor, pe)
            if idx == -1:
                continue
            ss, se = idx, idx + len(part)
            cursor = se
            if not body[ss:se].strip():
                continue
            if count_tokens(body[ss:se]) <= window_size:
                units.append((ss, se))
            else:
                toks = tokenize_with_spans(body[ss:se], base_offset=ss)
                for k in range(0, len(toks), window_size):
                    end_idx = min(len(toks), k + window_size)
                    units.append((toks[k][0], toks[end_idx - 1][1]))
    return units


def _recursive_sentence_slice(
    body: str,
    slice_start: int,
    slice_end: int,
    window_size: int,
    overlap: int,
    *,
    heading: str | None = None,
) -> list[ChunkSpec]:
    units = _split_atomic_units(body, slice_start, slice_end, window_size)
    if not units:
        return []
    out: list[ChunkSpec] = []
    seen_starts: set[int] = set()
    idx = 0
    prev_end_tokens: list[tuple[int, int]] = []

    while idx < len(units):
        cur_start, cur_end = units[idx]
        cur_tokens = count_tokens(body[cur_start:cur_end])

        if overlap > 0 and prev_end_tokens:
            max_carry = min(overlap, len(prev_end_tokens), max(0, window_size - cur_tokens))
            if max_carry > 0:
                cand_start = prev_end_tokens[-max_carry][0]
                if cand_start < cur_start and cand_start not in seen_starts:
                    cur_start = cand_start
                    cur_tokens = count_tokens(body[cur_start:cur_end])

        idx += 1
        while idx < len(units):
            next_end = units[idx][1]
            if count_tokens(body[cur_start:next_end]) <= window_size:
                cur_end = next_end
                idx += 1
            else:
                break

        ch = _make_chunk(body, cur_start, cur_end, layer="single", heading=heading)
        if ch is not None and ch.start_pos not in seen_starts:
            seen_starts.add(ch.start_pos)
            out.append(ch)
            prev_end_tokens = tokenize_with_spans(body[ch.start_pos : ch.end_pos], base_offset=ch.start_pos)
        else:
            prev_end_tokens = []
    return out


def _detect_sections(body: str) -> list[tuple[int, int, str | None]]:
    lines = body.splitlines(keepends=True)
    headings: list[tuple[int, int, str]] = []
    offset = 0
    for line in lines:
        stripped = line.strip()
        md = MD_HEADING_RE.match(stripped)
        if md:
            headings.append((offset, len(md.group(1)), md.group(2).strip()))
        else:
            num = NUM_HEADING_RE.match(stripped)
            if num and (len(stripped) <= 90) and not stripped.endswith("."):
                level = num.group(1).count(".") + 1
                headings.append((offset, level, f"{num.group(1)} {num.group(2).strip()}"))
        offset += len(line)

    if not headings:
        return []

    sections: list[tuple[int, int, str | None]] = []
    if headings[0][0] > 0 and body[: headings[0][0]].strip():
        sections.append((0, headings[0][0], None))

    stack: list[tuple[int, str]] = []
    for i, (pos, level, title) in enumerate(headings):
        while stack and stack[-1][0] >= level:
            stack.pop()
        stack.append((level, title))
        path = " > ".join(t for _, t in stack)
        end = headings[i + 1][0] if i + 1 < len(headings) else len(body)
        if body[pos:end].strip():
            sections.append((pos, end, path))
    return sections


def _parent_child(
    body: str,
    window_size: int,
    overlap: int,
    parent_size: int,
) -> list[ChunkSpec]:
    sections = _detect_sections(body) or [(0, len(body), None)]
    chunks: list[ChunkSpec] = []
    seen_parent_starts: set[int] = set()
    seen_child_starts: set[int] = set()

    for sec_start, sec_end, heading in sections:
        parents = _fixed_windows(
            body,
            sec_start,
            sec_end,
            parent_size,
            0,
            layer="parent",
            heading=heading,
        )
        for p in parents:
            if p.start_pos in seen_parent_starts:
                continue
            seen_parent_starts.add(p.start_pos)
            p_idx = len(chunks)
            chunks.append(p)
            children = _fixed_windows(
                body,
                p.start_pos,
                p.end_pos,
                window_size,
                overlap,
                layer="child",
                parent_index=p_idx,
                heading=p.heading,
            )
            for c in children:
                if c.start_pos not in seen_child_starts:
                    seen_child_starts.add(c.start_pos)
                    chunks.append(c)
    return chunks


def chunk_document(
    body: str,
    strategy: str,
    window_size: int,
    overlap: int,
    parent_size: int,
) -> list[ChunkSpec]:
    if not body or not body.strip():
        return []
    if strategy == "fixed_size":
        return _fixed_windows(body, 0, len(body), window_size, overlap, layer="single")
    if strategy == "recursive_sentence":
        return _recursive_sentence_slice(body, 0, len(body), window_size, overlap)
    if strategy == "heading_aware":
        sections = _detect_sections(body)
        if not sections:
            return _recursive_sentence_slice(body, 0, len(body), window_size, overlap)
        out: list[ChunkSpec] = []
        seen_starts: set[int] = set()
        for sec_start, sec_end, heading in sections:
            for ch in _recursive_sentence_slice(body, sec_start, sec_end, window_size, overlap, heading=heading):
                if ch.start_pos not in seen_starts:
                    seen_starts.add(ch.start_pos)
                    out.append(ch)
        return out
    if strategy == "parent_child":
        return _parent_child(body, window_size, overlap, parent_size)
    raise ValueError(f"Unknown chunking strategy: {strategy}")
