from __future__ import annotations

from datetime import date, datetime
from typing import Union

from pydantic import model_validator

from app.schemas.common import (
    CountInt,
    ErrorSchema,
    File64Str,
    IdInt,
    Kind,
    NonEmptyText,
    Place,
    PosInt,
    State,
    StrictModel,
    TrimmedFilename,
    TrimmedName,
    TrimmedNumber,
)


class CollectionOut(StrictModel):
    id: IdInt
    name: TrimmedName
    profile_id: IdInt | None
    generator_id: IdInt | None
    active_build_id: IdInt | None


class SourceInput(StrictModel):
    collection_id: IdInt
    name: TrimmedName


class SourceOut(StrictModel):
    id: IdInt
    collection_id: IdInt
    name: TrimmedName


class ScopeSchema(StrictModel):
    department_id: IdInt
    version_id: IdInt


class MetadataInput(StrictModel):
    source_id: IdInt
    number: TrimmedNumber
    valid_from: date
    valid_to: date | None
    scopes: list[ScopeSchema]

    @model_validator(mode="after")
    def _validate_dates_and_scopes(self) -> "MetadataInput":
        if self.valid_to is not None and self.valid_to <= self.valid_from:
            raise ValueError("valid_to должен быть строго больше valid_from.")
        seen: set[tuple[int, int]] = set()
        for sc in self.scopes:
            key = (sc.department_id, sc.version_id)
            if key in seen:
                raise ValueError("Дублирующаяся пара (department_id, version_id) в scopes.")
            seen.add(key)
        return self


class DraftInput(MetadataInput):
    filename: TrimmedFilename
    original: File64Str


class RevisionOut(StrictModel):
    id: IdInt
    source_id: IdInt
    number: TrimmedNumber
    valid_from: date
    valid_to: date | None
    scopes: list[ScopeSchema]
    filename: TrimmedFilename
    status: State


class TransitionInput(StrictModel):
    status: State
    effective_at: datetime


class LocationOut(StrictModel):
    ordinal: CountInt
    kind: Place
    start_pos: PosInt
    end_pos: PosInt


class DocumentOut(StrictModel):
    revision: RevisionOut
    body: NonEmptyText
    locations: list[LocationOut]
    history: list[TransitionInput]


class RelationInput(StrictModel):
    from_id: IdInt
    to_id: IdInt
    kind: Kind

    @model_validator(mode="after")
    def _no_self_loop(self) -> "RelationInput":
        if self.from_id == self.to_id:
            raise ValueError("Связь не может указывать на ту же редакцию.")
        return self


class RelationOut(StrictModel):
    id: IdInt
    from_id: IdInt
    to_id: IdInt
    kind: Kind


class ImportedOut(StrictModel):
    filename: TrimmedFilename
    revision: RevisionOut


class RejectedOut(StrictModel):
    filename: NonEmptyText
    error: ErrorSchema


ImportResultOut = Union[ImportedOut, RejectedOut]
