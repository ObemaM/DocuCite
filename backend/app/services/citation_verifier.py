from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

OUTPUT_RULES = (
    ' Верни JSON. outcome равен answered для ответа, insufficient при нехватке данных, conflict при противоречии. '
    'В sources перечисли номера отрывков в квадратных скобках, подтверждающих ответ. '
    'В answer дай одно предложение до 35 слов без повторения вопроса. При отказе sources и answer пустые.'
)
STRICT_SYSTEM_PROMPT = (
    "Ответь по материалам. Дай все необходимые шаги, учти дополнения и ограничения. "
    "Уточняющее условие сужает общее правило и само по себе не создаёт конфликта. "
    "Проверь, нет ли несовместимых сроков одной операции. При противоречии обязательно верни отказ с outcome conflict. При отсутствии ответа откажись. Не цитируй заголовки вместо фактов."
    + OUTPUT_RULES
)
BASIC_SYSTEM_PROMPT = "Ответь на вопрос по материалам." + OUTPUT_RULES

JSON_FENCE_RE = re.compile(r"```(?:json)?\s*([\s\S]*?)```", re.IGNORECASE)
WS_RUN_RE = re.compile(r"\s+")
SENTENCE_SPAN_RE = re.compile(r"[^\n.!?]+[.!?]?")
WORD_TOKEN_RE = re.compile(r"[а-яёa-z0-9]+", re.IGNORECASE)


def _find_span_normalized(haystack: str, needle: str) -> tuple[int, int] | None:
    if not needle:
        return None
    exact = haystack.find(needle)
    if exact != -1:
        return exact, exact + len(needle)

    norm_needle = WS_RUN_RE.sub(" ", needle.strip())
    if not norm_needle:
        return None

    norm_chars: list[str] = []
    orig_starts: list[int] = []
    orig_ends: list[int] = []
    i = 0
    n = len(haystack)
    while i < n and haystack[i].isspace():
        i += 1
    while i < n:
        if haystack[i].isspace():
            ws_start = i
            while i < n and haystack[i].isspace():
                i += 1
            if i < n:
                norm_chars.append(" ")
                orig_starts.append(ws_start)
                orig_ends.append(i)
        else:
            norm_chars.append(haystack[i])
            orig_starts.append(i)
            orig_ends.append(i + 1)
            i += 1

    norm_haystack = "".join(norm_chars)
    pos = norm_haystack.find(norm_needle)
    if pos == -1:
        return None
    return orig_starts[pos], orig_ends[pos + len(norm_needle) - 1]


def _resolve_claim_span(answer: str, claim: str) -> tuple[int, int]:
    if not claim:
        return 0, len(answer)
    span = _find_span_normalized(answer, claim)
    if span is not None:
        return span
    trimmed = claim.strip(" .,;:!?\"'«»")
    if trimmed:
        span = _find_span_normalized(answer, trimmed)
        if span is not None:
            return span
    claim_words = {w.lower() for w in WORD_TOKEN_RE.findall(claim) if len(w) > 1}
    if claim_words:
        best_score = 0
        best_span: tuple[int, int] | None = None
        for m in SENTENCE_SPAN_RE.finditer(answer):
            s, e = m.start(), m.end()
            while s < e and answer[s].isspace():
                s += 1
            while e > s and answer[e - 1].isspace():
                e -= 1
            if s >= e:
                continue
            sent_words = {w.lower() for w in WORD_TOKEN_RE.findall(answer[s:e]) if len(w) > 1}
            overlap = len(claim_words & sent_words)
            if overlap > best_score:
                best_score = overlap
                best_span = (s, e)
        if best_span is not None:
            return best_span
    return 0, len(answer)


@dataclass(frozen=True)
class ContextChunkInfo:
    chunk_id: int
    revision_id: int
    start_pos: int
    end_pos: int
    heading: str | None
    content: str


@dataclass(frozen=True)
class VerifiedCitation:
    claim_start: int
    claim_end: int
    chunk_id: int
    start_pos: int
    end_pos: int


@dataclass(frozen=True)
class VerificationResult:
    outcome: str  # 'answered' | 'refused'
    answer: str | None
    reason: str | None
    citations: list[VerifiedCitation]


def _evidence(chunks: list[ContextChunkInfo]) -> list[tuple[ContextChunkInfo, str]]:
    """Keep verbatim spans including line breaks inside a PDF sentence."""
    spans = []
    for ch in chunks:
        for part in re.split(r"\n\s*\n|(?<=[.!?])\s+|\n(?=\d+[.)] |#|[^\n]*\|)", ch.content):
            if part.strip():
                spans.append((ch, part.strip()))
    return spans


def build_user_prompt(question: str, chunks: list[ContextChunkInfo]) -> str:
    blocks = [f"[{i}] {part}" for i, (_, part) in enumerate(_evidence(chunks), 1)]
    return "Материалы:\n" + "\n".join(blocks) + "\nВопрос: " + question


def _extract_json_object(raw: str) -> dict[str, Any] | None:
    text = raw.strip()
    fence = JSON_FENCE_RE.search(text)
    if fence:
        text = fence.group(1).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        parsed = json.loads(text[start : end + 1])
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        return None


def verify_generation(
    raw_output: str,
    context_chunks: list[ContextChunkInfo],
    allowed_revisions: set[int],
) -> VerificationResult:
    data = _extract_json_object(raw_output)
    if data is None:
        return VerificationResult("refused", None, "invalid_citation", [])

    if data.get("outcome") in ("insufficient", "conflict"):
        return VerificationResult("refused", None, data["outcome"], [])
    if "sources" in data and data.get("outcome") == "answered":
        spans = _evidence(context_chunks)
        answer = data.get("answer")
        indices = data["sources"]
        if (not isinstance(answer, str) or not answer.strip() or "reason" in data
                or not isinstance(indices, list) or not indices):
            return VerificationResult("refused", None, "invalid_citation", [])
        refs = []
        for index in indices:
            if type(index) is not int or not 1 <= index <= len(spans):
                return VerificationResult("refused", None, "invalid_citation", [])
            chunk, quote = spans[index - 1]
            refs.append({"claim": answer.strip(), "chunk_id": chunk.chunk_id, "quote": quote})
        data = {"outcome": "answered", "answer": answer.strip(), "citations": refs}
    elif set(data) == {"reason"} and data["reason"] in ("insufficient", "conflict"):
        data["outcome"] = "refused"

    outcome = str(data.get("outcome") or "").strip().lower()
    if outcome == "refused":
        reason = str(data.get("reason") or "insufficient").strip().lower()
        if reason not in ("insufficient", "conflict"):
            reason = "insufficient"
        return VerificationResult("refused", None, reason, [])

    if outcome != "answered":
        return VerificationResult("refused", None, "invalid_citation", [])

    answer = str(data.get("answer") or "").strip()
    raw_cits = data.get("citations")
    if not answer or not isinstance(raw_cits, list) or not raw_cits:
        return VerificationResult("refused", None, "invalid_citation", [])

    chunk_map = {c.chunk_id: c for c in context_chunks}
    verified: list[VerifiedCitation] = []
    seen_keys: set[tuple[int, int, int, int, int]] = set()

    for item in raw_cits:
        if not isinstance(item, dict):
            return VerificationResult("refused", None, "invalid_citation", [])
        try:
            cid = int(item.get("chunk_id"))
        except (TypeError, ValueError):
            return VerificationResult("refused", None, "invalid_citation", [])

        chunk = chunk_map.get(cid)
        if chunk is None or chunk.revision_id not in allowed_revisions:
            return VerificationResult("refused", None, "invalid_citation", [])

        quote = str(item.get("quote") or "")
        if not quote.strip():
            return VerificationResult("refused", None, "invalid_citation", [])

        quote_span = _find_span_normalized(chunk.content, quote)
        if quote_span is None:
            return VerificationResult("refused", None, "invalid_citation", [])
        local_start, local_end = quote_span
        abs_start = chunk.start_pos + local_start
        abs_end = chunk.start_pos + local_end
        if abs_start < chunk.start_pos or abs_end > chunk.end_pos or abs_end <= abs_start:
            return VerificationResult("refused", None, "invalid_citation", [])

        claim = str(item.get("claim") or "").strip()
        claim_start, claim_end = _resolve_claim_span(answer, claim)

        if claim_start < 0 or claim_end <= claim_start or claim_end > len(answer):
            return VerificationResult("refused", None, "invalid_citation", [])

        key = (claim_start, claim_end, cid, abs_start, abs_end)
        if key not in seen_keys:
            seen_keys.add(key)
            verified.append(VerifiedCitation(claim_start, claim_end, cid, abs_start, abs_end))

    if not verified:
        return VerificationResult("refused", None, "invalid_citation", [])

    return VerificationResult("answered", answer, None, verified)
