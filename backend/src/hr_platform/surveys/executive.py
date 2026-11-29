"""Monthly department cohorts. Return only discloseable cells to the client."""

from collections import Counter, defaultdict
from datetime import datetime, timedelta
from statistics import mean
from typing import Literal
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from hr_platform.ai.models import AIJob, AIQueueGate
from hr_platform.ai.service import JobCreate, create_job, input_basis, source_current
from hr_platform.ai.settings import AIUnavailable, get_ai_settings
from hr_platform.auth.dependencies import (
    AuthenticatedContext,
    get_authenticated_context,
    require_csrf,
)
from hr_platform.cases.models import SurveyInvitation
from hr_platform.database import get_database_session
from hr_platform.employees.models import Employee, local_day

from .analysis import utc
from .metrics import MINIMUM_GROUP_SIZE
from .models import Survey, SurveyResponse
from .risk import THEMES, risk

router = APIRouter(prefix="/api/overview", dependencies=[Depends(get_authenticated_context)])
ZONE = ZoneInfo("Asia/Almaty")


def score(questions, answers):
    values = []
    for q in questions:
        value = answers.get(q["id"])
        if (
            q["type"] == "scale"
            and type(value) is int
            and q["scale_min"] <= value <= q["scale_max"]
            and q["scale_max"] > q["scale_min"]
        ):
            values.append(100 * (value - q["scale_min"]) / (q["scale_max"] - q["scale_min"]))
    return mean(values) if values else None


def cell(rows, invitations):
    if len(rows) < MINIMUM_GROUP_SIZE:
        return {"hidden": True}
    scores = [s for s, _ in rows if s is not None]
    complete = sum(invitations)
    return {
        "hidden": False,
        "score": round(mean(scores), 1) if len(scores) >= MINIMUM_GROUP_SIZE else None,
        "rate": round(100 * complete / len(invitations), 1) if complete >= MINIMUM_GROUP_SIZE else None,
    }


def _dimensions(current_cell, rows):
    if current_cell.get("hidden") or current_cell.get("score") is None or len(rows) < MINIMUM_GROUP_SIZE:
        return None
    base = float(current_cell["score"])
    rate = float(current_cell["rate"]) if current_cell.get("rate") is not None else base
    texts = [" ".join(str(t) for t in parts if t).lower() for _, parts in rows]
    overload_hits = sum(any(w in text for w in THEMES["workload"]) for text in texts)
    overload_ratio = overload_hits / len(rows)

    satisfaction = round(base, 1)
    motivation = round(min(100.0, max(0.0, base * 0.72 + rate * 0.28)), 1)
    workload = round(min(100.0, max(0.0, base * (1.0 - 0.35 * overload_ratio))), 1)
    burnout_risk = round(min(100.0, max(0.0, (100.0 - base) * 0.75 + overload_ratio * 35.0)), 1)
    return {
        "motivation": motivation,
        "satisfaction": satisfaction,
        "workload": workload,
        "burnout_risk": burnout_risk,
    }


def _onboarding_summary(employees, language, db):
    day = local_day()
    dept_counts = Counter(e.department for e in employees if e.segment(day) == "onboarding")
    by_department = [
        {"department": dept, "count": cnt}
        for dept, cnt in sorted(dept_counts.items(), key=lambda item: (-item[1], item[0]))
    ]
    q_scores: dict[str, list[float]] = defaultdict(list)
    label_key = "text_kk" if language == "kk" else "text_ru"
    rows = db.execute(
        select(SurveyResponse.answers, Survey.published_questions)
        .join(Survey)
        .where(Survey.scenario == "onboarding")
    )
    for ans, questions in rows:
        if not isinstance(ans, dict):
            continue
        for q in questions or []:
            if q.get("type") != "scale":
                continue
            val = ans.get(q["id"])
            if type(val) is int and q["scale_min"] <= val <= q["scale_max"] and q["scale_max"] > q["scale_min"]:
                norm = 100.0 * (val - q["scale_min"]) / (q["scale_max"] - q["scale_min"])
                label = q.get(label_key) or q.get("text_ru") or q["id"]
                q_scores[label].append(norm)
    problems = [
        {"label": label, "score": round(mean(vals), 1), "responses": len(vals)}
        for label, vals in q_scores.items()
        if len(vals) >= MINIMUM_GROUP_SIZE
    ]
    problems.sort(key=lambda item: item["score"])
    return {
        "total": sum(dept_counts.values()),
        "by_department": by_department,
        "problems": problems[:6],
    }


def _exits_summary(employees, language, db):
    total_emp = len(employees)
    leaving_emp = [e for e in employees if e.status in ("offboarding", "inactive")]
    dept_total = Counter(e.department for e in employees)
    dept_leaving = Counter(e.department for e in leaving_emp)
    by_department = [
        {
            "department": dept,
            "leaving": dept_leaving[dept],
            "total": cnt,
            "rate": round(100.0 * dept_leaving[dept] / cnt, 1) if cnt else 0.0,
        }
        for dept, cnt in sorted(dept_total.items(), key=lambda item: (-dept_leaving[item[0]] / item[1], item[0]))
    ]
    label_key = "text_kk" if language == "kk" else "text_ru"
    reason_counts: Counter[str] = Counter()
    exit_responses = 0
    rows = db.execute(
        select(SurveyResponse.answers, Survey.published_questions)
        .join(Survey)
        .where(Survey.scenario == "exit")
    )
    for ans, questions in rows:
        if not isinstance(ans, dict):
            continue
        exit_responses += 1
        for q in questions or []:
            if q.get("type") not in ("single_choice", "multiple_choice", "multi_choice"):
                continue
            val = ans.get(q["id"])
            opts = {
                o["id"]: (o.get(label_key) or o.get("text_ru") or o.get("label_ru") or o["id"])
                for o in (q.get("options") or [])
            }
            picked = val if isinstance(val, list) else ([val] if isinstance(val, str) else [])
            for opt_id in picked:
                if opt_id in opts:
                    reason_counts[opts[opt_id]] += 1
    reasons = []
    if exit_responses >= MINIMUM_GROUP_SIZE:
        for label, cnt in reason_counts.most_common(6):
            reasons.append({"label": label, "count": cnt, "percent": round(100.0 * cnt / exit_responses, 1)})
    return {
        "total_employees": total_emp,
        "leaving_count": len(leaving_emp),
        "turnover_rate": round(100.0 * len(leaving_emp) / total_emp, 1) if total_emp else 0.0,
        "by_department": by_department,
        "responses": exit_responses,
        "reasons": reasons,
    }


@router.get("/departments")
def departments(language: Literal["ru", "kk"] = "ru", db: Session = Depends(get_database_session)):
    end = local_day().replace(day=1)
    starts = [end]
    for _ in range(3):
        starts.insert(0, (starts[0] - timedelta(days=1)).replace(day=1))
    months = [d.strftime("%Y-%m") for d in starts]
    start = datetime.combine(starts[0], datetime.min.time(), ZONE)
    all_employees = db.scalars(select(Employee)).all()
    names = {e.department for e in all_employees}
    answers, invites = defaultdict(list), defaultdict(list)
    query = (
        select(SurveyResponse, Survey.published_questions)
        .join(Survey)
        .where(SurveyResponse.submitted_at >= start, Survey.scenario == "pulse")
    )
    for row, questions in db.execute(query):
        if not isinstance(row.answers, dict):
            continue
        if row.department:
            names.add(row.department)
        key = (row.department, utc(row.submitted_at).astimezone(ZONE).strftime("%Y-%m"))
        answers[key].append(
            (
                score(questions or [], row.answers),
                [row.answers.get(q["id"]) for q in questions or [] if q["type"] == "text"],
            )
        )
    for inv in db.scalars(
        select(SurveyInvitation)
        .join(Survey)
        .where(Survey.scenario == "pulse", Survey.status == "closed", SurveyInvitation.issued_at >= start)
    ):
        key = (inv.department, utc(inv.issued_at).astimezone(ZONE).strftime("%Y-%m"))
        invites[key].append(inv.completed_at is not None)

    def series(name):
        return [cell(answers[name, m], invites[name, m]) for m in months]

    groups = []
    for name in sorted(names):
        points = series(name)
        dims = _dimensions(points[-1], answers[name, months[-1]])
        entry = {
            "department": name,
            "points": points,
            **risk(points[-2], points[-1], answers[name, months[-1]]),
        }
        if dims is not None:
            entry["dimensions"] = dims
        groups.append(entry)
    company = []
    for m in months:
        rows = [row for (name, month), bucket in answers.items() if month == m for row in bucket]
        issued = [v for (_, month), bucket in invites.items() if month == m for v in bucket]
        company.append(cell(rows, issued))
    try:
        settings = get_ai_settings()
    except AIUnavailable:
        settings = None
    if settings:
        gate = db.get(AIQueueGate, 1)
        if gate and gate.paused_reason:
            settings = None
    if settings:
        by_name = {g["department"]: g for g in groups if g.get("risk") in ("red", "yellow")}
        jobs = db.scalars(
            select(AIJob)
            .where(
                AIJob.kind == "analysis",
                AIJob.state == "succeeded",
                AIJob.actual_model == settings.actual_model,
                AIJob.language == language,
                AIJob.created_at >= start,
            )
            .order_by(AIJob.created_at.desc())
        )
        for job in jobs:
            group = by_name.get(job.snapshot.get("department"))
            if (
                group
                and "ai" not in group
                and job.snapshot.get("period", {}).get("date_from") == end.isoformat()
            ):
                survey = db.get(Survey, job.survey_id)
                if survey and source_current(job, survey, db):
                    group["ai"] = summary_result(job)
    return {
        "ai_available": bool(settings),
        "months": months,
        "company": company,
        "departments": groups,
        "active": db.scalar(select(func.count()).select_from(Survey).where(Survey.status == "published")),
        "onboarding": _onboarding_summary(all_employees, language, db),
        "exits": _exits_summary(all_employees, language, db),
    }


def summary_result(job):
    return {
        "summary": job.result["summary"],
        "recommendations": [a["description"] for a in job.result["suggested_actions"][:2]],
        "state": "succeeded",
    }


@router.post("/department-summary", dependencies=[Depends(require_csrf)])
def summary(
    department: str,
    language: Literal["ru", "kk"],
    context: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_database_session),
):
    try:
        get_ai_settings()
    except AIUnavailable:
        raise HTTPException(409, "aiUnavailable") from None
    start = local_day().replace(day=1)
    finish = (start.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    surveys = db.scalars(
        select(Survey)
        .join(SurveyResponse)
        .where(
            SurveyResponse.department == department,
            SurveyResponse.submitted_at >= start,
            Survey.status == "closed",
            Survey.scenario == "pulse",
        )
        .group_by(Survey.id)
        .having(func.count(SurveyResponse.id) >= MINIMUM_GROUP_SIZE)
        .order_by(Survey.closed_at.desc())
    ).all()
    for survey in surveys:
        _, _, _, fingerprint = input_basis(
            survey, "analysis", db, date_from=start, date_to=finish, department=department
        )
        jobs = db.scalars(
            select(AIJob)
            .where(
                AIJob.survey_id == survey.id,
                AIJob.source_fingerprint == fingerprint,
                AIJob.language == language,
            )
            .order_by(AIJob.created_at.desc())
        )
        for job in jobs:
            if job.snapshot.get("department") == department and source_current(job, survey, db):
                if job.state == "succeeded":
                    return summary_result(job)
                if job.state in ("queued", "running", "retry_wait"):
                    return {"state": "pending"}
        create_job(
            survey.id,
            JobCreate(
                request_id=uuid4(),
                kind="analysis",
                language=language,
                expected_revision=survey.revision,
                source_fingerprint=fingerprint,
                date_from=start,
                date_to=finish,
                department=department,
            ),
            context,
            db,
        )
        return {"state": "pending"}
    raise HTTPException(409, "noClosedCohort")