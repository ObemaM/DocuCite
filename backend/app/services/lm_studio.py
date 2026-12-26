from __future__ import annotations

import math
import re
from typing import Any

import httpx

from app.core.config import get_settings

ANSWER_FORMAT = {
    "type": "json_schema",
    "json_schema": {
        "name": "grounded_answer",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "outcome": {"type": "string", "enum": ["answered", "insufficient", "conflict"]},
                "sources": {"type": "array", "items": {"type": "integer"}, "maxItems": 8},
                "answer": {"type": "string"},
            },
            "required": ["outcome", "sources", "answer"],
            "additionalProperties": False,
        },
    },
}

THINK_RE = re.compile(r"<think>[\s\S]*?</think>\s*", re.IGNORECASE)
WORD_RE = re.compile(r"[а-яёa-z0-9]+", re.IGNORECASE)


class LmStudioError(Exception):
    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason
        self.message = message


def infer_model_kind(model_id: str) -> str:
    low = model_id.lower()
    if "rerank" in low:
        return "reranker"
    if "embed" in low or "bge-" in low or "e5-" in low or "nomic" in low:
        return "embedding"
    return "generation"


def _client(timeout: float | None = None) -> httpx.AsyncClient:
    settings = get_settings()
    return httpx.AsyncClient(
        base_url=settings.lm_studio_url.rstrip("/"),
        timeout=timeout or settings.lm_studio_timeout_sec,
    )


async def check_lm_health() -> bool:
    try:
        async with _client(timeout=2.5) as client:
            resp = await client.get("/models")
            return resp.status_code == 200
    except Exception:
        return False


async def list_live_models() -> tuple[bool, list[str]]:
    try:
        async with _client(timeout=4.0) as client:
            resp = await client.get("/models")
            if resp.status_code != 200:
                return False, []
            data = resp.json()
            ids = [str(item["id"]) for item in data.get("data", []) if item.get("id")]
            return True, ids
    except Exception:
        return False, []


async def embed_texts(model_name: str, texts: list[str]) -> list[list[float]]:
    if not texts:
        return []
    try:
        async with _client() as client:
            resp = await client.post(
                "/embeddings",
                json={"model": model_name, "input": texts},
            )
    except httpx.TimeoutException as exc:
        raise LmStudioError("timeout", "Истекло время ожидания модели эмбеддингов.") from exc
    except httpx.HTTPError as exc:
        raise LmStudioError("model_unavailable", f"LM Studio недоступен: {exc}") from exc

    if resp.status_code != 200:
        raise LmStudioError(
            "model_unavailable",
            f"Модель эмбеддингов {model_name} недоступна (HTTP {resp.status_code}).",
        )

    payload: dict[str, Any] = resp.json()
    items = sorted(payload.get("data", []), key=lambda x: x.get("index", 0))
    if len(items) != len(texts):
        raise LmStudioError("internal", "Некорректное число векторов от модели эмбеддингов.")

    vectors: list[list[float]] = []
    for item in items:
        vec = [float(v) for v in item.get("embedding", [])]
        norm = math.sqrt(sum(v * v for v in vec))
        if not vec or not math.isfinite(norm) or norm <= 0.0:
            raise LmStudioError("internal", "Модель эмбеддингов вернула нулевой вектор.")
        vectors.append(vec)
    return vectors


async def probe_embedding_model(model_name: str) -> int:
    vecs = await embed_texts(model_name, ["проверка"])
    return len(vecs[0])


def strip_think_blocks(content: str) -> str:
    cleaned = THINK_RE.sub("", content).strip()
    low = cleaned.lower()
    open_idx = low.find("<think>")
    if open_idx != -1:
        brace_idx = cleaned.find("{", open_idx)
        if brace_idx != -1:
            cleaned = (cleaned[:open_idx] + cleaned[brace_idx:]).strip()
        else:
            cleaned = cleaned[:open_idx].strip()
    return cleaned


async def generate_completion(
    model_name: str,
    system_prompt: str,
    user_prompt: str,
    *,
    max_tokens: int | None = None,
    temperature: float = 0.0,
) -> str:
    settings = get_settings()
    tokens = max_tokens if max_tokens is not None else settings.max_output_tokens
    effective_user = user_prompt
    if "qwen" in model_name.lower() and "/no_think" not in effective_user:
        effective_user = f"/no_think\n{effective_user}"
    try:
        async with _client() as client:
            resp = await client.post(
                "/chat/completions",
                json={
                    "model": model_name,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": effective_user},
                    ],
                    "temperature": temperature,
                    "max_tokens": tokens,
                    **({"response_format": ANSWER_FORMAT} if max_tokens is None else {}),
                    **({"reasoning_effort": "none"} if "qwen" in model_name.lower() else {}),
                },
            )
    except httpx.TimeoutException as exc:
        raise LmStudioError("timeout", "Истекло время ожидания генератора LM Studio.") from exc
    except httpx.HTTPError as exc:
        raise LmStudioError("model_unavailable", f"LM Studio недоступен: {exc}") from exc

    if resp.status_code != 200:
        raise LmStudioError(
            "model_unavailable",
            f"Генератор {model_name} недоступен (HTTP {resp.status_code}).",
        )

    data = resp.json()
    choices = data.get("choices") or []
    if not choices:
        raise LmStudioError("internal", "Пустой ответ генератора LM Studio.")
    content = str(choices[0].get("message", {}).get("content") or "")
    return strip_think_blocks(content)


async def probe_generation_model(model_name: str) -> bool:
    await generate_completion(model_name, "Ответь словом ОК.", "Проверка", max_tokens=4, temperature=0.0)
    return True


def _cpu_cross_score(question: str, passage: str) -> float:
    q_words = [w.lower() for w in WORD_RE.findall(question) if len(w) > 1]
    p_words = [w.lower() for w in WORD_RE.findall(passage) if len(w) > 1]
    if not q_words or not p_words:
        return 0.0
    q_set = set(q_words)
    p_set = set(p_words)
    uni = len(q_set & p_set) / len(q_set)
    q_bi = set(zip(q_words, q_words[1:]))
    p_bi = set(zip(p_words, p_words[1:]))
    bi = (len(q_bi & p_bi) / len(q_bi)) if q_bi else uni
    q_stems = {w[:5] for w in q_set}
    p_stems = {w[:5] for w in p_set}
    stem = len(q_stems & p_stems) / len(q_stems)
    return round(0.45 * uni + 0.30 * bi + 0.25 * stem, 6)


async def rerank_passages(question: str, passages: list[str], model_name: str | None = None) -> list[float]:
    settings = get_settings()
    if model_name and model_name != settings.cpu_reranker_name:
        try:
            async with _client(timeout=20.0) as client:
                resp = await client.post(
                    "/rerank",
                    json={"model": model_name, "query": question, "documents": passages},
                )
            if resp.status_code == 200:
                results = resp.json().get("results", [])
                scores = [0.0] * len(passages)
                for item in results:
                    idx = int(item.get("index", -1))
                    if 0 <= idx < len(passages):
                        scores[idx] = float(item.get("relevance_score", 0.0))
                return scores
        except httpx.TimeoutException as exc:
            raise LmStudioError("timeout", "Таймаут локального реранкера.") from exc
        except httpx.HTTPError as exc:
            raise LmStudioError("model_unavailable", f"Локальный реранкер недоступен: {exc}") from exc
        raise LmStudioError("model_unavailable", f"Реранкер {model_name} недоступен в LM Studio.")

    if settings.enable_cpu_reranker:
        return [_cpu_cross_score(question, p) for p in passages]

    raise LmStudioError("model_unavailable", "Локальная модель реранкера не настроена и недоступна.")
