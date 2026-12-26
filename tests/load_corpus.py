# -*- coding: utf-8 -*-
"""Загрузчик синтетического корпуса (36 документов, 14 связей, права, индексация) через REST API."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
import argparse
import json
import os
import time
import httpx

CORPUS_DIR = Path(__file__).resolve().parent / "corpus"
API_URL = os.getenv("DOCUCITE_API_URL", "http://127.0.0.1:8000/api/v1").rstrip("/")
ADMIN_EMAIL = os.getenv("DOCUCITE_ADMIN_EMAIL") or os.getenv("SEED_ADMIN_EMAIL", "admin@docucite.local")
ADMIN_PASS = os.getenv("DOCUCITE_ADMIN_PASS") or os.getenv("SEED_ADMIN_PASSWORD", "AdminPass2026!")
PERM_TZ = timezone(timedelta(hours=5))


def ensure_named(client: httpx.Client, hdr: dict, path: str, names: list[str]) -> dict[str, int]:
    existing = {x["name"]: x["id"] for x in client.get(path, headers=hdr).raise_for_status().json()}
    for name in names:
        if name not in existing:
            r = client.post(path, headers=hdr, json={"name": name})
            r.raise_for_status()
            existing[name] = r.json()["id"]
    return existing


def ensure_sources(client: httpx.Client, hdr: dict, col_ids: dict[str, int], docs: list[dict]) -> dict[tuple[str, str], int]:
    src_ids: dict[tuple[str, str], int] = {}
    for col_name, cid in col_ids.items():
        for s in client.get("/sources", headers=hdr, params={"collection_id": cid}).raise_for_status().json():
            src_ids[(col_name, s["name"])] = s["id"]
    for d in docs:
        key = (d["collection"], d["source_name"])
        if key not in src_ids:
            r = client.post("/sources", headers=hdr, json={"collection_id": col_ids[d["collection"]], "name": d["source_name"]})
            r.raise_for_status()
            src_ids[key] = r.json()["id"]
    return src_ids


def monotonic_iso(target_iso: str, offset_sec: int = 1) -> str:
    dt = datetime.fromisoformat(target_iso)
    floor = datetime.now(PERM_TZ) + timedelta(seconds=offset_sec)
    return (dt if dt > floor else floor).isoformat()


def wait_build(client: httpx.Client, hdr: dict, build_id: int, timeout_s: float = 180.0) -> dict:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        body = client.get(f"/builds/{build_id}", headers=hdr).raise_for_status().json()
        if body["status"] in ("active", "failed", "retired"):
            return body
        time.sleep(0.5)
    raise TimeoutError(f"Build {build_id} timed out after {timeout_s}s")


def load_corpus(api_url: str = API_URL, reindex: bool = True) -> dict:
    manifest = json.loads((CORPUS_DIR / "corpus_manifest.json").read_text(encoding="utf-8"))
    with httpx.Client(base_url=api_url, timeout=120.0) as client:
        tok = client.post("/auth/login", json={"email": ADMIN_EMAIL, "password": ADMIN_PASS}).raise_for_status().json()["access_token"]
        hdr = {"Authorization": f"Bearer {tok}"}

        dept_ids = ensure_named(client, hdr, "/departments", manifest["departments"])
        ver_ids = ensure_named(client, hdr, "/software-versions", manifest["software_versions"])
        col_ids = ensure_named(client, hdr, "/collections", manifest["collections"])
        src_ids = ensure_sources(client, hdr, col_ids, manifest["documents"])

        # 1. Существующие редакции (идемпотентность) + импорт недостающих партиями <= 20
        rev_ids: dict[str, int] = {}
        existing_revs: dict[tuple[int, str], dict] = {}
        for sid in set(src_ids.values()):
            for rev in client.get("/revisions", headers=hdr, params={"source_id": sid}).raise_for_status().json():
                existing_revs[(sid, rev["number"])] = rev

        to_import = []
        for d in manifest["documents"]:
            sid = src_ids[(d["collection"], d["source_name"])]
            if (sid, d["number"]) in existing_revs:
                rev_ids[d["rev_key"]] = existing_revs[(sid, d["number"])]["id"]
            else:
                to_import.append(d)

        for start in range(0, len(to_import), 18):
            chunk = to_import[start:start + 18]
            files_part, meta_part = [], []
            for d in chunk:
                fpath = CORPUS_DIR / d["rel_path"]
                files_part.append(("files", (fpath.name, fpath.read_bytes(), "application/octet-stream")))
                meta_part.append({
                    "source_id": src_ids[(d["collection"], d["source_name"])], "number": d["number"],
                    "valid_from": d["valid_from"], "valid_to": d["valid_to"],
                    "scopes": [{"department_id": dept_ids[s["department"]], "version_id": ver_ids[s["software_version"]]} for s in d["scopes"]],
                })
            res = client.post("/imports", headers=hdr, files=files_part, data={"manifest": json.dumps(meta_part)}).raise_for_status().json()
            for d, item in zip(chunk, res):
                assert "revision" in item, f"Import failed for {d['rev_key']}: {item}"
                rev_ids[d["rev_key"]] = item["revision"]["id"]

        # 2. Связи редакций создаём до публикации, чтобы validate_publish_rules видел supersedes
        rel_created = 0
        for rel in manifest["relations"]:
            r = client.post("/relations", headers=hdr, json={
                "from_id": rev_ids[rel["from_rev_key"]], "to_id": rev_ids[rel["to_rev_key"]], "kind": rel["kind"],
            })
            if r.status_code == 201:
                rel_created += 1
            elif r.status_code != 409:
                r.raise_for_status()

        # 3. Публикация (и архивирование для archived-редакций)
        for d in manifest["documents"]:
            rid = rev_ids[d["rev_key"]]
            cur = client.get(f"/revisions/{rid}", headers=hdr).raise_for_status().json()["status"]
            if cur == "draft":
                pub_at = f"{d['valid_from']}T00:00:00+05:00" if d["status"] == "archived" else d["effective_at"]
                client.post(f"/revisions/{rid}/states", headers=hdr, json={"status": "published", "effective_at": monotonic_iso(pub_at, 1)}).raise_for_status()
                cur = "published"
            if d["status"] == "archived" and cur == "published":
                client.post(f"/revisions/{rid}/states", headers=hdr, json={"status": "archived", "effective_at": monotonic_iso(d["effective_at"], 3)}).raise_for_status()

        # 4. Права access_grants для editor и employee на все 3 коллекции
        users = client.get("/users", headers=hdr).raise_for_status().json()
        for u in users:
            if u["role"] in ("editor", "employee"):
                for cid in col_ids.values():
                    client.put(f"/grants/{u['id']}/{cid}", headers=hdr).raise_for_status()

        # 5. Назначение профиля и генератора + сборка индексов до active
        builds = {}
        if reindex:
            profiles = client.get("/profiles", headers=hdr).raise_for_status().json()
            models = client.get("/models", headers=hdr).raise_for_status().json()
            gen = next(m for m in models if m["kind"] == "generation")
            prof = profiles[0]
            for cname, cid in col_ids.items():
                client.put(f"/collections/{cid}/settings", headers=hdr, json={"profile_id": prof["id"], "generator_id": gen["id"]}).raise_for_status()
                b = client.post(f"/collections/{cid}/builds", headers=hdr).raise_for_status().json()
                builds[cname] = wait_build(client, hdr, b["id"])["status"]

    summary = {"documents": len(rev_ids), "relations_created": rel_created, "collections": len(col_ids), "builds": builds}
    print("Corpus load complete:", summary)
    return summary


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Load 36-doc corpus into DocuCite RAG API")
    ap.add_argument("--api-url", default=API_URL)
    ap.add_argument("--no-reindex", action="store_true")
    args = ap.parse_args()
    load_corpus(api_url=args.api_url, reindex=not args.no_reindex)
