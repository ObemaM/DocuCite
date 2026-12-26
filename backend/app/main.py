from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.config import get_settings
from app.core.errors import ApiError
from app.db.pool import close_pool, open_pool
from app.routers import (
    auth,
    collections,
    dictionaries,
    documents,
    indexing,
    queries,
    relations,
    reports,
    revisions,
    users,
)
from app.services.indexer import start_worker, stop_worker


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    await open_pool()
    start_worker()
    try:
        yield
    finally:
        await stop_worker()
        await close_pool()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="DocuCite RAG",
        version="1.0.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(ApiError)
    async def _api_error_handler(_: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content=exc.to_dict())

    @app.exception_handler(RequestValidationError)
    async def _validation_error_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
        errors = exc.errors()
        field_name: str | None = None
        message = "Ошибка валидации входных данных."
        if errors:
            first = errors[0]
            loc = [str(part) for part in first.get("loc", ()) if part not in ("body", "query", "path")]
            if loc:
                field_name = ".".join(loc)
            msg = str(first.get("msg") or message)
            if field_name and "password" in field_name.lower():
                message = "Некорректное значение поля password."
            else:
                message = msg
        payload: dict[str, object] = {"code": "validation_error", "message": message}
        if field_name:
            payload["field"] = field_name
        return JSONResponse(status_code=422, content=payload)

    @app.exception_handler(Exception)
    async def _unhandled_error_handler(_: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(
            status_code=500,
            content={"code": "internal_error", "message": "Внутренняя ошибка сервера."},
        )

    for router_mod in (
        auth,
        users,
        dictionaries,
        collections,
        revisions,
        documents,
        relations,
        indexing,
        queries,
        reports,
    ):
        app.include_router(router_mod.router)

    return app


app = create_app()
