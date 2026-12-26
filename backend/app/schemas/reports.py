from __future__ import annotations

from datetime import datetime

from app.schemas.common import (
    CountInt,
    Failure,
    File64Str,
    IdInt,
    PosInt,
    Refusal,
    StrictModel,
    TrimmedName,
    TrimmedNumber,
    TrimmedQuestion,
    Validity,
)
from app.schemas.query import ContextSchema


class GapOut(StrictModel):
    query_id: IdInt
    asked_at: datetime
    context: ContextSchema
    question: TrimmedQuestion
    insufficient: bool
    incomplete: bool
    comment: TrimmedQuestion | None


class FrequencyOut(StrictModel):
    context: ContextSchema
    normalized_question: TrimmedQuestion
    frequency: CountInt
    repeats: PosInt
    refusals: PosInt
    errors: PosInt
    refusal_reasons: list[Refusal]
    error_reasons: list[Failure]


class CurrentOut(StrictModel):
    revision_id: IdInt
    source: TrimmedName
    number: TrimmedNumber
    department_id: IdInt | None
    version_id: IdInt | None
    state: Validity
    superseded_by: list[IdInt]


class RunInput(StrictModel):
    name: TrimmedName
    started_at: datetime
    manifest: File64Str
    results: File64Str


class RunInfoOut(StrictModel):
    id: IdInt
    name: TrimmedName
    started_at: datetime


class RunOut(RunInfoOut):
    manifest: File64Str
    results: File64Str
