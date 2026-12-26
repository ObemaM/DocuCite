# -*- coding: utf-8 -*-
"""Сборка и валидация золотого eval-набора (48 вопросов -> gold_questions.json)."""

from collections import Counter
from pathlib import Path
import hashlib
import json
import re
import pymupdf
from docx import Document

from gold_part1 import GOLD_PART1
from gold_part2 import GOLD_PART2
from gold_part3 import GOLD_PART3

BASE_DIR = Path(__file__).resolve().parent


def extract_text(path: Path, fmt: str) -> str:
    if fmt in ("md", "txt"):
        return path.read_text(encoding="utf-8")
    if fmt == "docx":
        doc = Document(path)
        parts = [p.text for p in doc.paragraphs if p.text.strip()]
        for tbl in doc.tables:
            for row in tbl.rows:
                parts.append(" | ".join(c.text.strip() for c in row.cells))
        return "\n".join(parts)
    if fmt == "pdf":
        pdf = pymupdf.open(path)
        text = "\n".join(pg.get_text("text") for pg in pdf)
        pdf.close()
        return text
    raise ValueError(f"Unsupported format: {fmt}")


def norm_ws(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def main():
    manifest_path = BASE_DIR / "corpus_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    docs_by_key = {d["rev_key"]: d for d in manifest["documents"]}
    texts = {k: norm_ws(extract_text(BASE_DIR / d["rel_path"], d["format"])) for k, d in docs_by_key.items()}

    questions = GOLD_PART1 + GOLD_PART2 + GOLD_PART3
    assert len(questions) == 48, f"Expected 48, got {len(questions)}"
    errors = []
    for item in questions:
        for rk in item["required_related_revs"] + item["forbidden_revs"]:
            if rk not in docs_by_key:
                errors.append((item["id"], f"unknown rev_key {rk}"))
        for clause in item["required_clauses"]:
            rk = clause["rev_key"]
            if rk not in docs_by_key:
                errors.append((item["id"], f"unknown clause rev_key {rk}"))
                continue
            d = docs_by_key[rk]
            clause["source_code"] = d["source_code"]
            clause["revision_number"] = d["number"]
            anc = norm_ws(clause["anchor_text"])
            idx = texts[rk].find(anc)
            if idx < 0:
                errors.append((item["id"], f"anchor not found in {rk}: {anc}"))
            else:
                clause["norm_start_pos"] = idx
                clause["norm_end_pos"] = idx + len(anc)
    if errors:
        raise SystemExit(f"Validation failed: {errors}")

    payload = {
        "corpus_manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
        "total_questions": len(questions),
        "group_counts": dict(Counter(x["group"] for x in questions)),
        "outcome_counts": dict(Counter(x["expected_outcome"] for x in questions)),
        "refusal_subgroups": dict(Counter(x["subgroup"] for x in questions if x["group"] == "refusal")),
        "questions": questions,
    }
    out_path = BASE_DIR / "gold_questions.json"
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Gold set OK:", payload["total_questions"], payload["group_counts"], payload["outcome_counts"], payload["refusal_subgroups"])


if __name__ == "__main__":
    main()
