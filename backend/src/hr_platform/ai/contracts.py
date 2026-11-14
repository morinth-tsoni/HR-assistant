"""Bounded provider output and source checks for the versioned qualification."""
import json
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

VERSION = "qualification-v4"
Text = Annotated[str, Field(min_length=1, max_length=2000)]
Label = Annotated[str, Field(min_length=1, max_length=500)]
Identifier = Annotated[str, Field(min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")]


class OutputError(ValueError):
    """Deliberately excludes the provider's raw output from its message."""


class StrictOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


class OptionWording(StrictOutput):
    id: Identifier
    text_ru: Label
    text_kk: Label


class QuestionWording(StrictOutput):
    question_id: Identifier
    text_ru: Label
    text_kk: Label
    options: list[OptionWording] = Field(max_length=20)
    reason: Text


class QuestionProposal(StrictOutput):
    suggestions: list[QuestionWording] = Field(max_length=40)
    limitations: list[Text] = Field(min_length=1, max_length=10)


class SourceRef(StrictOutput):
    kind: Literal["metric", "answer"]
    question_id: Identifier
    response_id: Identifier | None

    @model_validator(mode="after")
    def shape(self):
        if (self.kind == "answer") != (self.response_id is not None):
            raise ValueError("Answer sources require a response ID; metrics do not")
        return self


class ThemeProposal(StrictOutput):
    title: Annotated[str, Field(min_length=1, max_length=120)]
    interpretation: Annotated[str, Field(min_length=1, max_length=1800)]
    # Facts are server metrics / original answers. A model cannot certify its
    # free-text interpretation as an observation, regardless of its wording.
    kind: Literal["hypothesis"]
    sources: list[SourceRef] = Field(min_length=1, max_length=100)


class ActionProposal(StrictOutput):
    description: Annotated[str, Field(min_length=3, max_length=1000)]
    expected_result: Text
    sources: list[SourceRef] = Field(min_length=1, max_length=100)


class AnalysisProposal(StrictOutput):
    summary: Text
    summary_sources: list[SourceRef] = Field(max_length=100)
    themes: list[ThemeProposal] = Field(max_length=20)
    suggested_actions: list[ActionProposal] = Field(max_length=20)
    limitations: list[Text] = Field(min_length=1, max_length=10)


def result_schema(kind: str) -> type[QuestionProposal] | type[AnalysisProposal]:
    if kind == "questions":
        return QuestionProposal
    if kind == "analysis":
        return AnalysisProposal
    raise ValueError("Unknown AI task kind")


def _unique(keys):
    if len(keys) != len(set(keys)):
        raise OutputError("Duplicate proposals or sources")


def _no_duplicate_json_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise OutputError("Duplicate JSON key")
        result[key] = value
    return result


def validate_result(kind: str, basis: dict, raw: str) -> QuestionProposal | AnalysisProposal:
    try:
        data = json.loads(raw, object_pairs_hook=_no_duplicate_json_keys)
        result = result_schema(kind).model_validate(data)
    except (ValueError, TypeError, ValidationError, RecursionError):
        raise OutputError("Invalid AI result format") from None
    if isinstance(result, QuestionProposal):
        questions = {q["id"]: q for q in basis["questions"]}
        _unique([item.question_id for item in result.suggestions])
        for item in result.suggestions:
            original = questions.get(item.question_id)
            if original is None:
                raise OutputError("Unknown question source")
            option_ids = [option.id for option in item.options]
            _unique(option_ids)
            if set(option_ids) != {option["id"] for option in original.get("options", [])}:
                raise OutputError("Changed option structure")
        return result

    ready = {metric["question"]["id"] for metric in basis["metrics"] if metric["status"] == "ready"}
    valid = {(row["response_id"], row["question_id"]) for row in basis["evidence"] if row["state"] == "valid"}
    groups = [result.summary_sources, *(item.sources for item in result.themes), *(item.sources for item in result.suggested_actions)]
    for group in groups:
        _unique([(ref.kind, ref.question_id, ref.response_id) for ref in group])
        for ref in group:
            if ref.kind == "metric" and ref.question_id not in ready or ref.kind == "answer" and (ref.response_id, ref.question_id) not in valid:
                raise OutputError("Source outside the permitted input basis")
    if not ready and not valid:
        if result.themes or result.suggested_actions or result.summary_sources:
            raise OutputError("Empty input cannot support conclusions")
    elif not result.summary_sources:
        raise OutputError("Non-empty analysis requires summary sources")
    return result
