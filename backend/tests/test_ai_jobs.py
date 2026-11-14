"""Synthetic, injected provider only; this suite never qualifies a live model."""
from datetime import UTC, datetime, timedelta
import json
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from hr_platform.ai.contracts import VERSION
from hr_platform.ai.gemini import Generation, ProviderError
from hr_platform.ai.models import AIJob, AIQueueGate
from hr_platform.ai.prompts import prompt_signature
from hr_platform.ai.settings import AIUnavailable, get_ai_settings
from hr_platform.ai.worker import claim_next, finish, initialize_gate, run_once
from hr_platform.database import InstanceSettings
from hr_platform.surveys.models import Survey
from test_product_foundation import account, workspace
from test_personal_collection import prepare, VALID

pytestmark = pytest.mark.anyio


@pytest.fixture
def ai_workspace(workspace, monkeypatch, tmp_path):
    app, engine = workspace
    monkeypatch.setenv("APP_DATA_MODE", "demo")
    monkeypatch.setenv("AI_ENABLED", "true")
    monkeypatch.setenv("AI_FREE_PROJECT_CONFIRMED", "true")
    monkeypatch.setenv("AI_MODEL", "gemini-test")
    monkeypatch.setenv("GEMINI_API_KEY", "TEST-ONLY-SECRET")
    receipt = {"version": VERSION, "verdict": "qualified_for_synthetic_demo", "requested_model": "gemini-test", "actual_model": "gemini-test-001", "expected_count": 18, "completed_count": 18, "missing": [], "rejected": [], "unreviewed": [], "prompt_signatures": {kind: prompt_signature(kind) for kind in ("questions", "analysis")}}
    path = tmp_path / "artificial-test-receipt.json"
    path.write_text(json.dumps(receipt), encoding="utf-8")
    monkeypatch.setenv("AI_QUALIFICATION_FILE", str(path))
    with Session(engine) as database:
        database.get(InstanceSettings, 1).data_mode = "demo"
        database.commit()
    initialize_gate(engine)
    return app, engine


class Provider:
    def __init__(self, error=None):
        self.error, self.calls = error, []

    def generate(self, kind, language, basis):
        self.calls.append((kind, language, basis))
        if self.error:
            raise self.error
        if kind == "questions":
            q = basis["questions"][0]
            result = {"suggestions": [{"question_id": q["id"], "text_ru": "Тестовое предложение, не живая генерация", "text_kk": "Тест ұсынысы, нақты генерация емес", "options": q["options"], "reason": "CI test only"}], "limitations": ["Artificial test adapter"]}
        else:
            source = next(row for row in basis["evidence"] if row["state"] == "valid")
            ref = {"kind": "answer", "response_id": source["response_id"], "question_id": source["question_id"]}
            result = {"summary": "Artificial test summary", "summary_sources": [ref], "themes": [{"title": "Test hypothesis", "interpretation": "May need HR review", "kind": "hypothesis", "sources": [ref]}], "suggested_actions": [{"description": "Check the synthetic process", "expected_result": "A test improvement", "sources": [ref]}], "limitations": ["Synthetic test adapter only"]}
        return Generation(result, "gemini-test-001", {"totalTokenCount": 12})


async def draft(hr):
    result = await hr.post("/api/surveys", json={"title": "Synthetic AI test", "scenario": "pulse", "template_id": "pulse_workload", "objective": "Test objective"})
    assert result.status_code == 201
    return result.json()


def command(survey, **changes):
    return {"request_id": str(uuid4()), "kind": "questions", "language": "ru", "expected_revision": survey["revision"], **changes}


async def test_jobs_shared_auth_idempotency_no_side_effects_and_current_source(ai_workspace):
    app, engine = ai_workspace
    async with account(app, "hr@example.test") as hr, account(app, "peer@example.test") as peer, account(app, None) as guest:
        survey = await draft(hr)
        endpoint = f"/api/surveys/{survey['id']}/ai/jobs"
        body = command(survey)
        assert (await guest.post(endpoint, json=body)).status_code == 401
        assert (await hr.post(endpoint, json=body, headers={"X-CSRF-Token": ""})).status_code == 403
        assert (await hr.get("/api/ai/status")).json()["enabled"]
        job = (await hr.post(endpoint, json=body)).json()
        assert job["state"] == "queued" and job["result"] is None
        assert (await hr.post(endpoint, json=body)).json()["id"] == job["id"]
        assert (await peer.post(endpoint, json=body)).status_code == 409
        assert (await hr.post(endpoint, json=command(survey))).status_code == 409
        assert (await peer.get(endpoint)).json()[0]["id"] == job["id"]
        assert (await guest.get("/api/ai/jobs/" + job["id"])).status_code == 401
        provider = Provider()
        assert run_once(engine, get_ai_settings(), provider=provider, now=datetime.now(UTC) + timedelta(seconds=1))
        read = (await peer.get("/api/ai/jobs/" + job["id"])).json()
        assert read["state"] == "succeeded" and read["source_current"] and read["actual_model"] == "gemini-test-001"
        assert "TEST-ONLY-SECRET" not in json.dumps(read)
        assert (await hr.get(f"/api/surveys/{survey['id']}")).json()["questions"] == survey["questions"]
        assert (await hr.post(endpoint, json=body)).json()["id"] == job["id"]  # Lost acknowledgement after finish.
        patch = await hr.patch(f"/api/surveys/{survey['id']}", json={"expected_revision": survey["revision"], "title": "Manual change remains"})
        assert patch.status_code == 200
        assert not (await peer.get("/api/ai/jobs/" + job["id"])).json()["source_current"]
        assert (await hr.post(endpoint, json=command(survey))).status_code == 409


async def test_analysis_only_closed_and_external_input_excludes_identity(ai_workspace):
    app, engine = ai_workspace
    async with account(app, "hr@example.test") as hr, account(app, None) as employee:
        base, case, _, public = await prepare(hr)
        await employee.post(public + "/responses", json=VALID)
        analysis = (await hr.get(base + "/analysis")).json()
        survey = (await hr.get(base)).json()
        body = command(survey, kind="analysis", source_fingerprint=analysis["fingerprint"])
        assert (await hr.post(base + "/ai/jobs", json=body)).status_code == 409
        assert (await hr.post(base + "/close", json={"expected_revision": survey["revision"]})).status_code == 200
        survey, analysis = (await hr.get(base)).json(), (await hr.get(base + "/analysis")).json()
        body = command(survey, kind="analysis", source_fingerprint=analysis["fingerprint"])
        job = (await hr.post(base + "/ai/jobs", json=body)).json()
        assert job["state"] == "queued"
        provider = Provider()
        run_once(engine, get_ai_settings(), provider=provider)
        sent = json.dumps(provider.calls[0][2], ensure_ascii=False)
        assert case["person_name"] not in sent and case["id"] not in sent
        assert "person_name" not in sent and "Private case notes" not in sent and "Private HR context" not in sent
        assert public not in sent and "http" not in sent
        completed = (await hr.get("/api/ai/jobs/" + job["id"])).json()
        assert completed["state"] == "succeeded"
        actual_id = completed["snapshot"]["evidence"][0]["response_id"]
        assert completed["result"]["summary_sources"][0]["response_id"] == actual_id
        assert actual_id not in sent
        assert not (await hr.get(base + "/analysis/versions")).json()
        assert (await hr.get("/api/actions")).json()["total"] == 0


async def test_queue_recovers_lease_and_fences_old_handler(ai_workspace):
    app, engine = ai_workspace
    async with account(app, "hr@example.test") as hr:
        survey = await draft(hr)
        job = (await hr.post(f"/api/surveys/{survey['id']}/ai/jobs", json=command(survey))).json()
        settings = get_ai_settings()
        now = datetime.now(UTC) + timedelta(seconds=1)
        first = claim_next(engine, settings, now=now)
        second = claim_next(engine, settings, now=now + timedelta(seconds=121))
        assert first.id == second.id and first.token != second.token
        generated = Provider().generate(first.kind, first.language, first.basis)
        assert not finish(engine, first, generated=generated, now=now + timedelta(seconds=122))
        assert finish(engine, second, generated=generated, now=now + timedelta(seconds=123))
        result = (await hr.get("/api/ai/jobs/" + job["id"])).json()
        assert result["state"] == "succeeded" and result["attempts"] == 2


async def test_bounded_retries_persist_interval_and_quota_pause(ai_workspace):
    app, engine = ai_workspace
    async with account(app, "hr@example.test") as hr:
        survey = await draft(hr)
        endpoint = f"/api/surveys/{survey['id']}/ai/jobs"
        job = (await hr.post(endpoint, json=command(survey))).json()
        now, settings = datetime.now(UTC) + timedelta(seconds=1), get_ai_settings()
        failing = Provider(ProviderError("provider_unavailable", status=503))
        assert run_once(engine, settings, provider=failing, now=now)
        assert not run_once(engine, settings, provider=failing, now=now + timedelta(seconds=1))
        assert run_once(engine, settings, provider=failing, now=now + timedelta(seconds=16))
        assert not run_once(engine, settings, provider=failing, now=now + timedelta(seconds=32))
        assert run_once(engine, settings, provider=failing, now=now + timedelta(seconds=77))
        failed = (await hr.get("/api/ai/jobs/" + job["id"])).json()
        assert failed["state"] == "failed" and failed["attempts"] == 3 and len(failing.calls) == 3
        next_job = (await hr.post(endpoint, json=command(survey))).json()
        assert run_once(engine, settings, provider=Provider(ProviderError("quota_exhausted", status=429)), now=now + timedelta(seconds=100))
        assert not (await hr.get("/api/ai/status")).json()["enabled"]
        assert (await hr.post(endpoint, json=command(survey))).status_code == 409
        assert not run_once(engine, settings, provider=Provider(), now=now + timedelta(days=1))
        assert (await hr.get("/api/ai/jobs/" + next_job["id"])).json()["state"] == "failed"


async def test_stale_source_avoids_call_and_signature_or_model_change_cannot_succeed(ai_workspace, monkeypatch):
    app, engine = ai_workspace
    async with account(app, "hr@example.test") as hr:
        survey = await draft(hr)
        endpoint = f"/api/surveys/{survey['id']}/ai/jobs"
        job = (await hr.post(endpoint, json=command(survey))).json()
        await hr.patch(f"/api/surveys/{survey['id']}", json={"expected_revision": survey["revision"], "objective": "Changed objective"})
        provider = Provider()
        assert not run_once(engine, get_ai_settings(), provider=provider)
        assert not provider.calls and (await hr.get("/api/ai/jobs/" + job["id"])).json()["state"] == "stale"
        import hr_platform.ai.prompts as prompts
        monkeypatch.setattr(prompts, "ANALYSIS_RULES", prompts.ANALYSIS_RULES + " changed")
        with pytest.raises(AIUnavailable, match="qualification_outdated"):
            get_ai_settings()


async def test_default_disabled_and_standard_database_rejected(workspace, monkeypatch):
    app, engine = workspace
    monkeypatch.delenv("AI_ENABLED", raising=False)
    async with account(app, "hr@example.test") as hr:
        survey = await draft(hr)
        status = (await hr.get("/api/ai/status")).json()
        assert not status["enabled"] and status["reason"] == "disabled"
        assert (await hr.post(f"/api/surveys/{survey['id']}/ai/jobs", json=command(survey))).status_code == 403
        assert not (await hr.get(f"/api/surveys/{survey['id']}/ai/jobs")).status_code == 200


async def test_metric_theme_and_ai_action_keep_distinct_sources_and_frozen_provenance(ai_workspace):
    app, engine = ai_workspace
    async with account(app, "hr@example.test") as hr, account(app, None) as employee:
        base, _, _, public = await prepare(hr, "pulse")
        for _ in range(5):
            await employee.post(public + "/responses", json=VALID)
        await hr.post(base + "/close")
        survey, analysis = (await hr.get(base)).json(), (await hr.get(base + "/analysis")).json()
        job = (await hr.post(base + "/ai/jobs", json=command(survey, kind="analysis", source_fingerprint=analysis["fingerprint"]))).json()
        run_once(engine, get_ai_settings(), provider=Provider())
        saved = {"request_id": str(uuid4()), "expected_revision": 0, "fingerprint": analysis["fingerprint"], "summary": "HR reviewed the synthetic metrics", "themes": [{"id": "metric-only", "title": "Metric basis", "description": "HR interpretation", "sources": [], "metric_sources": ["scale"]}]}
        version = (await hr.post(base + "/analysis/versions", json=saved)).json()
        assert version["themes"][0]["source_count"] == 1 and version["themes"][0]["metric_source_count"] == 1
        assert version["themes"][0]["response_count"] == 0 and version["themes"][0]["case_count"] is None
        assert (await hr.post(base + "/analysis/versions", json=saved)).json()["id"] == version["id"]
        for metric in ("foreign", "optional"):
            invalid = {**saved, "request_id": str(uuid4()), "expected_revision": 1, "themes": [{**saved["themes"][0], "metric_sources": [metric]}]}
            assert (await hr.post(base + "/analysis/versions", json=invalid)).status_code == 422
        source = {"survey_id": survey["id"], "source_kind": "survey", "ai_job_id": job["id"], "ai_action_index": 0}
        preview = (await hr.get("/api/actions/source", params=source)).json()
        assert preview["source_url"].endswith("?ai_job=" + job["id"])
        assert preview["source_snapshot"]["ai_proposal"]["model"] == "gemini-test-001"
        body = {**source, "request_id": str(uuid4()), "description": "HR edited and accepted this proposal", "expected_result": "An explicitly chosen result"}
        assert (await hr.post("/api/actions", json={**body, "ai_action_index": "0"})).status_code == 422
        action = (await hr.post("/api/actions", json=body)).json()
        assert action["description"] == body["description"] and action["effect_state"] == "not_assessed" and action["completed_at"] is None
        frozen = action["source_snapshot"]["ai_proposal"]
        assert frozen["description"] == "Check the synthetic process" and frozen["snapshot"]["fingerprint"] == analysis["fingerprint"]
        assert (await hr.post("/api/actions", json=body)).json()["id"] == action["id"]
        assert (await hr.get("/api/actions/source", params={**source, "ai_action_index": 1})).status_code == 422
        with Session(engine) as database:
            row = database.get(AIJob, job["id"])
            row.result = {**row.result, "suggested_actions": []}
            database.commit()
        assert (await hr.get("/api/actions/" + action["id"])).json()["source_snapshot"]["ai_proposal"] == frozen


async def test_invalid_provider_output_and_changed_model_fail_without_retry(ai_workspace):
    app, engine = ai_workspace
    async with account(app, "hr@example.test") as hr:
        survey, settings = await draft(hr), get_ai_settings()
        endpoint = f"/api/surveys/{survey['id']}/ai/jobs"
        now = datetime.now(UTC) + timedelta(seconds=1)
        for index, (result, model, error) in enumerate([({}, settings.actual_model, "invalid_result"), ({"suggestions": [], "limitations": ["Test"]}, "other-model", "model_version_changed")]):
            job = (await hr.post(endpoint, json=command(survey))).json()
            claimed = claim_next(engine, settings, now=now + timedelta(seconds=index * 20))
            finish(engine, claimed, generated=Generation(result, model, {}), now=now + timedelta(seconds=index * 20 + 1))
            saved = (await hr.get("/api/ai/jobs/" + job["id"])).json()
            assert saved["state"] == "failed" and saved["error_code"] == error and saved["attempts"] == 1 and saved["result"] is None
        assert (await hr.get("/api/ai/status")).json()["reason"] == "qualification_outdated"


async def test_crashed_handlers_cannot_exceed_three_provider_attempts(ai_workspace):
    app, engine = ai_workspace
    async with account(app, "hr@example.test") as hr:
        survey = await draft(hr)
        job = (await hr.post(f"/api/surveys/{survey['id']}/ai/jobs", json=command(survey))).json()
        now, settings = datetime.now(UTC) + timedelta(seconds=1), get_ai_settings()
        for attempt in range(3):
            assert claim_next(engine, settings, now=now + timedelta(seconds=121 * attempt))
        assert claim_next(engine, settings, now=now + timedelta(seconds=363)) is None
        failed = (await hr.get("/api/ai/jobs/" + job["id"])).json()
        assert failed["state"] == "failed" and failed["error_code"] == "lease_expired" and failed["attempts"] == 3


async def test_edit_during_provider_call_rejects_result_without_overwriting_hr(ai_workspace):
    app, engine = ai_workspace
    async with account(app, "hr@example.test") as hr:
        survey = await draft(hr)
        job = (await hr.post(f"/api/surveys/{survey['id']}/ai/jobs", json=command(survey))).json()
        class EditingProvider(Provider):
            def generate(self, kind, language, basis):
                # A separate committed HR edit while the handler is outside
                # its claim transaction. The response still has valid refs.
                with Session(engine) as database:
                    row = database.get(Survey, survey["id"])
                    row.objective, row.revision = "HR changed the objective", row.revision + 1
                    database.commit()
                return super().generate(kind, language, basis)
        run_once(engine, get_ai_settings(), provider=EditingProvider())
        result = (await hr.get("/api/ai/jobs/" + job["id"])).json()
        assert result["state"] == "stale" and result["result"] is None and result["error_code"] == "source_changed"
        assert (await hr.get(f"/api/surveys/{survey['id']}")).json()["objective"] == "HR changed the objective"
