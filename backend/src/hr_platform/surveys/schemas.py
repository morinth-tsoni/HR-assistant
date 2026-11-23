from datetime import datetime
from enum import Enum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, field_validator, model_validator


class Scenario(str, Enum):
    ONBOARDING = "onboarding"
    RETENTION = "retention"
    PULSE = "pulse"
    DEPARTMENT_PROCESSES = "department_processes"
    EXIT = "exit"


CURRENT_SCENARIOS = {Scenario.ONBOARDING, Scenario.PULSE, Scenario.EXIT}


class QuestionType(str, Enum):
    SCALE = "scale"
    TEXT = "text"
    SINGLE_CHOICE = "single_choice"
    MULTIPLE_CHOICE = "multiple_choice"


class SurveyStatus(str, Enum):
    DRAFT = "draft"
    PUBLISHED = "published"
    CLOSED = "closed"


class QuestionOption(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    id: str = Field(min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")
    text_ru: str = Field(min_length=1, max_length=500)
    text_kk: str = Field(min_length=1, max_length=500)


class SurveyQuestion(BaseModel):
    id: str = Field(min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")
    type: QuestionType
    text_ru: str = Field(min_length=1, max_length=500)
    text_kk: str = Field(min_length=1, max_length=500)
    required: bool = True
    scale_min: int | None = Field(default=None, ge=0, le=10)
    scale_max: int | None = Field(default=None, ge=1, le=10)
    options: list[QuestionOption] = Field(default_factory=list, max_length=20)

    @field_validator("text_ru", "text_kk")
    @classmethod
    def validate_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Question text cannot be blank")
        return value

    @model_validator(mode="after")
    def validate_scale(self) -> "SurveyQuestion":
        if self.type == QuestionType.SCALE:
            if self.scale_min is None or self.scale_max is None or self.scale_max <= self.scale_min:
                raise ValueError("Scale questions require a valid minimum and maximum")
        elif self.scale_min is not None or self.scale_max is not None:
            raise ValueError("Only scale questions can define scale bounds")
        if self.type in {QuestionType.SINGLE_CHOICE, QuestionType.MULTIPLE_CHOICE}:
            if len(self.options) < 2 or len({option.id for option in self.options}) != len(self.options):
                raise ValueError("Choice questions require 2–20 options with unique IDs")
        elif self.options:
            raise ValueError("Only choice questions can define options")
        return self


class SurveyCreate(BaseModel):
    title: str = Field(min_length=3, max_length=120)
    scenario: Scenario
    template_id: str | None = Field(default=None, max_length=64, pattern=r"^[a-z0-9_-]+$")
    objective: str | None = Field(default=None, max_length=2000)
    company_context: str | None = Field(default=None, max_length=2000)
    questions: list[SurveyQuestion] | None = Field(default=None, min_length=1, max_length=40)

    @field_validator("scenario")
    @classmethod
    def current_scenario(cls, value: Scenario) -> Scenario:
        if value not in CURRENT_SCENARIOS:
            raise ValueError("Historical scenarios are read-only")
        return value

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 3:
            raise ValueError("Title must contain at least three non-space characters")
        return value

    @model_validator(mode="after")
    def validate_unique_question_ids(self) -> "SurveyCreate":
        if self.questions is not None and len({question.id for question in self.questions}) != len(self.questions):
            raise ValueError("Question IDs must be unique within a survey")
        return self


class SurveyUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_revision: int = Field(ge=1, strict=True)
    title: str | None = Field(default=None, min_length=3, max_length=120)
    objective: str | None = Field(default=None, max_length=2000)
    company_context: str | None = Field(default=None, max_length=2000)
    questions: list[SurveyQuestion] | None = Field(default=None, min_length=1, max_length=40)

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str | None) -> str:
        if value is None or len(value.strip()) < 3:
            raise ValueError("Title must contain at least three non-space characters")
        return value.strip()

    @model_validator(mode="after")
    def validate_unique_question_ids(self) -> "SurveyUpdate":
        if self.questions is not None and len({question.id for question in self.questions}) != len(self.questions):
            raise ValueError("Question IDs must be unique within a survey")
        return self


class SurveyRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    created_by_id: str
    revision: int
    template_id: str | None = None
    template_version: int | None = None
    series_id: str | None = None
    repeated_from_id: str | None = None
    collection_kind: Literal["common", "personal"]
    participation_notice: dict[str, str] | None
    title: str
    scenario: Scenario
    objective: str | None
    company_context: str | None
    status: SurveyStatus
    questions: list[SurveyQuestion]
    created_at: datetime
    updated_at: datetime
    public_token: str | None
    published_at: datetime | None
    closed_at: datetime | None


class SurveyTemplateRead(BaseModel):
    id: str | None = None
    version: int = 1
    scenario: Scenario
    title_ru: str
    title_kk: str
    description_ru: str
    description_kk: str
    translations_need_review: bool = True
    questions: list[SurveyQuestion]


class ExpectedRevision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_revision: int = Field(ge=1, strict=True)


class PublicSurveyRead(BaseModel):
    title: str
    objective: str | None
    questions: list[SurveyQuestion]
    collection_mode: Literal["synthetic", "live"] = "synthetic"
    participation: dict[str, str]
    person_name: str | None = None


class PublicResponseCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    language: Literal["ru", "kk"]
    answers: dict[str, StrictInt | Annotated[str, Field(max_length=4000)] | Annotated[list[Annotated[str, Field(strict=True, max_length=64)]], Field(max_length=20)] | None] = Field(max_length=40)
    synthetic_acknowledged: StrictBool = False

    @field_validator("synthetic_acknowledged")
    @classmethod
    def require_synthetic_acknowledgement(cls, value: bool) -> bool:
        if not value:
            raise ValueError("Only synthetic demonstration responses are allowed")
        return value
