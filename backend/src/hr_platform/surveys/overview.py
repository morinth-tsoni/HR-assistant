"""One set of arithmetic for direction overviews and the company dashboard."""
from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta
import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from hr_platform.actions.models import HRAction
from hr_platform.auth.dependencies import AuthenticatedContext, get_authenticated_context
from hr_platform.cases.models import SurveyCase, SurveyInvitation
from hr_platform.database import get_database_session
from hr_platform.surveys.analysis import eligible_responses, utc
from hr_platform.surveys.metrics import METHOD_VERSION, MINIMUM_GROUP_SIZE, answer_state, question_metrics
from hr_platform.surveys.models import AnalysisVersion, Survey, SurveyResponse
from hr_platform.surveys.schemas import SurveyQuestion
from hr_platform.surveys.series import signature

router = APIRouter(prefix="/api/overview", tags=["overview"])
SCENARIOS = ("onboarding", "pulse", "exit")


def build_overview(database, date_from=None, date_to=None):
    if date_from and date_to and date_from > date_to:
        raise HTTPException(422, "The period starts after it ends")
    now = datetime.now(UTC)
    period = {"date_from": date_from.isoformat() if date_from else None, "date_to": date_to.isoformat() if date_to else None, "timezone": "UTC"}
    surveys = list(database.scalars(select(Survey).where(Survey.scenario.in_(SCENARIOS)).order_by(Survey.updated_at.desc(), Survey.id)))
    by_id = {row.id: row for row in surveys}
    query = select(SurveyResponse).join(Survey, Survey.id == SurveyResponse.survey_id).where(Survey.scenario.in_(SCENARIOS), Survey.status.in_(["published", "closed"]), SurveyResponse.submitted_at <= now)
    if date_from:
        query = query.where(SurveyResponse.submitted_at >= datetime.combine(date_from, time.min, UTC))
    if date_to and date_to != date.max:
        query = query.where(SurveyResponse.submitted_at < datetime.combine(date_to + timedelta(days=1), time.min, UTC))
    raw = defaultdict(list)
    for row in database.scalars(query.order_by(SurveyResponse.submitted_at, SurveyResponse.id)):
        raw[row.survey_id].append(row)
    invitations = {row.id: row for row in database.scalars(select(SurveyInvitation).join(Survey, Survey.id == SurveyInvitation.survey_id).where(Survey.scenario.in_(SCENARIOS)))}
    eligible = {survey.id: eligible_responses(survey, raw[survey.id], invitations) for survey in surveys}
    eligible_by_id = {row.id: row for rows in eligible.values() for row in rows}
    latest = {}
    for version in database.scalars(select(AnalysisVersion).join(Survey, Survey.id == AnalysisVersion.survey_id).where(Survey.scenario.in_(SCENARIOS)).order_by(AnalysisVersion.survey_id, AnalysisVersion.revision.desc())):
        latest.setdefault(version.survey_id, version)
    case_counts = defaultdict(int)
    for case in database.scalars(select(SurveyCase)):
        case_counts[case.case_type] += 1
    actions = list(database.scalars(select(HRAction).where(HRAction.removed_at.is_(None)).order_by(HRAction.due_date.asc().nulls_last(), HRAction.created_at, HRAction.id)))
    signals = []
    action_rows = []
    for action in actions:
        survey = by_id.get(action.survey_id)
        if survey is None:
            continue
        row = {"id": action.id, "title": action.description, "scenario": survey.scenario, "status": action.status, "due_date": action.due_date, "href": f"/actions/{action.id}"}
        if action.status in {"planned", "in_progress"}:
            action_rows.append(row)
            if action.due_date and action.due_date < now.date():
                signals.append({**row, "kind": "overdue_action"})
        elif action.status == "completed" and action.effect_state == "not_assessed":
            action_rows.append(row)
            signals.append({**row, "kind": "effect_pending"})
    for survey in surveys:
        if survey.status == "closed" and eligible[survey.id] and survey.id not in latest:
            signals.append({"id": survey.id, "kind": "review_pending", "title": survey.title, "scenario": survey.scenario, "response_count": len(eligible[survey.id]), "href": f"/surveys/{survey.id}/results"})
    directions = []
    for scenario in SCENARIOS:
        members = [survey for survey in surveys if survey.scenario == scenario]
        rows = [row for survey in members for row in eligible[survey.id]]
        cases = {invitations[row.invitation_id].case_id for row in rows if row.invitation_id in invitations}
        groups = {}
        for survey in members:
            if survey.status == "draft" or not eligible[survey.id]:
                continue
            for raw_question in survey.published_questions or []:
                question = SurveyQuestion.model_validate(raw_question)
                # Personal pooling never crosses a series or a changed question/context.
                key = json.dumps([survey.series_id or survey.id if survey.collection_kind == "personal" else survey.id, signature(raw_question), survey.objective or "", survey.company_context or ""], sort_keys=True, ensure_ascii=False)
                group = groups.setdefault(key, {"question": question, "survey_ids": set(), "rows": [], "personal": survey.collection_kind == "personal"})
                group["survey_ids"].add(survey.id)
                group["rows"].extend(eligible[survey.id])
        metrics = []
        for group in groups.values():
            group_rows = group["rows"]
            if group["personal"]:
                selected = {}
                for row in sorted(group_rows, key=lambda row: (utc(row.submitted_at), row.id)):
                    selected[invitations[row.invitation_id].case_id] = row
                group_rows = list(selected.values())
            metric = question_metrics(group["question"], [row.answers for row in group_rows])
            source_surveys = sorted(group["survey_ids"])
            metrics.append({**metric, "unit": "cases" if group["personal"] else "submissions", "base_count": len(group_rows), "survey_ids": source_surveys, "survey_titles": [by_id[key].title for key in source_surveys], "sources": [{"survey_id": row.survey_id, "response_id": row.id, "case_id": invitations[row.invitation_id].case_id} for row in group_rows] if group["personal"] else []})
        themes = []
        for survey in members:
            version = latest.get(survey.id)
            if not version:
                continue
            evidence = {(row["response_id"], row["question_id"]): row for row in version.snapshot.get("evidence", [])}
            question_map = {q["id"]: SurveyQuestion.model_validate(q) for q in survey.published_questions or []}
            for theme in version.themes:
                refs = []
                for ref in theme.get("sources", []):
                    row, saved = eligible_by_id.get(ref["response_id"]), evidence.get((ref["response_id"], ref["question_id"]))
                    question = question_map.get(ref["question_id"])
                    if row and row.survey_id == survey.id and saved and question and isinstance(row.answers, dict) and answer_state(question, row.answers.get(question.id)) == "valid" and row.answers.get(question.id) == saved.get("value"):
                        refs.append((row, question))
                metric_only = not theme.get("sources") and theme.get("metric_sources") and version.snapshot.get("period") == period
                if not refs and not metric_only:
                    continue
                response_ids = {row.id for row, _ in refs}
                theme_cases = {invitations[row.invitation_id].case_id for row, _ in refs if row.invitation_id in invitations}
                themes.append({"id": theme["id"], "title": theme["title"], "description": theme.get("description", ""), "survey_id": survey.id, "survey_title": survey.title, "revision": version.revision, "response_count": len(response_ids), "comment_count": sum(question.type == "text" for _, question in refs), "case_count": len(theme_cases) if scenario != "pulse" and refs else None, "metric_source_count": len(theme.get("metric_sources", [])) if version.snapshot.get("period") == period else 0, "href": f"/surveys/{survey.id}/results?version={version.revision}#theme-{theme['id']}"})
        directions.append({"scenario": scenario, "response_count": len(rows), "case_count": len(cases) if scenario != "pulse" else None, "workspace_case_count": case_counts[scenario] if scenario != "pulse" else None, "unidentified_response_count": sum(len(eligible[s.id]) for s in members if s.collection_kind == "common"), "excluded_count": sum(len(raw[s.id]) - len(eligible[s.id]) for s in members), "active_count": sum(s.status == "published" for s in members), "draft_count": sum(s.status == "draft" for s in members), "closed_count": sum(s.status == "closed" for s in members), "metrics": metrics, "themes": themes, "surveys": [{"id": s.id, "title": s.title, "status": s.status, "series_id": s.series_id, "response_count": len(eligible[s.id]), "case_count": len({invitations[r.invitation_id].case_id for r in eligible[s.id] if r.invitation_id in invitations}) if scenario != "pulse" else None} for s in members]})
    work = sorted(surveys, key=lambda s: ({"published": 0, "draft": 1, "closed": 2}[s.status], -utc(s.updated_at).timestamp(), s.id))
    return {"period": period, "generated_at": now.isoformat(), "method_version": METHOD_VERSION, "minimum_group_size": MINIMUM_GROUP_SIZE, "directions": directions, "signals_total": len(signals), "signals": signals[:20], "work_total": len(work), "work": [{"id": s.id, "title": s.title, "scenario": s.scenario, "status": s.status, "href": f"/surveys/{s.id}/{'collection' if s.status == 'published' else 'questions' if s.status == 'draft' else 'results'}"} for s in work[:10]], "actions_total": len(action_rows), "actions": action_rows[:10]}


@router.get("")
def overview(date_from: date | None = None, date_to: date | None = None, _: AuthenticatedContext = Depends(get_authenticated_context), database: Session = Depends(get_database_session)):
    return build_overview(database, date_from, date_to)


@router.get("/{scenario}")
def direction_overview(scenario: str, date_from: date | None = None, date_to: date | None = None, _: AuthenticatedContext = Depends(get_authenticated_context), database: Session = Depends(get_database_session)):
    if scenario not in SCENARIOS:
        raise HTTPException(404, "Direction not found")
    result = build_overview(database, date_from, date_to)
    direction = next(item for item in result["directions"] if item["scenario"] == scenario)
    return {key: result[key] for key in ("period", "generated_at", "method_version", "minimum_group_size")} | {"direction": direction}
