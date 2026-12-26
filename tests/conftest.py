# -*- coding: utf-8 -*-
"""Общие фикстуры pytest для чёрного ящика REST API DocuCite RAG (openapi.yaml)."""

from pathlib import Path
import base64
import json
import os
import time
import httpx
import pytest

CORPUS_DIR = Path(__file__).resolve().parent / "corpus"
API_URL = os.getenv("DOCUCITE_API_URL", "http://127.0.0.1:8000/api/v1").rstrip("/")
TIMEOUT = float(os.getenv("DOCUCITE_HTTP_TIMEOUT", "65.0"))

CREDS = {
    "admin": (
        os.getenv("DOCUCITE_ADMIN_EMAIL") or os.getenv("SEED_ADMIN_EMAIL", "admin@docucite.local"),
        os.getenv("DOCUCITE_ADMIN_PASS") or os.getenv("SEED_ADMIN_PASSWORD", "AdminPass2026!"),
    ),
    "editor": (
        os.getenv("DOCUCITE_EDITOR_EMAIL") or os.getenv("SEED_EDITOR_EMAIL", "editor@docucite.local"),
        os.getenv("DOCUCITE_EDITOR_PASS") or os.getenv("SEED_EDITOR_PASSWORD", "EditorPass2026!"),
    ),
    "employee": (
        os.getenv("DOCUCITE_EMP_EMAIL") or os.getenv("SEED_EMPLOYEE_EMAIL", "employee@docucite.local"),
        os.getenv("DOCUCITE_EMP_PASS") or os.getenv("SEED_EMPLOYEE_PASSWORD", "EmployeePass2026!"),
    ),
}


def b64_bytes(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(scope="session")
def api_url() -> str:
    return API_URL


@pytest.fixture(scope="session")
def http_client(api_url: str):
    with httpx.Client(base_url=api_url, timeout=TIMEOUT) as client:
        yield client


@pytest.fixture(scope="session")
def corpus_manifest() -> dict:
    return json.loads((CORPUS_DIR / "corpus_manifest.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def gold_questions() -> dict:
    return json.loads((CORPUS_DIR / "gold_questions.json").read_text(encoding="utf-8"))


def _login(client: httpx.Client, role: str) -> dict:
    email, password = CREDS[role]
    resp = client.post("/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, f"Login failed for {role}: {resp.status_code} {resp.text}"
    return resp.json()


@pytest.fixture(scope="session")
def admin_token(http_client: httpx.Client) -> str:
    return _login(http_client, "admin")["access_token"]


@pytest.fixture(scope="session")
def editor_token(http_client: httpx.Client) -> str:
    return _login(http_client, "editor")["access_token"]


@pytest.fixture(scope="session")
def employee_token(http_client: httpx.Client) -> str:
    return _login(http_client, "employee")["access_token"]


@pytest.fixture
def unique_suffix() -> str:
    return str(int(time.time() * 1000))


@pytest.fixture
def sample_corpus_files(corpus_manifest: dict) -> dict[str, Path]:
    picked = {}
    for doc in corpus_manifest["documents"]:
        if doc["format"] not in picked:
            picked[doc["format"]] = CORPUS_DIR / doc["rel_path"]
        if len(picked) == 4:
            break
    return picked


@pytest.fixture
def invalid_files(tmp_path: Path) -> dict[str, Path]:
    exe_file = tmp_path / "payload.exe"
    exe_file.write_bytes(b"MZ\x90\x00\x03\x00\x00\x00fake-binary")
    corrupt_pdf = tmp_path / "broken.pdf"
    corrupt_pdf.write_bytes(b"%PDF-1.7\n%%CORRUPT_STREAM_DATA\x00\xff")
    return {"exe": exe_file, "corrupt_pdf": corrupt_pdf}


def wait_build(client: httpx.Client, token: str, build_id: int, timeout_s: float = 120.0) -> dict:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        r = client.get(f"/builds/{build_id}", headers=auth_headers(token))
        assert r.status_code == 200
        body = r.json()
        if body["status"] in ("active", "failed", "retired"):
            return body
        time.sleep(0.5)
    raise TimeoutError(f"Build {build_id} did not finish in {timeout_s}s")
