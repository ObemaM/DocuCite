# -*- coding: utf-8 -*-
"""Автотесты чёрного ящика API: Auth, RBAC, CRUD, валидация 422 и скрытие пароля."""

import httpx
import pytest
from conftest import auth_headers, b64_bytes


def test_health_public(http_client: httpx.Client):
    r = http_client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert isinstance(body["database"], bool) and isinstance(body["lm_studio"], bool)


@pytest.mark.parametrize("method,path", [
    ("GET", "/auth/me"), ("GET", "/collections"), ("GET", "/departments"),
    ("GET", "/models"), ("GET", "/users"), ("GET", "/reports/gaps"),
])
def test_rbac_requires_auth_401(http_client: httpx.Client, method: str, path: str):
    r = http_client.request(method, path)
    assert r.status_code == 401


@pytest.mark.parametrize("role,method,path,payload", [
    ("employee", "POST", "/collections", {"name": "Запрещённая коллекция"}),
    ("employee", "GET", "/users", None),
    ("employee", "GET", "/models", None),
    ("editor", "GET", "/users", None),
    ("editor", "GET", "/models", None),
    ("editor", "POST", "/departments", {"name": "Чужой филиал"}),
    ("editor", "GET", "/reports/gaps?start=2027-01-01&end=2027-04-01&department_id=1", None),
])
def test_rbac_forbidden_403(http_client: httpx.Client, editor_token: str, employee_token: str, role: str, method: str, path: str, payload):
    tok = employee_token if role == "employee" else editor_token
    r = http_client.request(method, path, headers=auth_headers(tok), json=payload)
    assert r.status_code == 403


def test_departments_and_versions_crud(http_client: httpx.Client, admin_token: str, unique_suffix: str):
    hdr = auth_headers(admin_token)
    for base in ("/departments", "/software-versions"):
        c = http_client.post(base, headers=hdr, json={"name": f"QA-{unique_suffix}"})
        assert c.status_code == 201
        item_id = c.json()["id"]
        assert http_client.get(f"{base}/{item_id}", headers=hdr).status_code == 200
        u = http_client.put(f"{base}/{item_id}", headers=hdr, json={"name": f"QA-Upd-{unique_suffix}"})
        assert u.status_code == 200 and u.json()["name"].startswith("QA-Upd-")
        dup = http_client.post(base, headers=hdr, json={"name": f"QA-Upd-{unique_suffix}"})
        assert dup.status_code == 409
        assert http_client.delete(f"{base}/{item_id}", headers=hdr).status_code == 204


def test_users_crud_and_password_not_exposed(http_client: httpx.Client, admin_token: str, unique_suffix: str):
    hdr = auth_headers(admin_token)
    depts = http_client.get("/departments", headers=hdr).json()
    assert depts, "Expected seeded departments"
    secret = f"QaSecretPass_{unique_suffix}!"
    payload = {"email": f"qa_{unique_suffix}@corp.local", "role": "employee", "department_id": depts[0]["id"], "enabled": True, "password": secret}
    c = http_client.post("/users", headers=hdr, json=payload)
    assert c.status_code == 201
    user = c.json()
    assert "password" not in user and "password_hash" not in user and secret not in c.text
    g = http_client.get(f"/users/{user['id']}", headers=hdr)
    assert g.status_code == 200 and secret not in g.text
    u = http_client.put(f"/users/{user['id']}", headers=hdr, json={**{k: payload[k] for k in ("email", "department_id", "enabled")}, "role": "editor"})
    assert u.status_code == 200 and u.json()["role"] == "editor"
    assert http_client.delete(f"/users/{user['id']}", headers=hdr).status_code == 204


def test_collections_sources_revisions_relations_crud(http_client: httpx.Client, admin_token: str, unique_suffix: str):
    hdr = auth_headers(admin_token)
    depts = http_client.get("/departments", headers=hdr).json()
    vers = http_client.get("/software-versions", headers=hdr).json()
    col = http_client.post("/collections", headers=hdr, json={"name": f"Col-{unique_suffix}"})
    assert col.status_code == 201
    col_id = col.json()["id"]
    src = http_client.post("/sources", headers=hdr, json={"collection_id": col_id, "name": f"И-QA-{unique_suffix}"})
    assert src.status_code == 201
    src_id = src.json()["id"]
    # Нельзя удалить непустую коллекцию (FR-01)
    assert http_client.delete(f"/collections/{col_id}", headers=hdr).status_code == 409
    scope = [{"department_id": depts[0]["id"], "version_id": vers[0]["id"]}]
    draft1 = {"source_id": src_id, "number": "1", "valid_from": "2027-01-01", "valid_to": None, "scopes": scope, "filename": "r1.txt", "original": b64_bytes("Текст 1".encode())}
    r1 = http_client.post("/revisions", headers=hdr, json=draft1)
    assert r1.status_code == 201
    r1_id = r1.json()["id"]
    # Повтор номера редакции отклоняется (FR-03)
    assert http_client.post("/revisions", headers=hdr, json=draft1).status_code == 409
    # Нельзя удалить источник с редакциями (FR-02)
    assert http_client.delete(f"/sources/{src_id}", headers=hdr).status_code == 409
    draft2 = {**draft1, "number": "2", "filename": "r2.txt", "original": b64_bytes("Текст 2".encode())}
    r2_id = http_client.post("/revisions", headers=hdr, json=draft2).json()["id"]
    # Петля запрещена (FR-04)
    assert http_client.post("/relations", headers=hdr, json={"from_id": r1_id, "to_id": r1_id, "kind": "supplements"}).status_code in (409, 422)
    rel = http_client.post("/relations", headers=hdr, json={"from_id": r2_id, "to_id": r1_id, "kind": "supplements"})
    assert rel.status_code == 201
    rel_id = rel.json()["id"]
    assert http_client.put(f"/relations/{rel_id}", headers=hdr, json={"from_id": r2_id, "to_id": r1_id, "kind": "restricts"}).status_code == 200
    assert http_client.delete(f"/relations/{rel_id}", headers=hdr).status_code == 204
    assert http_client.delete(f"/revisions/{r2_id}", headers=hdr).status_code == 204
    assert http_client.delete(f"/revisions/{r1_id}", headers=hdr).status_code == 204
    assert http_client.delete(f"/sources/{src_id}", headers=hdr).status_code == 204
    assert http_client.delete(f"/collections/{col_id}", headers=hdr).status_code == 204


@pytest.mark.parametrize("path,payload", [
    ("/collections", {"name": ""}),
    ("/collections", {"name": "   "}),
    ("/collections", {"name": "А" * 151}),
    ("/users", {"email": "not-an-email", "role": "employee", "department_id": 1, "enabled": True, "password": "ValidPassword123!"}),
    ("/users", {"email": "short@corp.local", "role": "employee", "department_id": 1, "enabled": True, "password": "short"}),
    ("/profiles", {"name": "BadOverlap", "strategy": "fixed_size", "window_size": 256, "overlap": 256, "parent_size": 768, "embedding_model_id": 1, "tokenizer": "cl100k_base"}),
    ("/profiles", {"name": "BadType", "strategy": "fixed_size", "window_size": "abc", "overlap": 32, "parent_size": 768, "embedding_model_id": 1, "tokenizer": "cl100k_base"}),
    ("/revisions", {"source_id": 1, "number": "1", "valid_from": "2027-05-01", "valid_to": "2027-01-01", "scopes": [], "filename": "a.txt", "original": "VGVzdA=="}),
])
def test_validation_422(http_client: httpx.Client, admin_token: str, path: str, payload: dict):
    r = http_client.post(path, headers=auth_headers(admin_token), json=payload)
    assert r.status_code in (400, 422), f"Expected 400/422 for {path}, got {r.status_code}: {r.text}"
