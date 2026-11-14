from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator, model_validator

from hr_platform.surveys.schemas import SurveyQuestion


class ActionItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")
    description: str = Field(min_length=3, max_length=1000)
    owner: str | None = Field(default=None, max_length=120)
    due_date: date | None = None
    completed: StrictBool = False

    @field_validator("description")
    @classmethod
    def nonblank_description(cls, value: str) -> str:
        if len(value.strip()) < 3:
            raise ValueError("Action description needs at least three non-space characters")
        return value.strip()


class ActionsRead(BaseModel):
    items: list[ActionItem]
    revision: int
    updated_at: datetime | None


class ActionsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[ActionItem] = Field(max_length=30)
    expected_revision: int = Field(ge=0, strict=True)

    @model_validator(mode="after")
    def unique_ids(self) -> "ActionsUpdate":
        if len({item.id for item in self.items}) != len(self.items):
            raise ValueError("Action IDs must be unique")
        return self


class DemoResponseCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    count: int = Field(default=12, ge=1, le=100, strict=True)
    seed: int = Field(default=42, ge=0, le=1_000_000, strict=True)


class CategoryUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: str | None = Field(max_length=80)

    @field_validator("category")
    @classmethod
    def normalize_category(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None


class ScaleBucket(BaseModel):
    value: int
    count: int
    percent: float


class QuestionReport(BaseModel):
    question: SurveyQuestion
    valid_count: int
    missing_count: int
    invalid_count: int
    status: Literal["empty", "insufficient_data", "ready"]
    mean: float | None
    distribution: list[ScaleBucket] | None
    choice_distribution: list[dict] | None = None
    selection_count: int | None = None


class DemoComment(BaseModel):
    response_id: str
    question_id: str
    text: str
    language: str
    category: str | None


class ThemeCount(BaseModel):
    category: str
    comment_count: int


class SurveyReport(BaseModel):
    survey_id: str
    title: str
    total_responses: int
    status: Literal["empty", "insufficient_data", "ready"]
    minimum_group_size: int
    demo_mode: bool
    questions: list[QuestionReport]
    comments: list[DemoComment]
    themes: list[ThemeCount]
    actions: ActionsRead
