from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta
import hashlib
import json

from fastapi import HTTPException
from sqlalchemy import select

from hr_platform.cases.models import SurveyInvitation
from hr_platform.surveys.metrics import METHOD_VERSION, MINIMUM_GROUP_SIZE, answer_state, question_metrics
from hr_platform.surveys.models import SurveyResponse
from hr_platform.surveys.schemas import SurveyQuestion


def utc(value):
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def eligible_responses(survey, rows, invitations):
    return [row for row in rows if survey.collection_kind != "personal" or row.invitation_id in invitations and invitations[row.invitation_id].completed_at is not None and not row.is_generated_demo]


def calculate_analysis(survey, database, *, date_from=None, date_to=None, visible_sources=False):
    if survey.status not in {"published", "closed"}:
        raise HTTPException(status_code=409, detail="Publish the survey before viewing results")
    if date_from and date_to and date_from > date_to:
        raise HTTPException(status_code=422, detail="The period starts after it ends")
    now = datetime.now(UTC)
    query = select(SurveyResponse).where(SurveyResponse.survey_id == survey.id, SurveyResponse.submitted_at <= now)
    if date_from:
        query = query.where(SurveyResponse.submitted_at >= datetime.combine(date_from, time.min, UTC))
    if date_to:
        # Avoid date.max overflow while keeping the upper bound exclusive.
        if date_to != date.max:
            query = query.where(SurveyResponse.submitted_at < datetime.combine(date_to + timedelta(days=1), time.min, UTC))
    rows = list(database.scalars(query.order_by(SurveyResponse.submitted_at, SurveyResponse.id)))
    invitations = {row.id: row for row in database.scalars(select(SurveyInvitation).where(SurveyInvitation.survey_id == survey.id))}
    personal = survey.collection_kind == "personal"
    eligible = eligible_responses(survey, rows, invitations)
    questions = [SurveyQuestion.model_validate(raw) for raw in survey.published_questions or []]
    metrics = [question_metrics(question, [row.answers for row in eligible]) for question in questions]
    evidence, legacy = [], defaultdict(list)
    identities = {}
    fingerprint_rows = []
    for index, row in enumerate(eligible):
        invitation = invitations.get(row.invitation_id) if personal else None
        identities[row.id] = invitation.case_id if invitation else None
        fingerprint_rows.append({"id": row.id, "answers": row.answers, "submitted_at": utc(row.submitted_at).isoformat(), "language": row.language, "case_id": identities[row.id], "invitation_id": row.invitation_id, "person_name": invitation.person_name_snapshot if invitation else None})
        if not visible_sources:
            continue
        for question in questions:
            value = row.answers.get(question.id) if isinstance(row.answers, dict) else None
            item = {"response_id": row.id, "question_id": question.id, "value": value, "state": answer_state(question, value), "language": row.language, "submitted_at": utc(row.submitted_at).isoformat(), "ordinal": index + 1, "case_id": identities[row.id], "person_name": invitation.person_name_snapshot if invitation else None}
            evidence.append(item)
            category = (row.comment_categories or {}).get(question.id)
            if category and question.type == "text" and item["state"] == "valid":
                legacy[category].append({"response_id": row.id, "question_id": question.id})
    period = {"date_from": date_from.isoformat() if date_from else None, "date_to": date_to.isoformat() if date_to else None, "timezone": "UTC"}
    eligible_ids = {row.id for row in eligible}
    basis = {"method_version": METHOD_VERSION, "survey_id": survey.id, "survey_revision": survey.revision, "status": survey.status, "collection_kind": survey.collection_kind, "period": period, "questions": survey.published_questions, "rows": fingerprint_rows, "excluded_ids": [row.id for row in rows if row.id not in eligible_ids]}
    fingerprint = hashlib.sha256(json.dumps(basis, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
    return {"survey_id": survey.id, "title": survey.title, "survey_status": survey.status, "collection_kind": survey.collection_kind, "method_version": METHOD_VERSION, "period": period, "generated_at": now.isoformat(), "fingerprint": fingerprint, "total_responses": len(eligible), "excluded_count": len(rows) - len(eligible), "case_count": len(set(identities.values())) if personal else None, "minimum_group_size": MINIMUM_GROUP_SIZE, "status": "empty" if not eligible else "ready" if any(item["status"] == "ready" for item in metrics) else "insufficient_data", "source_access": visible_sources, "questions": metrics, "evidence": evidence, "legacy_themes": [{"title": title, "sources": sources} for title, sources in sorted(legacy.items())]}


def checked_themes(themes, snapshot):
    sources = {(item["response_id"], item["question_id"]): item for item in snapshot["evidence"]}
    text_ids = {item["question"]["id"] for item in snapshot["questions"] if item["question"]["type"] == "text"}
    ready_ids = {item["question"]["id"] for item in snapshot["questions"] if item.get("status") == "ready"}
    result = []
    for theme in themes:
        keys = [(ref.response_id, ref.question_id) for ref in theme.sources]
        if any(key not in sources or sources[key]["state"] != "valid" for key in keys):
            raise HTTPException(status_code=422, detail="Every theme source must be a valid answer in the selected survey and period")
        if any(question_id not in ready_ids for question_id in theme.metric_sources):
            raise HTTPException(status_code=422, detail="Every metric source must be ready in the selected survey and period")
        cases = {sources[key]["case_id"] for key in keys if sources[key]["case_id"]}
        result.append({**theme.model_dump(mode="json"), "source_count": len(keys) + len(theme.metric_sources), "metric_source_count": len(theme.metric_sources), "comment_count": sum(key[1] in text_ids for key in keys), "response_count": len({key[0] for key in keys}), "case_count": len(cases) if keys and snapshot["collection_kind"] == "personal" else None})
    return result
