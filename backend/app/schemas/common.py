from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field


def _trim_str(value: Any) -> Any:
    return value.strip() if isinstance(value, str) else value


IdInt = Annotated[int, Field(ge=1, le=9007199254740991)]
PosInt = Annotated[int, Field(ge=0, le=2147483647)]
CountInt = Annotated[int, Field(ge=1, le=2147483647)]
TokensInt = Annotated[int, Field(ge=1, le=8192)]
PercentInt = Annotated[int, Field(ge=0, le=100)]

TrimmedName = Annotated[str, BeforeValidator(_trim_str), Field(min_length=1, max_length=150)]
TrimmedQuestion = Annotated[str, BeforeValidator(_trim_str), Field(min_length=1, max_length=2000)]
TrimmedModelName = Annotated[str, BeforeValidator(_trim_str), Field(min_length=1, max_length=256)]
TrimmedNumber = Annotated[str, BeforeValidator(_trim_str), Field(min_length=1, max_length=32)]
TrimmedFilename = Annotated[str, BeforeValidator(_trim_str), Field(min_length=1, max_length=255)]
TrimmedEmail = Annotated[str, BeforeValidator(_trim_str), Field(min_length=3, max_length=254)]
PasswordStr = Annotated[str, Field(min_length=12, max_length=128)]
NonEmptyText = Annotated[str, Field(min_length=1)]
File64Str = Annotated[str, Field(min_length=4)]

Role = Literal["employee", "editor", "admin"]
Strategy = Literal["fixed_size", "recursive_sentence", "heading_aware", "parent_child"]
Kind = Literal["supplements", "restricts", "supersedes"]
State = Literal["draft", "published", "archived", "cancelled"]
ModelKind = Literal["embedding", "generation", "reranker"]
BuildState = Literal["queued", "running", "active", "retired", "failed"]
Mode = Literal["bm25", "dense", "hybrid", "hybrid_rerank"]
Issue = Literal["incomplete", "incorrect", "outdated", "citation", "other"]
Refusal = Literal["insufficient", "conflict", "invalid_citation", "context_limit", "blocked"]
Failure = Literal["model_unavailable", "index_unavailable", "timeout", "internal"]
Stage = Literal["bm25", "dense", "rrf", "rerank", "top", "related", "context"]
Validity = Literal["draft", "future", "active", "expired", "cancelled", "archived"]
Format = Literal["json", "xlsx", "csv"]
Layer = Literal["single", "parent", "child"]
Place = Literal["page", "paragraph"]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ErrorSchema(StrictModel):
    code: NonEmptyText
    message: NonEmptyText
    field: NonEmptyText | None = None
    filename: TrimmedFilename | None = None
    query_id: IdInt | None = None


class HealthSchema(StrictModel):
    database: bool
    lm_studio: bool


class Credentials(StrictModel):
    email: TrimmedEmail
    password: PasswordStr


class UserOut(StrictModel):
    id: IdInt
    email: TrimmedEmail
    role: Role
    department_id: IdInt
    enabled: bool


class UserCreate(StrictModel):
    email: TrimmedEmail
    role: Role
    department_id: IdInt
    enabled: bool
    password: PasswordStr


class UserEdit(StrictModel):
    email: TrimmedEmail
    role: Role
    department_id: IdInt
    enabled: bool
    password: PasswordStr | None = None


class SessionOut(StrictModel):
    access_token: NonEmptyText
    token_type: Literal["Bearer"] = "Bearer"
    expires_at: datetime
    user: UserOut


class NamedInput(StrictModel):
    name: TrimmedName


class NamedOut(StrictModel):
    id: IdInt
    name: TrimmedName


class GrantOut(StrictModel):
    user_id: IdInt
    collection_id: IdInt


class ModelOut(StrictModel):
    id: IdInt
    name: TrimmedModelName
    kind: ModelKind
    dimensions: CountInt | None
    available: bool
