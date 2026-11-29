from copy import deepcopy
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from hr_platform.surveys.models import Survey, SurveyResponse, SurveySeries
from hr_platform.surveys.series import comparison
from test_personal_collection import prepare, VALID
from test_product_foundation import account, workspace
from test_analysis import payload

pytestmark = pytest.mark.anyio


async def repeat(hr, base, title="Следующая волна", **changes):
    source = (await hr.get(base)).json()
    command = {"request_id": str(uuid4()), "expected_revision": source["revision"], "title": title, **changes}
    return await hr.post(base + "/repeat", json=command), command


async def test_repeat_preserves_only_frozen_form_is_shared_and_idempotent(workspace):
    app, engine = workspace
    async with account(app, "hr@example.test") as hr, account(app, "peer@example.test") as peer, account(app, None) as guest:
        base, _, _, public = await prepare(hr, "pulse")
        assert (await repeat(hr, base))[0].status_code == 409
        await guest.post(public + "/responses", json=VALID)
        await hr.post(base + "/close")
        response, command = await repeat(hr, base)
        assert response.status_code == 201
        child = response.json()
        assert child["series_id"] and child["repeated_from_id"] == base.split("/")[-1]
        assert child["status"] == "draft" and child["public_token"] is None and child["published_at"] is None
        assert child["questions"] == (await hr.get(base)).json()["questions"]
        assert (await hr.post(base + "/repeat", json=command)).json() == child
        assert (await hr.post(base + "/repeat", json={**command, "title": "Другая команда"})).status_code == 409
        assert (await peer.post(base + "/repeat", json=command)).status_code == 409
        assert (await guest.get(base + "/series")).status_code == 401
        assert (await hr.post(base + "/repeat", json={**command, "request_id": str(uuid4())}, headers={"X-CSRF-Token": ""})).status_code == 403
        history = (await peer.get(base + "/series")).json()
        assert len(history["waves"]) == 2 and all(w["comparison"]["core_matches"] for w in history["waves"])
        with Session(engine) as db:
            assert len(list(db.scalars(select(SurveySeries)))) == 1
            assert not list(db.scalars(select(SurveyResponse).where(SurveyResponse.survey_id == child["id"])))
        assert (await hr.delete(f"/api/surveys/{child['id']}?expected_revision=1")).status_code == 204


async def test_series_strict_core_context_and_small_samples_prevent_false_delta(workspace):
    app, _ = workspace
    async with account(app, "hr@example.test") as hr, account(app, None) as guest:
        base, _, _, public = await prepare(hr, "pulse")
        for _ in range(5):
            await guest.post(public + "/responses", json=VALID)
        await hr.post(base + "/close")
        response, _ = await repeat(hr, base)
        child = response.json()
        child_base = f"/api/surveys/{child['id']}"
        published = (await hr.post(child_base + "/publish", json={"expected_revision": 1})).json()
        for _ in range(5):
            await guest.post(f"/api/public/surveys/{published['public_token']}/responses", json={**VALID, "answers": {**VALID["answers"], "scale": 5}})
        await hr.post(child_base + "/close")
        waves = (await hr.get(base + "/series")).json()["waves"]
        assert waves[1]["metrics"][0]["mean_delta"] == 5
        response, _ = await repeat(hr, child_base)
        next_wave = response.json()
        next_base = f"/api/surveys/{next_wave['id']}"
        edited = (await hr.patch(next_base, json={"expected_revision": 1, "objective": "Другой контекст"})).json()
        published = (await hr.post(next_base + "/publish", json={"expected_revision": edited["revision"]})).json()
        for _ in range(5):
            await guest.post(f"/api/public/surveys/{published['public_token']}/responses", json=VALID)
        await hr.post(next_base + "/close")
        waves = (await hr.get(base + "/series")).json()["waves"]
        assert not waves[-1]["comparison"]["context_matches"] and waves[-1]["metrics"][0]["mean_delta"] is None
        assert waves[-1]["previous_closed_id"] == child["id"]


async def test_comparison_reorder_is_safe_changes_and_missing_are_explicit():
    from hr_platform.surveys.catalog import TEMPLATE_CATALOG
    questions = [q.model_dump(mode="json") for q in TEMPLATE_CATALOG["exit_reasons"].questions]
    baseline = {"questions": questions, "objective": "Цель", "company_context": None}
    survey = Survey(status="draft", objective="Цель", questions=deepcopy(questions))
    survey.questions.reverse()
    for q in survey.questions:
        q["options"].reverse()
    assert comparison(baseline, survey)["core_matches"]
    survey.questions[0]["text_kk"] += " өзгеріс"
    assert any(row["state"] == "changed" for row in comparison(baseline, survey)["questions"])
    survey.questions.pop()
    assert any(row["state"] == "missing" for row in comparison(baseline, survey)["questions"])


async def test_dashboard_direction_report_arithmetic_period_and_no_unique_pulse_people(workspace):
    app, engine = workspace
    async with account(app, "hr@example.test") as hr, account(app, None) as guest:
        base, _, _, public = await prepare(hr, "pulse")
        for _ in range(5):
            await guest.post(public + "/responses", json=VALID)
        with Session(engine) as db:
            for row in db.scalars(select(SurveyResponse)):
                row.submitted_at = datetime(2026, 1, 2, 23, 59, tzinfo=UTC)
            db.commit()
        suffix = "?date_from=2026-01-02&date_to=2026-01-02"
        report = (await hr.get(base + "/analysis" + suffix)).json()
        dashboard = (await hr.get("/api/overview" + suffix)).json()
        direction = (await hr.get("/api/overview/pulse" + suffix)).json()["direction"]
        assert direction == next(d for d in dashboard["directions"] if d["scenario"] == "pulse")
        assert direction["response_count"] == report["total_responses"] == 5 and direction["case_count"] is None
        assert direction["metrics"][0]["mean"] == report["questions"][0]["mean"] == 0
        assert all(not row["sources"] for row in direction["metrics"])
        assert (await hr.get("/api/overview?date_from=2026-01-03")).json()["directions"][1]["response_count"] == 0
        assert (await hr.get("/api/overview?date_from=2026-03-01&date_to=2026-01-01")).status_code == 422
        assert (await hr.get("/api/overview/retention")).status_code == 404
        assert (await guest.get("/api/overview")).status_code == 401
        await hr.post(base + "/close")
        signals = (await hr.get("/api/overview")).json()["signals"]
        assert any(row["kind"] == "review_pending" for row in signals)
        snapshot = (await hr.get(base + "/analysis")).json()
        await hr.post(base + "/analysis/versions", json=payload(snapshot))
        assert not (await hr.get("/api/overview")).json()["signals"]


async def test_personal_repeats_count_cases_once_and_latest_missing_does_not_use_old_value(workspace):
    from hr_platform.cases.models import SurveyInvitation
    app, engine = workspace
    async with account(app, "hr@example.test") as hr, account(app, None) as guest:
        base, case, _, public = await prepare(hr)
        await guest.post(public + "/responses", json=VALID)
        await hr.post(base + "/close")
        response, _ = await repeat(hr, base)
        child = response.json()
        child_base = f"/api/surveys/{child['id']}"
        # Fixture storage manipulation intentionally exercises history without duplicating public collection tests.
        with Session(engine) as db:
            source = db.get(Survey, child["id"])
            source.status = "closed"
            source.published_questions = source.questions
            source.published_at = datetime.now(UTC)
            source.closed_at = datetime.now(UTC)
            invitation = SurveyInvitation(id=str(uuid4()), survey_id=source.id, case_id=case["id"], completed_at=datetime.now(UTC))
            db.add(invitation)
            db.flush()
            db.add(SurveyResponse(survey_id=source.id, answers={"text": "Поздний ответ"}, language="ru"))
            # Five submissions from one case must still stay below the threshold.
            for index in range(3):
                old = Survey(id=str(uuid4()), created_by_id=source.created_by_id, title="Ещё один прошлый этап", scenario="onboarding", collection_kind="personal", status="closed", series_id=source.series_id, objective=source.objective, company_context=source.company_context, questions=source.questions, published_questions=source.questions)
                db.add(old)
                db.flush()
                invite = SurveyInvitation(id=str(uuid4()), survey_id=old.id, case_id=case["id"], completed_at=datetime(2026, 1, 1, tzinfo=UTC))
                db.add(invite)
                db.flush()
                db.add(SurveyResponse(survey_id=old.id, answers=VALID["answers"], language="ru", submitted_at=datetime(2026, 1, 1 + index, tzinfo=UTC)))
            db.commit()
        direction = (await hr.get("/api/overview/onboarding")).json()["direction"]
        assert direction["response_count"] == 5 and direction["case_count"] is None
        scale = next(m for m in direction["metrics"] if m["question"]["id"] == "scale" and m["survey_ids"] == [child["id"]])
        assert scale["survey_ids"] == [child["id"]]  # Older waves were considered, but their answers were superseded.
        assert scale["base_count"] == 1 and scale["valid_count"] == 0 and scale["missing_count"] == 1 and scale["mean"] is None
        text = next(m for m in direction["metrics"] if m["question"]["id"] == "text")
        assert text["valid_count"] == 1 and text["sources"] == []


async def test_themes_only_latest_version_and_selected_evidence_period(workspace, monkeypatch):
    app, engine = workspace
    async with account(app, "hr@example.test") as hr, account(app, None) as guest:
        from test_reports import enable_demo
        enable_demo(engine, monkeypatch, hr)
        base, _, _, public = await prepare(hr)
        await guest.post(public + "/responses", json=VALID)
        with Session(engine) as db:
            db.scalar(select(SurveyResponse)).submitted_at = datetime(2026, 1, 2, tzinfo=UTC)
            db.commit()
        await hr.post(base + "/close")
        snapshot = (await hr.get(base + "/analysis")).json()
        ref = next(item for item in snapshot["evidence"] if item["question_id"] == "text")
        theme = {"id": "tools", "title": "Доступы", "sources": [{key: ref[key] for key in ("response_id", "question_id")}]}
        assert (await hr.post(base + "/analysis/versions", json=payload(snapshot, themes=[theme]))).status_code == 201
        result = (await hr.get("/api/overview/onboarding")).json()["direction"]
        assert len(result["themes"]) == 1 and result["themes"][0]["case_count"] is None
        assert not (await hr.get("/api/overview/onboarding?date_from=2026-01-03")).json()["direction"]["themes"]
        assert (await hr.post(base + "/analysis/versions", json=payload(snapshot, expected_revision=1))).status_code == 201
        assert not (await hr.get("/api/overview/onboarding")).json()["direction"]["themes"]


async def test_historical_common_onboarding_has_unknown_people_and_never_exposes_individual_sources(workspace):
    app, engine = workspace
    async with account(app, "hr@example.test") as hr:
        with Session(engine) as db:
            user_id = (await hr.get("/api/auth/me")).json()["user"]["id"]
            survey = Survey(created_by_id=user_id, title="Старый общий сбор адаптации", scenario="onboarding", collection_kind="common", status="closed", questions=[], published_questions=[{"id": "q", "type": "scale", "text_ru": "Старый вопрос", "text_kk": "Ескі сұрақ", "required": True, "scale_min": 1, "scale_max": 5}])
            db.add(survey)
            db.flush()
            for _ in range(5):
                db.add(SurveyResponse(survey_id=survey.id, answers={"q": 3}, language="ru"))
            db.commit()
        result = await hr.get("/api/overview/onboarding")
        assert result.status_code == 200
        direction = result.json()["direction"]
        assert direction["response_count"] == 5 and direction["case_count"] is None and direction["unidentified_response_count"] == 5
        assert direction["metrics"][0]["unit"] == "submissions" and not direction["metrics"][0]["sources"]


async def test_action_signals_ignore_cancelled_removed_and_observed_results(workspace):
    from datetime import date
    from hr_platform.actions.models import HRAction
    app, engine = workspace
    async with account(app, "hr@example.test") as hr:
        survey = (await hr.post("/api/surveys", json={"title": "Источники текущих действий", "scenario": "pulse"})).json()
        with Session(engine) as db:
            ids = {}
            for state, effect, removed in [("planned", "not_assessed", False), ("in_progress", "not_assessed", False), ("completed", "not_assessed", False), ("completed", "observed", False), ("cancelled", "not_assessed", False), ("planned", "not_assessed", True)]:
                row = HRAction(survey_id=survey["id"], source_kind="survey", source_snapshot={}, description=f"Action {state} {effect} {removed}", status=state, due_date=date(2020, 1, 1), effect_state=effect, observed_result="Наблюдение" if effect == "observed" else "", removed_at=datetime.now(UTC) if removed else None)
                db.add(row)
                db.flush()
                ids[row.description] = row.id
            db.commit()
        result = (await hr.get("/api/overview?date_from=2099-01-01")).json()
        assert result["actions_total"] == 3 and result["signals_total"] == 3
        assert [row["kind"] for row in result["signals"]].count("overdue_action") == 2
        assert [row["kind"] for row in result["signals"]].count("effect_pending") == 1
        assert all(row["href"].startswith("/actions/") for row in result["signals"])
