from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from hr_platform.ai.models import AIJob, AIQueueGate
from hr_platform.ai.service import JobCreate, create_job, serialize_job
from hr_platform.ai.settings import AIUnavailable, get_ai_settings
from hr_platform.auth.dependencies import AuthenticatedContext, get_authenticated_context, require_csrf
from hr_platform.database import get_database_session, require_demo_database
from hr_platform.surveys.analysis import utc
from hr_platform.surveys.router import get_company_survey
from hr_platform.settings import is_demo_mode

router = APIRouter(prefix="/api", tags=["synthetic AI proposals"])


@router.get("/ai/status")
def status(_: AuthenticatedContext = Depends(get_authenticated_context), database: Session = Depends(get_database_session)):
    try:
        settings = get_ai_settings()
        require_demo_database(database)
    except AIUnavailable as error:
        return {"enabled": False, "reason": str(error), "model": None, "worker_recent": False, "can_view_jobs": is_demo_mode()}
    gate = database.get(AIQueueGate, 1)
    recent = bool(gate and gate.heartbeat_at and (datetime.now(UTC) - utc(gate.heartbeat_at)).total_seconds() < 180)
    return {"enabled": not bool(gate and gate.paused_reason), "reason": gate.paused_reason if gate else None, "model": settings.model, "worker_recent": recent, "can_view_jobs": True}


@router.post("/surveys/{survey_id}/ai/jobs", status_code=201)
def add_job(survey_id: str, payload: JobCreate, context: AuthenticatedContext = Depends(require_csrf), database: Session = Depends(get_database_session)):
    return create_job(survey_id, payload, context, database)


@router.get("/surveys/{survey_id}/ai/jobs")
def list_jobs(survey_id: str, limit: int = Query(20, ge=1, le=50), _: AuthenticatedContext = Depends(get_authenticated_context), database: Session = Depends(get_database_session)):
    require_demo_database(database)
    get_company_survey(survey_id, database)
    return [serialize_job(job, database, detailed=False) for job in database.scalars(select(AIJob).where(AIJob.survey_id == survey_id).order_by(AIJob.created_at.desc(), AIJob.id).limit(limit))]


@router.get("/ai/jobs/{job_id}")
def read_job(job_id: str, _: AuthenticatedContext = Depends(get_authenticated_context), database: Session = Depends(get_database_session)):
    require_demo_database(database)
    job = database.get(AIJob, job_id)
    if not job:
        raise HTTPException(404, "AI job not found")
    return serialize_job(job, database)
