from __future__ import annotations

import os
from pathlib import Path

import psycopg

from app.core.config import get_settings
from app.core.security import hash_password

DEFAULT_DEPARTMENTS = ("Центральный офис", "Северный филиал", "Южный филиал")
DEFAULT_VERSIONS = ("2.0", "2.1", "3.0")


def _resolve_schema_path() -> Path:
    settings = get_settings()
    if settings.schema_sql_path:
        p = Path(settings.schema_sql_path)
        if p.is_file():
            return p
    local_copy = Path(__file__).resolve().parent / "schema.sql"
    if local_copy.is_file():
        return local_copy
    work_copy = Path(__file__).resolve().parents[4] / "work" / "db" / "schema.sql"
    if work_copy.is_file():
        return work_copy
    raise FileNotFoundError("schema.sql not found")


def apply_schema(conn: psycopg.Connection) -> bool:
    """Apply DDL if core tables do not yet exist. Returns True if applied."""
    with conn.cursor() as cur:
        cur.execute("SELECT to_regclass('public.departments')")
        exists = cur.fetchone()[0] is not None
        if exists:
            return False
        ddl = _resolve_schema_path().read_text(encoding="utf-8")
        cur.execute(ddl)
    conn.commit()
    return True


def seed_defaults(conn: psycopg.Connection) -> dict[str, int]:
    """Idempotently seed departments, software versions, users, default models and profile."""
    settings = get_settings()
    summary: dict[str, int] = {}

    with conn.cursor() as cur:
        dept_ids: dict[str, int] = {}
        for name in DEFAULT_DEPARTMENTS:
            cur.execute(
                """
                INSERT INTO departments (name) VALUES (%s)
                ON CONFLICT (name) DO UPDATE SET name = EXCLUDED.name
                RETURNING id
                """,
                (name,),
            )
            dept_ids[name] = cur.fetchone()[0]
        summary["departments"] = len(dept_ids)

        ver_count = 0
        for name in DEFAULT_VERSIONS:
            cur.execute(
                """
                INSERT INTO software_versions (name) VALUES (%s)
                ON CONFLICT (name) DO NOTHING
                """,
                (name,),
            )
            ver_count += 1
        summary["software_versions"] = ver_count

        default_dept_id = dept_ids[DEFAULT_DEPARTMENTS[0]]
        seed_users = [
            (settings.seed_admin_email.lower(), settings.seed_admin_password, "admin", default_dept_id),
            (settings.seed_editor_email.lower(), settings.seed_editor_password, "editor", default_dept_id),
            (settings.seed_employee_email.lower(), settings.seed_employee_password, "employee", default_dept_id),
        ]
        user_count = 0
        for email, password, role, dept_id in seed_users:
            cur.execute("SELECT id FROM users WHERE email = %s", (email,))
            if cur.fetchone() is None:
                cur.execute(
                    """
                    INSERT INTO users (email, password_hash, role, department_id, enabled)
                    VALUES (%s, %s, %s, %s, true)
                    """,
                    (email, hash_password(password), role, dept_id),
                )
            user_count += 1
        summary["users"] = user_count

        seed_models = [
            (settings.default_embedding_model, "embedding", 1024),
            (settings.alt_embedding_model, "embedding", 768),
            (settings.default_generation_model, "generation", None),
        ]
        emb_model_id: int | None = None
        for name, kind, dims in seed_models:
            cur.execute("SELECT id FROM models WHERE name = %s", (name,))
            row = cur.fetchone()
            if row is None:
                cur.execute(
                    "INSERT INTO models (name, kind, dimensions) VALUES (%s, %s, %s) RETURNING id",
                    (name, kind, dims),
                )
                mid = cur.fetchone()[0]
            else:
                mid = row[0]
            if name == settings.default_embedding_model:
                emb_model_id = mid

        if emb_model_id is not None:
            cur.execute("SELECT id FROM indexing_profiles WHERE name = %s", ("default-fixed-256",))
            if cur.fetchone() is None:
                cur.execute(
                    """
                    INSERT INTO indexing_profiles
                        (name, strategy, window_size, overlap, parent_size, embedding_model_id, tokenizer)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """,
                    ("default-fixed-256", "fixed_size", 256, 32, 768, emb_model_id, "docucite-unicode-v1"),
                )
    conn.commit()
    return summary


def main() -> None:
    settings = get_settings()
    dsn = os.environ.get("DATABASE_URL", settings.database_url)
    with psycopg.connect(dsn) as conn:
        applied = apply_schema(conn)
        summary = seed_defaults(conn)
        print(f"init_db complete: schema_applied={applied}, seeded={summary}")


if __name__ == "__main__":
    main()
