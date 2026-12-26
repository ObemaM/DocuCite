from __future__ import annotations

from fastapi import APIRouter, Depends, Response

from app.core.errors import ApiError
from app.core.security import (
    CurrentUser,
    get_current_user,
    normalize_and_validate_email,
    session_store,
    verify_password,
)
from app.db.pool import check_db_health, get_conn
from app.schemas.common import Credentials, HealthSchema, SessionOut, UserOut
from app.services.lm_studio import check_lm_health

router = APIRouter(prefix="/api/v1", tags=["auth"])


@router.post("/auth/login", operation_id="login", response_model=SessionOut)
async def login(payload: Credentials) -> SessionOut:
    email = normalize_and_validate_email(payload.email)
    async with get_conn() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                "SELECT id, email, password_hash, role, department_id, enabled FROM users WHERE email = %s",
                (email,),
            )
            row = await cur.fetchone()
    if row is None or not row[5] or not verify_password(str(row[2]), payload.password):
        raise ApiError(401, "invalid_credentials", "Неверный адрес электронной почты или пароль.")

    token, expires_at = session_store.create(int(row[0]))
    return SessionOut(
        access_token=token,
        token_type="Bearer",
        expires_at=expires_at,
        user=UserOut(
            id=int(row[0]),
            email=str(row[1]),
            role=row[3],
            department_id=int(row[4]),
            enabled=bool(row[5]),
        ),
    )


@router.get("/auth/me", operation_id="me", response_model=UserOut)
async def me(user: CurrentUser = Depends(get_current_user)) -> UserOut:
    return UserOut(
        id=user.id,
        email=user.email,
        role=user.role,
        department_id=user.department_id,
        enabled=user.enabled,
    )


@router.post("/auth/logout", operation_id="logout", status_code=204)
async def logout(user: CurrentUser = Depends(get_current_user)) -> Response:
    session_store.revoke(user.token)
    return Response(status_code=204)


@router.get("/health", operation_id="health", response_model=HealthSchema)
async def health() -> HealthSchema:
    db_ok = await check_db_health()
    lm_ok = await check_lm_health()
    return HealthSchema(database=db_ok, lm_studio=lm_ok)
