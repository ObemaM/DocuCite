# -*- coding: utf-8 -*-
"""Автотесты чёрного ящика API: импорт 4 форматов, 4 стратегии чанкинга, RAG, цитаты, отказ, 3 отчёта."""

import json
import httpx
import pytest
from conftest import auth_headers, b64_bytes, wait_build


def test_batch_import_four_formats_and_reject_invalid(
    http_client: httpx.Client, admin_token: str, unique_suffix: str, sample_corpus_files: dict, invalid_files: dict
):
    hdr = auth_headers(admin_token)
    depts = http_client.get("/departments", headers=hdr).json()
    vers = http_client.get("/software-versions", headers=hdr).json()
    col_id = http_client.post("/collections", headers=hdr, json={"name": f"Imp-{unique_suffix}"}).json()["id"]
    src_id = http_client.post("/sources", headers=hdr, json={"collection_id": col_id, "name": f"Имп-{unique_suffix}"}).json()["id"]
    scope = [{"department_id": depts[0]["id"], "version_id": vers[0]["id"]}]

    files_payload, manifest = [], []
    for idx, (fmt, path) in enumerate(sample_corpus_files.items(), start=1):
        files_payload.append(("files", (path.name, path.read_bytes(), "application/octet-stream")))
        manifest.append({"source_id": src_id, "number": f"imp-{idx}", "valid_from": "2027-01-01", "valid_to": None, "scopes": scope})
    for idx, bad_key in enumerate(("exe", "corrupt_pdf"), start=10):
        bp = invalid_files[bad_key]
        files_payload.append(("files", (bp.name, bp.read_bytes(), "application/octet-stream")))
        manifest.append({"source_id": src_id, "number": f"bad-{idx}", "valid_from": "2027-01-01", "valid_to": None, "scopes": scope})

    r = http_client.post("/imports", headers=hdr, files=files_payload, data={"manifest": json.dumps(manifest)})
    assert r.status_code == 200, r.text
    results = r.json()
    assert len(results) == 6
    imported = [x for x in results if "revision" in x]
    rejected = [x for x in results if "error" in x]
    assert len(imported) == 4 and len(rejected) == 2


@pytest.mark.parametrize("strategy", ["fixed_size", "recursive_sentence", "heading_aware", "parent_child"])
def test_chunking_strategies_profiles_and_reindex(http_client: httpx.Client, admin_token: str, unique_suffix: str, strategy: str):
    hdr = auth_headers(admin_token)
    models = http_client.get("/models", headers=hdr).json()
    emb = next((m for m in models if m["kind"] == "embedding" and m["available"]), None)
    gen = next((m for m in models if m["kind"] == "generation" and m["available"]), None)
    if not emb or not gen:
        pytest.skip("LM Studio embedding/generation models unavailable")
    prof = http_client.post("/profiles", headers=hdr, json={
        "name": f"QA-{strategy}-{unique_suffix}", "strategy": strategy,
        "window_size": 256, "overlap": 32, "parent_size": 768,
        "embedding_model_id": emb["id"], "tokenizer": "cl100k_base",
    })
    assert prof.status_code == 201, prof.text
    prof_id = prof.json()["id"]
    cols = http_client.get("/collections", headers=hdr).json()
    if not cols:
        pytest.skip("No seeded collections to reindex")
    col_id = cols[0]["id"]
    assert http_client.put(f"/collections/{col_id}/settings", headers=hdr, json={"profile_id": prof_id, "generator_id": gen["id"]}).status_code == 200
    b = http_client.post(f"/collections/{col_id}/builds", headers=hdr)
    assert b.status_code == 202
    final = wait_build(http_client, admin_token, b.json()["id"])
    assert final["status"] == "active" and final["progress"] == 100


def test_rag_query_citations_followup_refusal_and_feedback(http_client: httpx.Client, admin_token: str, gold_questions: dict):
    hdr = auth_headers(admin_token)
    cols = http_client.get("/collections", headers=hdr).json()
    depts = http_client.get("/departments", headers=hdr).json()
    vers = http_client.get("/software-versions", headers=hdr).json()
    active_col = next((c for c in cols if c["name"] == "Заявки" and c.get("active_build_id")), None)
    if active_col is None:
        active_col = next((c for c in cols if c.get("active_build_id")), None)
    if not (active_col and depts and vers):
        pytest.skip("Loaded corpus with active index required (run load_corpus.py first)")
    dept = next((d for d in depts if d["name"] == "Центральный офис"), depts[0])
    ver = next((v for v in vers if v["name"] == "2.1"), vers[0])
    ctx = {"collection_id": active_col["id"], "department_id": dept["id"], "version_id": ver["id"], "as_of": "2027-02-15"}
    # 1. Разрешимый вопрос + проверка цитаты и оригинала (FR-10, FR-12)
    q1 = http_client.post("/queries", headers=hdr, json={"question": gold_questions["questions"][0]["question"], "context": ctx, "mode": "hybrid"})
    if q1.status_code == 503:
        pytest.skip("LM Studio offline (503 verified separately)")
    assert q1.status_code == 200
    res1 = q1.json()
    assert res1["outcome"] in ("answered", "refused", "error")
    if res1["outcome"] == "answered":
        cit = res1["citations"][0]
        doc = http_client.get(f"/revisions/{cit['revision']['id']}/text", headers=hdr, params={"query_id": res1["id"]})
        assert doc.status_code == 200 and cit["quote"] in doc.json()["body"]
        assert http_client.get(f"/chunks/{cit['chunk']['id']}", headers=hdr, params={"query_id": res1["id"]}).status_code == 200
        assert http_client.get(f"/revisions/{cit['revision']['id']}/original", headers=hdr, params={"query_id": res1["id"]}).status_code == 200
    # 2. Уточнение наследует контекст (FR-09)
    q2 = http_client.post("/queries", headers=hdr, json={"previous_id": res1["id"], "question": "Уточни норматив времени реакции."})
    assert q2.status_code == 200 and q2.json()["context"] == ctx
    # 3. Отрицательная оценка требует reason (FR-14; при outcome=error ожидается 409)
    if res1["outcome"] != "error":
        assert http_client.put(f"/queries/{res1['id']}/feedback", headers=hdr, json={"positive": False}).status_code == 422
        assert http_client.put(f"/queries/{res1['id']}/feedback", headers=hdr, json={"positive": False, "reason": "incomplete", "comment": "Нет примера"}).status_code == 200
    else:
        assert http_client.put(f"/queries/{res1['id']}/feedback", headers=hdr, json={"positive": False, "reason": "other"}).status_code == 409
    # 4. Вопрос без основания -> честный отказ, не 503 (FR-13)
    q_ref = http_client.post("/queries", headers=hdr, json={"question": "Каков порядок компенсации корпоративного роуминга и мобильной связи?", "context": ctx, "mode": "hybrid"})
    assert q_ref.status_code == 200 and q_ref.json()["outcome"] == "refused" and q_ref.json()["reason"] == "insufficient"


@pytest.mark.parametrize("report", ["gaps", "requests", "validity"])
@pytest.mark.parametrize("fmt", ["json", "xlsx", "csv"])
def test_reports_three_types_and_formats(http_client: httpx.Client, admin_token: str, report: str, fmt: str):
    hdr = auth_headers(admin_token)
    depts = http_client.get("/departments", headers=hdr).json()
    cols = http_client.get("/collections", headers=hdr).json()
    if not (depts and cols):
        pytest.skip("Seeded department/collection required")
    if report == "validity":
        params = {"collection_id": cols[0]["id"], "as_of": "2027-02-15", "format": fmt}
    else:
        params = {"start": "2027-01-01", "end": "2027-04-01", "department_id": depts[0]["id"], "format": fmt}
    r1 = http_client.get(f"/reports/{report}", headers=hdr, params=params)
    r2 = http_client.get(f"/reports/{report}", headers=hdr, params=params)
    assert r1.status_code == 200 and r2.status_code == 200
    if fmt == "json":
        assert isinstance(r1.json(), list) and r1.json() == r2.json()
    elif fmt == "csv":
        body1 = r1.text.lstrip("\ufeff")
        body2 = r2.text.lstrip("\ufeff")
        assert body1 == body2 and len(body1.splitlines()) >= 1 and "," in body1.splitlines()[0]
    else:
        assert r1.content[:2] == b"PK" and len(r1.content) > 100


def test_experiment_runs_save_and_read(http_client: httpx.Client, admin_token: str, unique_suffix: str):
    hdr = auth_headers(admin_token)
    manifest_obj = {
        "corpus": "corpus_manifest.json", "gold": "gold_questions.json", "seed": 42,
        "order": ["Q01"], "code_version": "phase4-qa", "environment": "windows-rtx4060ti",
        "build_id": 1, "profile": "default-fixed-256",
        "models": {"embedding": "text-embedding-qwen3-embedding-0.6b", "generation": "qwen3.8-9b-distill-uncensored-heretic"},
        "mode": "hybrid", "prefilter": True, "graph": True, "prompt": "strict",
        "parameters": {"s": 256, "o": 32, "p": 768, "m": 20, "h": 10, "k": 5, "temperature": 0},
    }
    results_jsonl = json.dumps({"qid": "Q01", "outcome": "answered", "search_ms": 45, "total_ms": 1820}, ensure_ascii=False) + "\n"
    payload = {
        "name": f"Run-{unique_suffix}", "started_at": "2027-03-01T10:00:00+05:00",
        "manifest": b64_bytes(json.dumps(manifest_obj, ensure_ascii=False).encode("utf-8")),
        "results": b64_bytes(results_jsonl.encode("utf-8")),
    }
    c = http_client.post("/runs", headers=hdr, json=payload)
    assert c.status_code == 201
    rid = c.json()["id"]
    assert http_client.get("/runs", headers=hdr).status_code == 200
    g = http_client.get(f"/runs/{rid}", headers=hdr)
    assert g.status_code == 200 and g.json()["name"] == payload["name"]
