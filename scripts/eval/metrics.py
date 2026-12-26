from __future__ import annotations

import math
import re
from typing import Any

WS_RE = re.compile(r"\s+")


def _norm(text: str) -> str:
    return WS_RE.sub(" ", text).strip()


def safe_ratio(num: float, den: int) -> dict[str, Any]:
    return {
        "value": round(num / den, 6) if den > 0 else None,
        "numerator": round(num, 6),
        "denominator": den,
    }


def percentile_ceil(values: list[float], p: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    idx = max(1, math.ceil(p * len(ordered))) - 1
    return round(ordered[min(idx, len(ordered) - 1)], 4)


def _merge_intervals(spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    if not spans:
        return []
    ordered = sorted(spans)
    merged = [ordered[0]]
    for s, e in ordered[1:]:
        ps, pe = merged[-1]
        if s <= pe:
            merged[-1] = (ps, max(pe, e))
        else:
            merged.append((s, e))
    return merged


def _clause_rev_key(clause: dict[str, Any]) -> str:
    return str(clause.get("rev_key") or clause.get("revision_key") or clause.get("revision_id") or "")


def _chunk_rev_key(chunk: dict[str, Any], rev_id_map: dict[int, str]) -> str:
    if chunk.get("rev_key"):
        return str(chunk["rev_key"])
    if chunk.get("revision_key"):
        return str(chunk["revision_key"])
    rid = chunk.get("revision_id")
    if isinstance(rid, int) and rid in rev_id_map:
        return rev_id_map[rid]
    return str(rid or "")


def _clause_in_chunk(clause: dict[str, Any], chunk: dict[str, Any], rev_id_map: dict[int, str]) -> bool:
    if _clause_rev_key(clause) != _chunk_rev_key(chunk, rev_id_map):
        return False
    anchor = _norm(str(clause.get("anchor_text") or ""))
    content = _norm(str(chunk.get("content") or ""))
    if anchor and content and anchor.lower() in content.lower():
        return True
    s = clause.get("start_pos", clause.get("norm_start_pos"))
    e = clause.get("end_pos", clause.get("norm_end_pos"))
    if s is not None and e is not None:
        cs, ce = int(chunk.get("start_pos", 0)), int(chunk.get("end_pos", 0))
        return cs <= int(s) and int(e) <= ce
    return False


def _eval_rank_list(
    clauses: list[dict[str, Any]],
    ranked_chunks: list[dict[str, Any]],
    rev_id_map: dict[int, str],
) -> tuple[float, float]:
    if not clauses or not ranked_chunks:
        return 0.0, 0.0
    by_rev_spans: dict[str, list[tuple[int, int]]] = {}
    by_rev_text: dict[str, list[str]] = {}
    for ch in ranked_chunks:
        rk = _chunk_rev_key(ch, rev_id_map)
        by_rev_spans.setdefault(rk, []).append((int(ch.get("start_pos", 0)), int(ch.get("end_pos", 0))))
        by_rev_text.setdefault(rk, []).append(_norm(str(ch.get("content") or "")).lower())

    covered = 0
    for cl in clauses:
        rk = _clause_rev_key(cl)
        anchor = _norm(str(cl.get("anchor_text") or "")).lower()
        if anchor and any(anchor in txt for txt in by_rev_text.get(rk, [])):
            covered += 1
            continue
        s = cl.get("start_pos", cl.get("norm_start_pos"))
        e = cl.get("end_pos", cl.get("norm_end_pos"))
        if s is not None and e is not None:
            for ms, me in _merge_intervals(by_rev_spans.get(rk, [])):
                if ms <= int(s) and int(e) <= me:
                    covered += 1
                    break

    mrr = 0.0
    for rank_idx, ch in enumerate(ranked_chunks, start=1):
        if any(_clause_in_chunk(cl, ch, rev_id_map) for cl in clauses):
            mrr = 1.0 / rank_idx
            break
    return covered / len(clauses), mrr


def _select_parent_chunks(hits: list[dict[str, Any]], k: int) -> list[dict[str, Any]]:
    ctx_by_id = {
        int((h.get("chunk") or {}).get("id", -1)): h["chunk"]
        for h in hits
        if h.get("stage") == "context" and h.get("chunk")
    }
    top_hits = [h for h in hits if h.get("stage") == "top"][:k]
    parents: list[dict[str, Any]] = []
    seen: set[int] = set()
    for h in top_hits:
        ch = h.get("chunk") or {}
        pid = ch.get("parent_chunk_id") or ch.get("id")
        if pid is None:
            continue
        pid_int = int(pid)
        if pid_int in seen:
            continue
        seen.add(pid_int)
        if pid_int in ctx_by_id:
            parents.append(ctx_by_id[pid_int])
        else:
            parents.append(ch)
    return parents[:k]


def compute_metrics(
    records: list[dict[str, Any]],
    *,
    k: int = 5,
    strategy: str = "fixed_size",
    rev_id_to_key: dict[int, str] | None = None,
    retrieval_only: bool = False,
) -> dict[str, Any]:
    rev_map = rev_id_to_key or {}
    obs = [r for r in records if not r.get("warmup", False)]

    recall_sum = mrr_sum = child_recall_sum = child_mrr_sum = rel_sum = 0.0
    recall_den = mrr_den = child_den = rel_den = 0
    faith_num = faith_den = cit_ok = cit_total = 0
    q_minus_refused = q_minus_total = q_plus_false_refusal = q_plus_answered = q_plus_total = errors = 0
    total_lat: list[float] = []
    search_lat: list[float] = []

    for rec in obs:
        gold = rec.get("gold") or {}
        expected = str(gold.get("expected_outcome", "answered"))
        res = rec.get("result") or {}
        outcome = str(res.get("outcome", "error"))
        timing = res.get("timing") or {}
        if "total_ms" in timing:
            total_lat.append(float(timing["total_ms"]) / 1000.0)
        if "search_ms" in timing:
            search_lat.append(float(timing["search_ms"]) / 1000.0)
        if outcome == "error":
            errors += 1

        if not retrieval_only:
            if expected == "refused":
                q_minus_total += 1
                if outcome == "refused":
                    q_minus_refused += 1
            else:
                q_plus_total += 1
                if outcome == "refused":
                    q_plus_false_refusal += 1
                elif outcome == "answered":
                    q_plus_answered += 1

        if expected != "refused":
            clauses = gold.get("required_clauses") or gold.get("required_spans") or []
            hits = res.get("hits") or []
            top_chunks = [h["chunk"] for h in hits if h.get("stage") == "top" and h.get("chunk")][:k]
            is_pc = strategy == "parent_child" or any(c.get("layer") == "child" for c in top_chunks)

            if clauses:
                recall_den += 1
                mrr_den += 1
                if is_pc:
                    parent_chunks = _select_parent_chunks(hits, k)
                    r_p, m_p = _eval_rank_list(clauses, parent_chunks, rev_map)
                    recall_sum += r_p
                    mrr_sum += m_p
                    child_den += 1
                    r_c, m_c = _eval_rank_list(clauses, top_chunks, rev_map)
                    child_recall_sum += r_c
                    child_mrr_sum += m_c
                else:
                    r_v, m_v = _eval_rank_list(clauses, top_chunks, rev_map)
                    recall_sum += r_v
                    mrr_sum += m_v

            req_rel = gold.get("required_related_revs") or gold.get("required_related_revisions") or []
            if req_rel:
                rel_den += 1
                ctx_revs = {
                    _chunk_rev_key(h["chunk"], rev_map)
                    for h in hits
                    if h.get("stage") == "context" and h.get("chunk")
                }
                rel_sum += sum(1 for rk in req_rel if str(rk) in ctx_revs) / len(req_rel)

        if not retrieval_only:
            labels = rec.get("labels") or {}
            if isinstance(labels.get("faithful_claims"), int) and isinstance(labels.get("total_claims"), int):
                faith_num += labels["faithful_claims"]
                faith_den += labels["total_claims"]
            cits = res.get("citations") or []
            if isinstance(labels.get("valid_citations"), int) and isinstance(labels.get("total_citations"), int):
                cit_ok += labels["valid_citations"]
                cit_total += labels["total_citations"]
            elif cits:
                for c in cits:
                    cit_total += 1
                    if c.get("quote") and int(c.get("end_pos", 0)) > int(c.get("start_pos", 0)):
                        cit_ok += 1

    return {
        "observations": len(obs),
        "errors": errors,
        "retrieval_only": retrieval_only,
        "recall_at_k": safe_ratio(recall_sum, recall_den),
        "mrr": safe_ratio(mrr_sum, mrr_den),
        "child_recall_at_k": safe_ratio(child_recall_sum, child_den),
        "child_mrr": safe_ratio(child_mrr_sum, child_den),
        "related_completeness": safe_ratio(rel_sum, rel_den),
        "faithfulness": safe_ratio(faith_num, faith_den),
        "citation_precision": safe_ratio(cit_ok, cit_total),
        "correct_refusal_rate": safe_ratio(q_minus_refused, q_minus_total),
        "false_refusal_rate": safe_ratio(q_plus_false_refusal, q_plus_total),
        "answered_rate_q_plus": safe_ratio(q_plus_answered, q_plus_total),
        "latency_total_s": {"p50": percentile_ceil(total_lat, 0.50), "p95": percentile_ceil(total_lat, 0.95), "count": len(total_lat)},
        "latency_search_s": {"p50": percentile_ceil(search_lat, 0.50), "p95": percentile_ceil(search_lat, 0.95), "count": len(search_lat)},
    }
