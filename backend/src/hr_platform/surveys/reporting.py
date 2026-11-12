from collections import Counter

from hr_platform.surveys.models import Survey, SurveyResponse
from hr_platform.surveys.report_schemas import ActionsRead, DemoComment, QuestionReport, ScaleBucket, SurveyReport, ThemeCount
from hr_platform.surveys.schemas import QuestionType, SurveyQuestion


# Demonstration display threshold, NOT an approved privacy/statistical pilot policy.
MINIMUM_GROUP_SIZE = 5


def report_status(count: int) -> str:
    return "empty" if count == 0 else "insufficient_data" if count < MINIMUM_GROUP_SIZE else "ready"


def actions_for(survey: Survey) -> ActionsRead:
    return ActionsRead(items=survey.action_plan, revision=survey.actions_revision, updated_at=survey.actions_updated_at)


def build_report(survey: Survey, responses: list[SurveyResponse], *, demo_mode: bool) -> SurveyReport:
    question_reports = []
    comments = []
    themes: Counter[str] = Counter()
    for raw_question in survey.published_questions or []:
        question = SurveyQuestion.model_validate(raw_question)
        valid: list[int | str] = []
        missing = invalid = 0
        for response in responses:
            answers = response.answers if isinstance(response.answers, dict) else {}
            value = answers.get(question.id)
            if value is None or (isinstance(value, str) and not value.strip()):
                missing += 1
                continue
            if question.type == QuestionType.SCALE:
                acceptable = type(value) is int and question.scale_min <= value <= question.scale_max
            else:
                acceptable = isinstance(value, str) and len(value) <= 4000
            if not acceptable:
                invalid += 1
                continue
            valid.append(value)
            if demo_mode and question.type == QuestionType.TEXT:
                category = (response.comment_categories or {}).get(question.id)
                comments.append(DemoComment(response_id=response.id, question_id=question.id, text=value.strip(), language=response.language, category=category))
                if category:
                    themes[category] += 1
        mean = distribution = None
        if question.type == QuestionType.SCALE and len(valid) >= MINIMUM_GROUP_SIZE:
            counts = Counter(valid)
            mean = round(sum(valid) / len(valid), 2)
            distribution = [ScaleBucket(value=score, count=counts[score], percent=round(100 * counts[score] / len(valid), 1)) for score in range(question.scale_min, question.scale_max + 1)]
        question_reports.append(QuestionReport(question=question, valid_count=len(valid), missing_count=missing, invalid_count=invalid, status=report_status(len(valid)), mean=mean, distribution=distribution))
    return SurveyReport(
        survey_id=survey.id, title=survey.title, total_responses=len(responses),
        status="empty" if not responses else "ready" if any(item.status == "ready" for item in question_reports) else "insufficient_data",
        minimum_group_size=MINIMUM_GROUP_SIZE, demo_mode=demo_mode, questions=question_reports,
        comments=comments, themes=[ThemeCount(category=category, comment_count=count) for category, count in sorted(themes.items())],
        actions=actions_for(survey),
    )
