"""One durable handler. Provider calls are outside database transactions."""
import argparse
from copy import deepcopy
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
import time
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from hr_platform.ai.gemini import Generation, GeminiProbe, ProviderError
from hr_platform.ai.models import AIJob, AIQueueGate
from hr_platform.ai.prompts import prompt_signature
from hr_platform.ai.service import source_current
from hr_platform.ai.settings import AIUnavailable, get_ai_settings
from hr_platform.database import get_database_engine, require_demo_database
from hr_platform.surveys.analysis import utc
from hr_platform.surveys.models import Survey

LEASE_SECONDS = 120
MIN_INTERVAL_SECONDS = 15
MAX_ATTEMPTS = 3


@dataclass(frozen=True)
class ClaimedJob:
    id: str
    survey_id: str
    token: str
    kind: str
    language: str
    basis: dict
    expected_model: str


def initialize_gate(engine):
    with Session(engine) as database:
        require_demo_database(database)
        if not database.get(AIQueueGate, 1):
            database.add(AIQueueGate(id=1, next_request_at=datetime(1970, 1, 1, tzinfo=UTC)))
            try:
                database.commit()
            except IntegrityError:
                database.rollback()  # Another handler initialized the singleton.


def claim_next(engine, settings, *, now=None):
    now = now or datetime.now(UTC)
    with Session(engine) as database:
        require_demo_database(database)
        gate = database.scalar(select(AIQueueGate).where(AIQueueGate.id == 1).with_for_update())
        if gate is None:
            raise RuntimeError("Initialize the AI queue before processing")
        gate.heartbeat_at = now
        expired = list(database.scalars(select(AIJob).where(AIJob.state == "running", AIJob.lease_until <= now).with_for_update(skip_locked=True)))
        for job in expired:
            job.attempt_token = None
            job.lease_until = None
            job.error_code = "lease_expired"
            job.state = "failed" if job.attempts >= MAX_ATTEMPTS else "retry_wait"
            job.available_at = now
            job.finished_at = now if job.state == "failed" else None
        database.flush()
        if gate.paused_reason or utc(gate.next_request_at) > now:
            database.commit()
            return None
        job = database.scalar(select(AIJob).where(AIJob.state.in_(("queued", "retry_wait")), AIJob.available_at <= now).order_by(AIJob.available_at, AIJob.created_at, AIJob.id).with_for_update(skip_locked=True).limit(1))
        if job is None:
            database.commit()
            return None
        if job.requested_model != settings.model or job.expected_model != settings.actual_model or job.prompt_signature != prompt_signature(job.kind):
            job.state, job.error_code, job.finished_at = "stale", "configuration_changed", now
            database.commit()
            return None
        survey = database.get(Survey, job.survey_id)
        if survey is None or not source_current(job, survey, database):
            job.state, job.error_code, job.finished_at = "stale", "source_changed", now
            database.commit()
            return None
        job.state = "running"
        job.attempts += 1
        job.started_at = job.started_at or now
        job.lease_until = now + timedelta(seconds=LEASE_SECONDS)
        job.attempt_token = str(uuid4())
        job.error_code = None
        gate.next_request_at = now + timedelta(seconds=MIN_INTERVAL_SECONDS)
        claimed = ClaimedJob(job.id, job.survey_id, job.attempt_token, job.kind, job.language, deepcopy(job.basis), job.expected_model)
        database.commit()
        return claimed


def finish(engine, claimed, *, generated=None, error=None, now=None):
    now = now or datetime.now(UTC)
    with Session(engine) as database:
        require_demo_database(database)
        pause_reason = "quota_exhausted" if error and error.code == "quota_exhausted" else "qualification_outdated" if generated and generated.actual_model != claimed.expected_model else None
        queue_gate = database.scalar(select(AIQueueGate).where(AIQueueGate.id == 1).with_for_update()) if pause_reason else None
        # Same lock order as survey edits; never lock the queue gate while
        # holding a job lock (claim takes gate -> job).
        survey = database.scalar(select(Survey).where(Survey.id == claimed.survey_id).with_for_update())
        job = database.scalar(select(AIJob).where(AIJob.id == claimed.id).with_for_update())
        if job is None or job.state != "running" or job.attempt_token != claimed.token:
            return False
        if queue_gate:
            queue_gate.paused_reason = pause_reason
        job.attempt_token, job.lease_until = None, None
        job.finished_at = now
        if survey is None or not source_current(job, survey, database):
            job.state, job.error_code = "stale", "source_changed"
        elif error:
            job.error_code = error.code
            if error.code in {"network_failure", "provider_unavailable"} and job.attempts < MAX_ATTEMPTS:
                job.state = "retry_wait"
                job.available_at = now + timedelta(seconds=15 if job.attempts == 1 else 60)
                job.finished_at = None
            else:
                job.state = "failed"
        elif generated.actual_model != job.expected_model:
            job.state, job.error_code = "failed", "model_version_changed"
        else:
            # Defend the persistence boundary even if a test/custom adapter
            # returned unvalidated data. The live adapter performs this too.
            from hr_platform.ai.contracts import OutputError, validate_result
            from hr_platform.ai.prompts import canonical
            try:
                checked = validate_result(job.kind, job.basis, canonical(generated.result))
                job.result = checked.model_dump(mode="json")
                job.actual_model = generated.actual_model
                job.usage = generated.usage
                job.state, job.error_code = "succeeded", None
            except (OutputError, ValueError):
                job.state, job.error_code = "failed", "invalid_result"
        database.commit()
    return True


def run_once(engine, settings, *, provider=None, now=None):
    claimed = claim_next(engine, settings, now=now)
    if claimed is None:
        return False
    provider = provider or GeminiProbe(settings.key, settings.model)
    try:
        generated = provider.generate(claimed.kind, claimed.language, claimed.basis)
    except ProviderError as error:
        finish(engine, claimed, error=error, now=now)
    except Exception:
        # Do not echo an exception that may contain credentials or answers.
        finish(engine, claimed, error=ProviderError("handler_failure"), now=now)
    else:
        finish(engine, claimed, generated=generated, now=now)
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--resume", "--resume-quota", dest="resume", action="store_true", help="Explicitly resume after checking quota and current model qualification")
    args = parser.parse_args()
    try:
        settings = get_ai_settings()
    except AIUnavailable as error:
        raise SystemExit("AI worker unavailable: " + str(error)) from None
    engine = get_database_engine()
    initialize_gate(engine)
    if args.resume:
        with Session(engine) as database:
            gate = database.scalar(select(AIQueueGate).where(AIQueueGate.id == 1).with_for_update())
            gate.paused_reason = None
            database.commit()
        print("AI queue resumed; persisted intervals and attempts retained")
        return
    while True:
        run_once(engine, settings)
        if args.once:
            return
        time.sleep(2)


if __name__ == "__main__":
    main()
