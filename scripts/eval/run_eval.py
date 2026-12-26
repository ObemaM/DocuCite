from __future__ import annotations

import argparse
import base64
import csv
import hashlib
import json
import platform
import random
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import psutil

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from metrics import compute_metrics  # noqa: E402


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(65536), b""):
            h.update(block)
    return h.hexdigest()


def sample_memory_mib() -> tuple[float, float | None]:
    ram = round(psutil.virtual_memory().used / (1024 * 1024), 1)
    vram: float | None = None
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
            stderr=subprocess.DEVNULL,
            timeout=2,
            text=True,
        ).strip()
        if out:
            vram = float(out.splitlines()[0].strip())
    except Exception:
        vram = None
    return ram, vram


def wait_for_build(client: httpx.Client, build_id: int, timeout_s: float = 300.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        resp = client.get(f"/builds/{build_id}")
        resp.raise_for_status()
        data = resp.json()
        if data["status"] in ("active", "failed", "retired"):
            return data
        time.sleep(0.5)
    raise TimeoutError(f"Build {build_id} did not finish within {timeout_s}s")


def load_lookup_maps(client: httpx.Client) -> tuple[dict[str, int], dict[str, int], dict[str, int], dict[int, str]]:
    cols = {c["name"]: int(c["id"]) for c in client.get("/collections").json()}
    depts = {d["name"]: int(d["id"]) for d in client.get("/departments").json()}
    vers = {v["name"]: int(v["id"]) for v in client.get("/software-versions").json()}
    rev_id_to_key: dict[int, str] = {}
    for cid in cols.values():
        sources = client.get("/sources", params={"collection_id": cid}).json()
        for src in sources:
            revs = client.get("/revisions", params={"source_id": src["id"]}).json()
            for r in revs:
                rev_id_to_key[int(r["id"])] = Path(str(r["filename"])).stem
    return cols, depts, vers, rev_id_to_key


def resolve_context(
    raw_ctx: dict[str, Any],
    cols: dict[str, int],
    depts: dict[str, int],
    vers: dict[str, int],
) -> dict[str, Any]:
    if "collection_id" in raw_ctx and "department_id" in raw_ctx and "version_id" in raw_ctx:
        return {
            "collection_id": int(raw_ctx["collection_id"]),
            "department_id": int(raw_ctx["department_id"]),
            "version_id": int(raw_ctx["version_id"]),
            "as_of": str(raw_ctx["as_of"]),
        }
    return {
        "collection_id": cols[str(raw_ctx["collection"])],
        "department_id": depts[str(raw_ctx["department"])],
        "version_id": vers[str(raw_ctx["software_version"])],
        "as_of": str(raw_ctx["as_of"]),
    }


def run_experiment(args: argparse.Namespace) -> dict[str, Any]:
    gold_path = Path(args.gold).resolve()
    if not gold_path.is_file():
        raise FileNotFoundError(f"Gold dataset not found: {gold_path}")
    gold_data = json.loads(gold_path.read_text(encoding="utf-8"))
    questions: list[dict[str, Any]] = gold_data if isinstance(gold_data, list) else gold_data.get("questions", [])
    if not questions:
        raise ValueError("Gold dataset contains no questions")

    client = httpx.Client(base_url=args.api_url.rstrip("/"), timeout=args.timeout)
    login_resp = client.post("/auth/login", json={"email": args.email, "password": args.password})
    login_resp.raise_for_status()
    client.headers["Authorization"] = f"Bearer {login_resp.json()['access_token']}"

    cols, depts, vers, rev_id_to_key = load_lookup_maps(client)
    resolved_contexts = [resolve_context(q["context"], cols, depts, vers) for q in questions]
    used_collection_ids = sorted({ctx["collection_id"] for ctx in resolved_contexts})

    build_ids: dict[int, int] = {}
    if args.reindex:
        models_list = client.get("/models").json()
        emb_model = next((m for m in models_list if m["name"] == args.embedding_model and m["kind"] == "embedding"), None)
        gen_model = next((m for m in models_list if m["name"] == args.generator_model and m["kind"] == "generation"), None)
        if not emb_model or not gen_model:
            raise RuntimeError(f"Required models not found: emb={args.embedding_model}, gen={args.generator_model}")
        prof_name = f"eval-{args.strategy}-{args.window_size}-{args.overlap}-{args.embedding_model[:20]}-{int(time.time())}"
        prof_resp = client.post(
            "/profiles",
            json={
                "name": prof_name[:150],
                "strategy": args.strategy,
                "window_size": args.window_size,
                "overlap": args.overlap,
                "parent_size": args.parent_size,
                "embedding_model_id": emb_model["id"],
                "tokenizer": "docucite-unicode-v1",
            },
        )
        prof_resp.raise_for_status()
        prof_id = prof_resp.json()["id"]
        for cid in used_collection_ids:
            client.put(
                f"/collections/{cid}/settings",
                json={"profile_id": prof_id, "generator_id": gen_model["id"]},
            ).raise_for_status()
            b_resp = client.post(f"/collections/{cid}/builds")
            b_resp.raise_for_status()
            build_info = wait_for_build(client, b_resp.json()["id"])
            build_ids[cid] = int(build_info["id"])

    if not build_ids:
        for cid in used_collection_ids:
            collection = client.get(f"/collections/{cid}").raise_for_status().json()
            build_ids[cid] = collection["active_build_id"]

    eval_headers = {
        "X-Eval-Prefilter": "true" if args.prefilter else "false",
        "X-Eval-Graph": "true" if args.graph else "false",
        "X-Eval-Prompt": args.prompt,
        "X-Eval-Retrieval-Only": "true" if args.retrieval_only else "false",
    }

    rng = random.Random(args.seed)
    started_at = datetime.now(timezone.utc).isoformat()
    order_indices = list(range(len(questions)))
    rng.shuffle(order_indices)

    records: list[dict[str, Any]] = []
    ordinal = 0

    for w_idx in range(min(args.warmup, len(order_indices))):
        q_idx = order_indices[w_idx]
        ordinal += 1
        req_body = {"question": questions[q_idx]["question"], "context": resolved_contexts[q_idx], "mode": args.mode}
        res = client.post("/queries", json=req_body, headers=eval_headers).json()
        ram, vram = sample_memory_mib()
        records.append({
            "ordinal": ordinal, "warmup": True, "request": req_body, "gold": questions[q_idx],
            "candidates": [], "expanded": [], "intervals": [], "raw_output": None,
            "result": res, "ram_mib": ram, "vram_mib": vram, "labels": {},
        })

    for rep in range(1, args.repeats + 1):
        for q_idx in order_indices:
            ordinal += 1
            req_body = {"question": questions[q_idx]["question"], "context": resolved_contexts[q_idx], "mode": args.mode}
            res = client.post("/queries", json=req_body, headers=eval_headers).json()
            ram, vram = sample_memory_mib()
            top_cids = [h["chunk"]["id"] for h in res.get("hits", []) if h.get("stage") == "top"]
            ctx_cids = [h["chunk"]["id"] for h in res.get("hits", []) if h.get("stage") == "context"]
            records.append({
                "ordinal": ordinal, "repeat": rep, "warmup": False, "request": req_body, "gold": questions[q_idx],
                "candidates": top_cids, "expanded": ctx_cids, "intervals": ctx_cids,
                "raw_output": res.get("answer"), "result": res,
                "ram_mib": ram, "vram_mib": vram, "labels": questions[q_idx].get("labels", {}),
            })

    summary = compute_metrics(
        records,
        k=args.top_k,
        strategy=args.strategy,
        rev_id_to_key=rev_id_to_key,
        retrieval_only=args.retrieval_only,
    )
    manifest = {
        "corpus": {"collection_ids": used_collection_ids},
        "gold": {"path": gold_path.name, "sha256": sha256_file(gold_path), "count": len(questions)},
        "seed": args.seed,
        "order": order_indices,
        "code_version": args.code_version,
        "environment": {"python": platform.python_version(), "os": platform.platform()},
        "build_id": build_ids or None,
        "profile": {
            "strategy": args.strategy, "window_size": args.window_size,
            "overlap": args.overlap, "parent_size": args.parent_size,
        },
        "models": {"embedding": args.embedding_model, "generation": args.generator_model},
        "mode": args.mode,
        "prefilter": args.prefilter,
        "graph": args.graph,
        "prompt": args.prompt,
        "parameters": {
            "k": args.top_k, "repeats": args.repeats, "warmup": args.warmup,
            "temperature": 0.0, "retrieval_only": args.retrieval_only,
        },
    }

    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    run_name = args.run_name or f"{args.axis}-{args.mode}-{args.strategy}-{int(time.time())}"
    manifest_bytes = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
    results_bytes = "\n".join(json.dumps(r, ensure_ascii=False) for r in records).encode("utf-8")

    (out_dir / f"{run_name}_manifest.json").write_bytes(manifest_bytes)
    (out_dir / f"{run_name}_results.jsonl").write_bytes(results_bytes)
    (out_dir / f"{run_name}_summary.json").write_text(
        json.dumps({"run_name": run_name, "metrics": summary}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    csv_path = out_dir / f"{run_name}_summary.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["run_name", "axis", "mode", "strategy", "prefilter", "graph", "prompt", "retrieval_only",
                     "recall_at_k", "mrr", "child_recall_at_k", "related_completeness",
                     "citation_precision", "correct_refusal_rate", "p50_total_s", "p95_total_s", "errors"])
        w.writerow([
            run_name, args.axis, args.mode, args.strategy, args.prefilter, args.graph, args.prompt, args.retrieval_only,
            summary["recall_at_k"]["value"], summary["mrr"]["value"], summary["child_recall_at_k"]["value"],
            summary["related_completeness"]["value"], summary["citation_precision"]["value"],
            summary["correct_refusal_rate"]["value"], summary["latency_total_s"]["p50"],
            summary["latency_total_s"]["p95"], summary["errors"],
        ])

    if args.save_run:
        save_resp = client.post(
            "/runs",
            json={
                "name": run_name[:150],
                "started_at": started_at,
                "manifest": base64.b64encode(manifest_bytes).decode("ascii"),
                "results": base64.b64encode(results_bytes).decode("ascii"),
            },
        )
        save_resp.raise_for_status()
        summary["saved_run_id"] = save_resp.json()["id"]

    return summary


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="DocuCite RAG 4-axis experiment runner")
    p.add_argument("--api-url", default="http://localhost:8000/api/v1")
    p.add_argument("--email", default="admin@docucite.local")
    p.add_argument("--password", default="AdminPass2026!")
    p.add_argument("--gold", default="../../tests/corpus/gold_questions.json")
    p.add_argument("--axis", choices=["search", "chunking", "models", "prompt"], default="search")
    p.add_argument("--mode", choices=["bm25", "dense", "hybrid", "hybrid_rerank"], default="hybrid")
    p.add_argument("--strategy", choices=["fixed_size", "recursive_sentence", "heading_aware", "parent_child"], default="fixed_size")
    p.add_argument("--window-size", type=int, default=256)
    p.add_argument("--overlap", type=int, default=32)
    p.add_argument("--parent-size", type=int, default=768)
    p.add_argument("--embedding-model", default="text-embedding-qwen3-embedding-0.6b")
    p.add_argument("--generator-model", default="qwen3.8-9b-distill-uncensored-heretic")
    p.add_argument("--prefilter", action="store_true", default=True)
    p.add_argument("--no-prefilter", dest="prefilter", action="store_false")
    p.add_argument("--graph", action="store_true", default=True)
    p.add_argument("--no-graph", dest="graph", action="store_false")
    p.add_argument("--prompt", choices=["strict", "baseline", "basic"], default="strict")
    p.add_argument("--retrieval-only", action="store_true", default=False)
    p.add_argument("--top-k", type=int, default=5)
    p.add_argument("--warmup", type=int, default=3)
    p.add_argument("--repeats", type=int, default=3)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--timeout", type=float, default=90.0)
    p.add_argument("--reindex", action="store_true")
    p.add_argument("--save-run", action="store_true")
    p.add_argument("--run-name", default="")
    p.add_argument("--code-version", default="1.0.0")
    p.add_argument("--output-dir", default="results")
    return p


if __name__ == "__main__":
    result = run_experiment(build_parser().parse_args())
    print(json.dumps(result, ensure_ascii=False, indent=2))
