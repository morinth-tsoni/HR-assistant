from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Status = Literal["planned", "in_progress", "completed", "cancelled"]


class ActionFields(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    description: str = Field(min_length=3, max_length=1000)
    owner: str | None = Field(default=None, max_length=120)
    due_date: date | None = None
    status: Status = "planned"
    expected_result: str = Field(default="", max_length=2000)
    effect_state: Literal["not_assessed", "observed"] = "not_assessed"
    observed_result: str = Field(default="", max_length=4000)
    cancellation_note: str = Field(default="", max_length=2000)

    @field_validator("owner")
    @classmethod
    def blank_owner(cls, value):
        return value or None

    @model_validator(mode="after")
    def meaningful_result(self):
        if self.effect_state == "observed" and not self.observed_result:
            raise ValueError("Describe the observed result separately from completion")
        if self.effect_state == "not_assessed" and self.observed_result:
            raise ValueError("Select observed when recording an observation")
        if self.status == "cancelled" and not self.cancellation_note:
            raise ValueError("Explain cancellation")
        return self


class ActionSource(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    survey_id: str = Field(min_length=1, max_length=36)
    source_kind: Literal["survey", "response", "theme"]
    response_id: str | None = Field(default=None, min_length=1, max_length=36)
    analysis_version_id: str | None = Field(default=None, min_length=1, max_length=36)
    theme_id: str | None = Field(default=None, min_length=1, max_length=64)
    ai_job_id: str | None = Field(default=None, min_length=1, max_length=36)
    ai_action_index: int | None = Field(default=None, ge=0, le=19, strict=True)

    @model_validator(mode="after")
    def correct_source_shape(self):
        valid = self.source_kind == "survey" and not any((self.response_id, self.analysis_version_id, self.theme_id)) or self.source_kind == "response" and self.response_id and not any((self.analysis_version_id, self.theme_id)) or self.source_kind == "theme" and self.analysis_version_id and self.theme_id and not self.response_id
        if not valid:
            raise ValueError("Choose exactly one source belonging to the survey")
        if (self.ai_job_id is None) != (self.ai_action_index is None) or self.ai_job_id and self.source_kind != "survey":
            raise ValueError("AI proposals require a survey source and both job/index")
        return self


class ActionCreate(ActionFields, ActionSource):
    request_id: UUID


class ActionUpdate(ActionFields):
    request_id: UUID
    expected_revision: int = Field(ge=1, strict=True)
