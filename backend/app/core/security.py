from __future__ import annotations

import re
import secrets
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Callable

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from fastapi import Depends, Request

from app.core.config import get_settings
from app.core.errors import ApiError
from app.db.pool import get_conn

EMAIL_RE = re.compile(
    r"^[A-Za-z0-9_+%-]+(?:\.[A-Za-z0-9_+%-]+)*@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+$"
)

_hasher = PasswordHasher(
    time_cost=2,
    memory_cost=19456,
    parallelism=1,
    hash_len=32,
    salt_len=16,
    type=Type.ID,
)


def hash_password(password: str) -> str:
    validate_password(password)
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def validate_password(password: str, field: str = "password") -> str:
    if not isinstance(password, str) or len(password) < 12 or len(password) > 128:
        raise ApiError(
            422,
            "invalid_password",
            "Пароль должен содержать от 12 до 128 символов.",
            field=field,
        )
    return password


def normalize_and_validate_email(raw: str, field: str = "email") -> str:
    if not isinstance(raw, str):
        raise ApiError(422, "invalid_email", "Некорректный формат email.", field=field)
    val = raw.strip()
    if len(val) < 3 or len(val) > 254 or not EMAIL_RE.match(val):
        raise ApiError(422, "invalid_email", "Некорректный формат email.", field=field)
    local, domain = val.split("@", 1)
    if len(local) > 64 or any(len(lbl) > 63 for lbl in domain.split(".")):
        raise ApiError(422, "invalid_email", "Некорректный формат email.", field=field)
    return val.lower()


@dataclass(frozen=True)
class CurrentUser:
    id: int
    email: str
    role: str
    department_id: int
    enabled: bool
    token: str


@dataclass
class _SessionRecord:
    user_id: int
    expires_at: datetime


class SessionStore:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._sessions: dict[str, _SessionRecord] = {}

    def create(self, user_id: int) -> tuple[str, datetime]:
        settings = get_settings()
        token = secrets.token_urlsafe(48)
        now = datetime.now(settings.tz)
        expires_at = now + timedelta(hours=settings.session_ttl_hours)
        with self._lock:
            self._sessions[token] = _SessionRecord(user_id=user_id, expires_at=expires_at)
        return token, expires_at

    def get_user_id(self, token: str) -> int | None:
        now = datetime.now(get_settings().tz)
        with self._lock:
            rec = self._sessions.get(token)
            if rec is None:
                return None
            if rec.expires_at <= now:
                self._sessions.pop(token, None)
                return None
            return rec.user_id

    def revoke(self, token: str) -> None:
        with self._lock:
            self._sessions.pop(token, None)

    def revoke_user(self, user_id: int) -> None:
        with self._lock:
            dead = [t for t, r in self._sessions.items() if r.user_id == user_id]
            for t in dead:
                self._sessions.pop(t, None)

    def clear(self) -> None:
        with self._lock:
            self._sessions.clear()


session_store = SessionStore()


def _extract_bearer_token(request: Request) -> str:
    auth = request.headers.get("Authorization")
    if not auth or not auth.startswith("Bearer "):
        raise ApiError(401, "unauthorized", "Требуется аутентификация Bearer.")
    token = auth[7:].strip()
    if not token:
        raise ApiError(401, "unauthorized", "Пустой токен сеанса.")
    return token


async def get_current_user(request: Request) -> CurrentUser:
    token = _extract_bearer_token(request)
    user_id = session_store.get_user_id(token)
    if user_id is None:
        raise ApiError(401, "unauthorized", "Сеанс недействителен или истёк.")
    async with get_conn() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                "SELECT id, email, role, department_id, enabled FROM users WHERE id = %s",
                (user_id,),
            )
            row = await cur.fetchone()
    if row is None or not row[4]:
        session_store.revoke(token)
        raise ApiError(401, "unauthorized", "Учётная запись отключена или отсутствует.")
    return CurrentUser(
        id=row[0],
        email=row[1],
        role=row[2],
        department_id=row[3],
        enabled=row[4],
        token=token,
    )


def require_roles(*roles: str) -> Callable[..., CurrentUser]:
    allowed = set(roles)

    async def _checker(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if user.role not in allowed:
            raise ApiError(403, "forbidden", "Недостаточно прав для выполнения операции.")
        return user

    return _checker
