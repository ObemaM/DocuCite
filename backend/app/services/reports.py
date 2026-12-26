from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any

import psycopg

from app.core.config import get_settings
from app.core.errors import ApiError
from app.services.access import perm_day_cutoff

WS_RE = re.compile(r"\s+")

GAPS_HEADERS = [
    "query_id",
    "asked_at",
    "context.collection_id",
    "context.department_id",
    "context.version_id",
    "context.as_of",
    "question",
    "insufficient",
    "incomplete",
    "comment",
]

REQUESTS_HEADERS = [
    "context.collection_id",
    "context.department_id",
    "context.version_id",
    "context.as_of",
    "normalized_question",
    "frequency",
    "repeats",
    "refusals",
    "errors",
    "refusal_reasons",
    "error_reasons",
]

VALIDITY_HEADERS = [
    "revision_id",
    "source",
    "number",
    "department_id",
    "version_id",
    "state",
    "superseded_by",
]


def _period_bounds(start: date, end: date) -> tuple[datetime, datetime]:
    if end <= start:
        raise ApiError(422, "invalid_period", "Дата end должна быть строго позже start.", field="end")
    tz = get_settings().tz
    return (
        datetime(start.year, start.month, start.day, tzinfo=tz),
        datetime(end.year, end.month, end.day, tzinfo=tz),
    )


async def build_gaps_report(
    conn: psycopg.AsyncConnection,
    start: date,
    end: date,
    department_id: int,
) -> list[dict[str, Any]]:
    start_dt, end_dt = _period_bounds(start, end)
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT q.id, q.asked_at, q.collection_id, q.department_id, q.version_id, q.as_of,
                   q.question,
                   (q.outcome = 'refused' AND q.reason = 'insufficient') AS insufficient,
                   (f.reason = 'incomplete') AS incomplete,
                   f.comment
            FROM queries q
            LEFT JOIN feedback f ON f.query_id = q.id
            WHERE q.department_id = %s
              AND q.asked_at >= %s AND q.asked_at < %s
              AND ((q.outcome = 'refused' AND q.reason = 'insufficient') OR f.reason = 'incomplete')
            ORDER BY q.asked_at ASC, q.id ASC
            """,
            (department_id, start_dt, end_dt),
        )
        rows = await cur.fetchall()

    return [
        {
            "query_id": int(r[0]),
            "asked_at": r[1].isoformat(),
            "context": {
                "collection_id": int(r[2]),
                "department_id": int(r[3]),
                "version_id": int(r[4]),
                "as_of": r[5].isoformat(),
            },
            "question": str(r[6]),
            "insufficient": bool(r[7]),
            "incomplete": bool(r[8]),
            "comment": r[9],
        }
        for r in rows
    ]


async def build_requests_report(
    conn: psycopg.AsyncConnection,
    start: date,
    end: date,
    department_id: int,
) -> list[dict[str, Any]]:
    start_dt, end_dt = _period_bounds(start, end)
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT id, asked_at, collection_id, department_id, version_id, as_of,
                   question, outcome, reason
            FROM queries
            WHERE department_id = %s
              AND asked_at >= %s AND asked_at < %s
            ORDER BY asked_at ASC, id ASC
            """,
            (department_id, start_dt, end_dt),
        )
        rows = await cur.fetchall()

    groups: dict[tuple[int, int, int, str, str], dict[str, Any]] = {}
    for _qid, _asked, cid, did, vid, as_of, question, outcome, reason in rows:
        norm_q = WS_RE.sub(" ", str(question).strip().lower())
        as_of_iso = as_of.isoformat()
        key = (int(cid), int(did), int(vid), as_of_iso, norm_q)
        grp = groups.get(key)
        if grp is None:
            grp = {
                "context": {
                    "collection_id": int(cid),
                    "department_id": int(did),
                    "version_id": int(vid),
                    "as_of": as_of_iso,
                },
                "normalized_question": norm_q,
                "frequency": 0,
                "repeats": 0,
                "refusals": 0,
                "errors": 0,
                "refusal_reasons": [],
                "error_reasons": [],
            }
            groups[key] = grp
        grp["frequency"] += 1
        if outcome == "refused":
            grp["refusals"] += 1
            if reason:
                grp["refusal_reasons"].append(str(reason))
        elif outcome == "error":
            grp["errors"] += 1
            if reason:
                grp["error_reasons"].append(str(reason))

    result: list[dict[str, Any]] = []
    for grp in groups.values():
        grp["repeats"] = grp["frequency"] - 1
        if grp["frequency"] >= 2 or grp["refusals"] > 0 or grp["errors"] > 0:
            result.append(grp)

    result.sort(
        key=lambda g: (
            g["normalized_question"],
            g["context"]["collection_id"],
            g["context"]["department_id"],
            g["context"]["version_id"],
            g["context"]["as_of"],
        )
    )
    return result


async def build_validity_report(
    conn: psycopg.AsyncConnection,
    collection_id: int,
    as_of: date,
) -> list[dict[str, Any]]:
    cutoff = perm_day_cutoff(as_of)
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT r.id, s.name, r.number, r.valid_from, r.valid_to,
                   (SELECT rs.status FROM revision_states rs
                    WHERE rs.revision_id = r.id AND rs.effective_at < %s
                    ORDER BY rs.effective_at DESC LIMIT 1) AS st
            FROM revisions r
            JOIN sources s ON s.id = r.source_id
            WHERE s.collection_id = %s
            """,
            (cutoff, collection_id),
        )
        revs = await cur.fetchall()
        rev_ids = [int(r[0]) for r in revs]
        if not rev_ids:
            return []

        await cur.execute(
            "SELECT revision_id, department_id, version_id FROM revision_scopes WHERE revision_id = ANY(%s)",
            (rev_ids,),
        )
        scopes_map: dict[int, list[tuple[int, int]]] = {}
        for rid, did, vid in await cur.fetchall():
            scopes_map.setdefault(int(rid), []).append((int(did), int(vid)))

        await cur.execute(
            """
            SELECT rel.to_id, rel.from_id, sc_f.department_id, sc_f.version_id
            FROM relations rel
            JOIN revisions rf ON rf.id = rel.from_id
            JOIN revision_scopes sc_f ON sc_f.revision_id = rel.from_id
            WHERE rel.kind = 'supersedes'
              AND rel.to_id = ANY(%s)
              AND rf.valid_from <= %s
              AND EXISTS (
                  SELECT 1 FROM revision_states rs
                  WHERE rs.revision_id = rf.id AND rs.status = 'published' AND rs.effective_at < %s
              )
            ORDER BY rel.from_id ASC
            """,
            (rev_ids, as_of, cutoff),
        )
        sup_map: dict[tuple[int, int, int], list[int]] = {}
        for to_id, from_id, did, vid in await cur.fetchall():
            key = (int(to_id), int(did), int(vid))
            lst = sup_map.setdefault(key, [])
            if int(from_id) not in lst:
                lst.append(int(from_id))

    out: list[dict[str, Any]] = []
    for rid, src_name, number, v_from, v_to, st in revs:
        status = str(st) if st is not None else "draft"
        pairs = sorted(scopes_map.get(int(rid), []))
        if not pairs:
            out.append(
                {
                    "revision_id": int(rid),
                    "source": str(src_name),
                    "number": str(number),
                    "department_id": None,
                    "version_id": None,
                    "state": "draft",
                    "superseded_by": [],
                }
            )
            continue

        for did, vid in pairs:
            sup_by = sorted(sup_map.get((int(rid), did, vid), []))
            if status == "draft":
                state = "draft"
            elif status == "cancelled" or sup_by:
                state = "cancelled"
            elif status == "archived":
                state = "archived"
            elif as_of < v_from:
                state = "future"
            elif v_to is not None and as_of >= v_to:
                state = "expired"
            else:
                state = "active"
            out.append(
                {
                    "revision_id": int(rid),
                    "source": str(src_name),
                    "number": str(number),
                    "department_id": did,
                    "version_id": vid,
                    "state": state,
                    "superseded_by": sup_by,
                }
            )

    out.sort(
        key=lambda r: (
            r["source"],
            r["number"],
            r["department_id"] if r["department_id"] is not None else -1,
            r["version_id"] if r["version_id"] is not None else -1,
        )
    )
    return out
