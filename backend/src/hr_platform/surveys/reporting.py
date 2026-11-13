from collections import Counter

from hr_platform.surveys.models import Survey, SurveyResponse
from hr_platform.surveys.metrics import MINIMUM_GROUP_SIZE, answer_state, question_metrics
from hr_platform.surveys.report_schemas import ActionsRead, DemoComment, QuestionReport, SurveyReport, ThemeCount
from hr_platform.surveys.schemas import QuestionType, SurveyQuestion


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
        metrics = question_metrics(question, [response.answers for response in responses])
        question_reports.append(QuestionReport.model_validate(metrics))
        if demo_mode and question.type == QuestionType.TEXT:
            for response in responses:
                value = response.answers.get(question.id) if isinstance(response.answers, dict) else None
                if answer_state(question, value) != "valid":
                    continue
                category = (response.comment_categories or {}).get(question.id)
                comments.append(DemoComment(response_id=response.id, question_id=question.id, text=value.strip(), language=response.language, category=category))
                if category:
                    themes[category] += 1
    return SurveyReport(
        survey_id=survey.id, title=survey.title, total_responses=len(responses),
        status="empty" if not responses else "ready" if any(item.status == "ready" for item in question_reports) else "insufficient_data",
        minimum_group_size=MINIMUM_GROUP_SIZE, demo_mode=demo_mode, questions=question_reports,
        comments=comments, themes=[ThemeCount(category=category, comment_count=count) for category, count in sorted(themes.items())],
        actions=actions_for(survey),
    )
