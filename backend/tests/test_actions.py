from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from hr_platform.actions.models import HRAction, ActionEvent
from hr_platform.surveys.models import Survey
from test_product_foundation import account, workspace
from test_personal_collection import VALID, prepare
from test_analysis import payload as analysis_payload

pytestmark = pytest.mark.anyio


def command(survey_id, **changes):
    return {"request_id": str(uuid4()), "survey_id": survey_id, "source_kind": "survey", "description": "Помочь с вымышленным препятствием", "owner": "Demo HR", "due_date": (datetime.now(UTC).date() - timedelta(days=1)).isoformat(), **changes}


def update(action, **changes):
    fields = ("description", "owner", "due_date", "status", "expected_result", "effect_state", "observed_result", "cancellation_note")
    return {**{key: action[key] for key in fields}, "request_id": str(uuid4()), "expected_revision": action["revision"], **changes}


async def test_early_action_shares_one_record_case_source_and_idempotent_history(workspace):
    app, engine = workspace
    async with account(app, "hr@example.test") as hr, account(app, "peer@example.test") as peer, account(app, None) as employee:
        base, case, _, public = await prepare(hr)
        await employee.post(public + "/responses", json=VALID)
        response = (await hr.get(base + "/responses")).json()[0]
        body = command(response["survey_id"], source_kind="response", response_id=response["id"], expected_result="Выдать вымышленные доступы")
        preview = await peer.get("/api/actions/source", params={key: body[key] for key in ("survey_id", "source_kind", "response_id")})
        assert preview.status_code == 200 and preview.json()["case_id"] == case["id"]
        created = await hr.post("/api/actions", json=body)
        assert created.status_code == 201
        action = created.json()
        assert action["overdue"] and action["revision"] == 1 and action["case_id"] == case["id"]
        assert action["source_url"] == f"/surveys/{response['survey_id']}/responses/{response['id']}"
        assert (await hr.get(base)).json()["status"] == "published"
        assert (await hr.post("/api/actions", json=body)).json()["id"] == action["id"]
        assert (await hr.post("/api/actions", json={**body, "description": "Different contents"})).status_code == 409
        path = "/api/actions/" + action["id"]
        completed_body = update(action, status="completed")
        completed = (await peer.patch(path, json=completed_body)).json()
        assert completed["completed_at"] and not completed["overdue"]
        assert completed["effect_state"] == "not_assessed" and completed["observed_result"] == ""
        assert (await peer.patch(path, json=completed_body)).json()["revision"] == 2
        assert (await hr.patch(path, json=update(action, owner="Stale HR"))).status_code == 409
        observed = await hr.patch(path, json=update(completed, effect_state="observed", observed_result="Улучшения пока не видно"))
        assert observed.status_code == 200 and observed.json()["status"] == "completed"
        reopened = (await hr.patch(path, json=update(observed.json(), status="in_progress"))).json()
        assert reopened["completed_at"] is None and reopened["overdue"]
        rows = (await peer.get("/api/actions", params={"case_id": case["id"]})).json()
        assert rows["total"] == 1 and rows["items"][0]["revision"] == 4
        assert (await peer.get("/api/actions", params={"response_id": response["id"]})).json()["items"][0]["id"] == action["id"]
        history = (await peer.get(path + "/history")).json()
        assert [row["revision"] for row in history] == [4, 3, 2, 1]
        assert history[2]["snapshot"]["effect_state"] == "not_assessed" and history[1]["actor"] == "hr@example.test"
        assert (await employee.get(path)).status_code == 401
        assert (await employee.get(path + "/history")).status_code == 401
        with Session(engine) as database:
            assert database.scalar(select(func.count()).select_from(HRAction)) == 1
            assert database.scalar(select(func.count()).select_from(ActionEvent)) == 4
            assert database.get(Survey, response["survey_id"]).action_plan == []


async def test_theme_uses_exact_saved_version_and_cannot_forge_source(workspace):
    app, _ = workspace
    async with account(app, "hr@example.test") as hr, account(app, None) as employee:
        base, _, _, public = await prepare(hr)
        await employee.post(public + "/responses", json=VALID)
        await hr.post(base + "/close")
        snapshot = (await hr.get(base + "/analysis")).json()
        source = next(item for item in snapshot["evidence"] if item["question_id"] == "text")
        theme = {"id": "tools", "title": "Исходная тема", "sources": [{key: source[key] for key in ("response_id", "question_id")}]}
        version = (await hr.post(base + "/analysis/versions", json=analysis_payload(snapshot, themes=[theme]))).json()
        body = command(snapshot["survey_id"], source_kind="theme", analysis_version_id=version["id"], theme_id="tools")
        action = (await hr.post("/api/actions", json=body)).json()
        assert action["source_snapshot"]["theme_title"] == "Исходная тема"
        assert action["source_url"].endswith("?version=1#theme-tools")
        await hr.post(base + "/analysis/versions", json=analysis_payload(snapshot, expected_revision=1, themes=[{**theme, "title": "Новая тема"}]))
        assert (await hr.get("/api/actions/" + action["id"])).json()["source_snapshot"]["theme_title"] == "Исходная тема"
        for changes in ({"theme_id": "missing"}, {"analysis_version_id": str(uuid4())}, {"survey_id": "missing"}):
            assert (await hr.post("/api/actions", json={**body, "request_id": str(uuid4()), **changes})).status_code == 404
        assert (await hr.post("/api/actions", json={**body, "request_id": str(uuid4()), "response_id": source["response_id"]})).status_code == 422
        assert (await hr.patch("/api/actions/" + action["id"], json={**update(action), "source_kind": "response"})).status_code == 422


async def test_status_result_validation_access_and_pagination(workspace):
    app, _ = workspace
    async with account(app, "hr@example.test") as hr, account(app, None) as employee:
        base, _, _, _ = await prepare(hr, "pulse")
        survey_id = base.split("/")[-1]
        body = command(survey_id)
        assert (await hr.post("/api/actions", json=body)).status_code == 409
        await hr.post(base + "/close")
        for changes in ({"effect_state": "observed"}, {"observed_result": "Not explicitly assessed"}, {"status": "cancelled"}, {"status": "unknown"}, {"description": "  "}, {"case_id": "forged"}):
            assert (await hr.post("/api/actions", json={**body, **changes})).status_code == 422
        assert (await employee.post("/api/actions", json=body)).status_code == 401
        assert (await hr.post("/api/actions", json=body, headers={"X-CSRF-Token": ""})).status_code == 403
        assert (await hr.post("/api/actions", json=body, headers={"Origin": "https://wrong.example"})).status_code == 403
        one = (await hr.post("/api/actions", json=body)).json()
        two = (await hr.post("/api/actions", json=command(survey_id, description="Another synthetic action", owner="Other HR", due_date=None))).json()
        cancelled = await hr.patch("/api/actions/" + two["id"], json=update(two, status="cancelled", cancellation_note="Проверка больше не нужна"))
        assert cancelled.status_code == 200 and not cancelled.json()["overdue"]
        listing = (await hr.get("/api/actions?limit=1")).json()
        assert listing["total"] == 2 and listing["items"][0]["id"] == one["id"]
        assert (await hr.get("/api/actions?limit=1&offset=1")).json()["items"][0]["id"] == two["id"]
        assert (await hr.get("/api/actions?deadline=overdue&owner=demo&scenario=pulse")).json()["total"] == 1
        assert (await hr.get("/api/actions?deadline=none&status=cancelled")).json()["total"] == 1
        assert (await hr.get("/api/actions?q=no-match")).json()["total"] == 0
        assert (await hr.get("/api/actions?due_from=2026-12-01&due_to=2026-01-01")).status_code == 422
        assert (await hr.get("/api/actions?limit=101")).status_code == 422
        assert (await hr.get("/api/actions/missing")).status_code == 404
        assert (await hr.get("/api/actions/source?survey_id=missing&source_kind=response")).status_code == 422


async def test_legacy_adapter_writes_same_records_and_does_not_erase_new_sources(workspace):
    app, engine = workspace
    async with account(app, "hr@example.test") as hr:
        created = (await hr.post("/api/surveys", json={"title": "Legacy compatible pulse", "scenario": "pulse", "template_id": "pulse_short"})).json()
        base = f"/api/surveys/{created['id']}"
        assert (await hr.post(base + "/publish", json={"expected_revision": 1})).status_code == 200
        await hr.post(base + "/close")
        new = (await hr.post("/api/actions", json=command(base.split("/")[-1]))).json()
        initial = (await hr.get(base + "/report")).json()["actions"]
        assert initial["items"] == [] and initial["revision"] == 1
        legacy = {"expected_revision": initial["revision"], "items": [{"id": "old-local", "description": "Old compatible plan", "owner": "Old HR", "due_date": None, "completed": False}]}
        saved = await hr.put(base + "/actions", json=legacy)
        assert saved.status_code == 200
        items = (await hr.get("/api/actions")).json()["items"]
        old = next(row for row in items if row["legacy_id"] == "old-local")
        changed = (await hr.patch("/api/actions/" + old["id"], json=update(old, description="Edited through the common list"))).json()
        assert (await hr.get(base + "/report")).json()["actions"]["items"][0]["description"] == changed["description"]
        assert (await hr.put(base + "/actions", json=legacy)).status_code == 409
        revision = (await hr.get(base + "/report")).json()["actions"]["revision"]
        assert (await hr.put(base + "/actions", json={"expected_revision": revision, "items": []})).status_code == 200
        assert (await hr.get("/api/actions")).json()["total"] == 1
        assert (await hr.get("/api/actions/" + old["id"])).json()["read_only"]
        assert (await hr.get("/api/actions/" + new["id"])).status_code == 200
        with Session(engine) as database:
            assert database.get(Survey, base.split("/")[-1]).action_plan == []  # Preserved archive, never the live source.
