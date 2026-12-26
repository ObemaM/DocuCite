from __future__ import annotations

from datetime import date, datetime
from typing import Literal, Union

from pydantic import Field, model_validator

from app.schemas.common import (
    CountInt,
    Failure,
    IdInt,
    Issue,
    Layer,
    Mode,
    NonEmptyText,
    PosInt,
    Refusal,
    Stage,
    StrictModel,
    TrimmedQuestion,
)
from app.schemas.registry import LocationOut, RelationOut, RevisionOut


class ContextSchema(StrictModel):
    collection_id: IdInt
    department_id: IdInt
    version_id: IdInt
    as_of: date


class InitialAsk(StrictModel):
    question: TrimmedQuestion
    context: ContextSchema
    mode: Mode


class FollowupAsk(StrictModel):
    question: TrimmedQuestion
    previous_id: IdInt
    context: ContextSchema | None = None
    mode: Mode | None = None


AskInput = Union[InitialAsk, FollowupAsk]


class ChunkOut(StrictModel):
    id: IdInt
    revision_id: IdInt
    build_id: IdInt
    layer: Layer
    parent_chunk_id: IdInt | None
    heading: NonEmptyText | None
    start_pos: PosInt
    end_pos: PosInt
    content: NonEmptyText


class HitOut(StrictModel):
    stage: Stage
    rank: CountInt
    chunk: ChunkOut
    score: float | None


class CitationOut(StrictModel):
    claim_start: PosInt
    claim_end: PosInt
    claim: NonEmptyText
    revision: RevisionOut
    chunk: ChunkOut
    start_pos: PosInt
    end_pos: PosInt
    quote: NonEmptyText
    locations: list[LocationOut]


class TimingOut(StrictModel):
    search_ms: PosInt
    generation_ms: PosInt
    verification_ms: PosInt
    total_ms: PosInt


class _ResultBase(StrictModel):
    id: IdInt
    asked_at: datetime
    question: TrimmedQuestion
    previous_id: IdInt | None
    context: ContextSchema
    mode: Mode
    build_id: IdInt | None
    generator_id: IdInt | None
    hits: list[HitOut]
    related: list[RelationOut]
    related_revisions: list[RevisionOut]
    timing: TimingOut


class AnswerOut(_ResultBase):
    outcome: Literal["answered"] = "answered"
    answer: NonEmptyText
    citations: list[CitationOut] = Field(min_length=1)


class RefusedOut(_ResultBase):
    outcome: Literal["refused"] = "refused"
    reason: Refusal


class FailedOut(_ResultBase):
    outcome: Literal["error"] = "error"
    reason: Failure


ResultOut = Union[AnswerOut, RefusedOut, FailedOut]


class FeedbackSchema(StrictModel):
    positive: bool
    reason: Issue | None = None
    comment: TrimmedQuestion | None = None

    @model_validator(mode="after")
    def _require_reason_on_negative(self) -> "FeedbackSchema":
        if not self.positive and self.reason is None:
            raise ValueError("Для отрицательной оценки поле reason обязательно.")
        return self
