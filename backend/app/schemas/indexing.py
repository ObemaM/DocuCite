from __future__ import annotations

from datetime import datetime

from pydantic import model_validator

from app.schemas.common import (
    BuildState,
    IdInt,
    NonEmptyText,
    PercentInt,
    PosInt,
    Strategy,
    StrictModel,
    TokensInt,
    TrimmedModelName,
    TrimmedName,
)


class ProfileInput(StrictModel):
    name: TrimmedName
    strategy: Strategy
    window_size: TokensInt
    overlap: PosInt
    parent_size: TokensInt
    embedding_model_id: IdInt
    tokenizer: TrimmedModelName

    @model_validator(mode="after")
    def _validate_bounds(self) -> "ProfileInput":
        if not (0 <= self.overlap < self.window_size <= self.parent_size <= 8192):
            raise ValueError("Требуется 0 <= overlap < window_size <= parent_size <= 8192.")
        return self


class ProfileOut(StrictModel):
    id: IdInt
    name: TrimmedName
    strategy: Strategy
    window_size: TokensInt
    overlap: PosInt
    parent_size: TokensInt
    embedding_model_id: IdInt
    tokenizer: TrimmedModelName


class SettingsInput(StrictModel):
    profile_id: IdInt
    generator_id: IdInt


class BuildOut(StrictModel):
    id: IdInt
    collection_id: IdInt
    profile_id: IdInt
    started_at: datetime
    finished_at: datetime | None
    status: BuildState
    progress: PercentInt
    error: NonEmptyText | None
