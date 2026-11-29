from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from hr_platform.surveys.metrics import question_metrics
from hr_platform.surveys.schemas import SurveyQuestion
from hr_platform.surveys.models import AnalysisVersion, Survey, SurveyResponse
from test_personal_collection import QUESTIONS, VALID, prepare
from test_product_foundation import account, workspace

pytestmark = pytest.mark.anyio


def payload(snapshot, **changes):
    return {"request_id": str(uuid4()), "expected_revision": 0, "fingerprint": snapshot["fingerprint"], "date_from": snapshot["period"]["date_from"], "date_to": snapshot["period"]["date_to"], "summary": "Ручной разбор вымышленных ответов", "themes": [], **changes}


async def test_four_types_live_bases_periods_and_small_samples(workspace):
    app, engine = workspace
    async with account(app, "hr@example.test") as hr, account(app, None) as employee:
        base, _, _, public = await prepare(hr, "pulse")
        for _ in range(5):
            assert (await employee.post(public + "/responses", json=VALID)).status_code == 201
        result = (await hr.get(base + "/analysis")).json()
        assert result["status"] == "ready" and result["survey_status"] == "published"
        questions = {row["question"]["id"]: row for row in result["questions"]}
        assert questions["scale"]["mean"] == 0
        assert questions["single"]["choice_distribution"] == [{"option_id": "tools", "count": 5, "percent": 100}, {"option_id": "support", "count": 0, "percent": 0}]
        assert [row["percent"] for row in questions["multi"]["choice_distribution"]] == [100, 100]
        assert questions["multi"]["selection_count"] == 10
        assert questions["optional"]["missing_count"] == 5 and questions["optional"]["choice_distribution"] is None
        assert not result["source_access"] and result["evidence"] == []  # Common standard storage.
        assert (await employee.get(base + "/analysis")).status_code == 401
        assert (await hr.post(base + "/analysis/versions", json=payload(result))).status_code == 409
        with Session(engine) as database:
            rows = list(database.scalars(select(SurveyResponse).order_by(SurveyResponse.id)))
            for index, row in enumerate(rows):
                row.submitted_at = datetime(2026, 1, 1 if index < 4 else 2, 23, 59, tzinfo=UTC)
            database.commit()
        small = (await hr.get(base + "/analysis?date_from=2026-01-01&date_to=2026-01-01")).json()
        assert small["total_responses"] == 4 and small["questions"][0]["mean"] is None
        empty = (await hr.get(base + "/analysis?date_from=2026-01-03")).json()
        assert empty["status"] == "empty" and empty["total_responses"] == 0
        assert (await hr.get(base + "/analysis?date_from=2026-02-01&date_to=2026-01-01")).status_code == 422
        assert (await hr.get(base + "/analysis?date_from=wrong")).status_code == 422


async def test_named_sources_manual_versions_conflict_and_idempotent_retry(workspace, monkeypatch):
    app, engine = workspace
    async with account(app, "hr@example.test") as hr, account(app, "peer@example.test") as peer, account(app, None) as employee:
        from test_reports import enable_demo
        enable_demo(engine, monkeypatch, hr)
        enable_demo(engine, monkeypatch, peer)
        base, case, _, public = await prepare(hr)
        assert (await employee.post(public + "/responses", json=VALID)).status_code == 201
        live = (await hr.get(base + "/analysis")).json()
        assert live["case_count"] is None and live["questions"][0]["mean"] is None
        source = next(item for item in live["evidence"] if item["question_id"] == "text")
        assert source["case_id"] is None and source["person_name"] is None
        await hr.post(base + "/close")
        snapshot = (await hr.get(base + "/analysis")).json()
        assert snapshot["fingerprint"] != live["fingerprint"]
        assert (await hr.post(base + "/analysis/versions", json=payload(live))).status_code == 409
        ref = {key: source[key] for key in ("response_id", "question_id")}
        theme = {"id": "tools", "title": "Доступы", "description": "Проверить вымышленное препятствие", "sources": [ref]}
        request = payload(snapshot, themes=[theme])
        saved = await hr.post(base + "/analysis/versions", json=request)
        assert saved.status_code == 201
        first = saved.json()
        assert first["themes"][0]["comment_count"] == 1 and first["themes"][0]["case_count"] is None
        assert (await hr.post(base + "/analysis/versions", json=request)).json()["id"] == first["id"]
        assert (await hr.post(base + "/analysis/versions", json={**request, "summary": "Altered request"})).status_code == 409
        assert (await peer.post(base + "/analysis/versions", json=payload(snapshot))).status_code == 409
        second = await peer.post(base + "/analysis/versions", json=payload(snapshot, expected_revision=1, summary="Сверенная версия коллеги", themes=[theme]))
        assert second.status_code == 201 and second.json()["revision"] == 2
        assert (await hr.get(base + "/analysis/versions/1")).json() == first
        assert [row["revision"] for row in (await hr.get(base + "/analysis/versions")).json()] == [2, 1]
        assert (await hr.get(base + "/analysis/versions/999")).status_code == 404
        assert (await employee.get(base + "/analysis/versions/1")).status_code == 401
        assert (await hr.post(base + "/analysis/versions", json=payload(snapshot, expected_revision=2), headers={"X-CSRF-Token": ""})).status_code == 403
        with Session(engine) as database:
            assert database.scalar(select(func.count()).select_from(AnalysisVersion)) == 2
            # A current-data correction must not change a previously saved snapshot.
            database.scalar(select(SurveyResponse)).answers = {"scale": 5}
            database.commit()
        assert (await hr.get(base + "/analysis/versions/1")).json()["snapshot"] == first["snapshot"]


@pytest.mark.parametrize("refs", [[{"response_id": "foreign", "question_id": "text"}], [{"response_id": "REAL", "question_id": "optional"}], [{"response_id": "REAL", "question_id": "text"}] * 2])
async def test_unrelated_missing_or_duplicate_theme_sources_are_rejected(workspace, refs, monkeypatch):
    app, engine = workspace
    async with account(app, "hr@example.test") as hr, account(app, None) as employee:
        from test_reports import enable_demo
        enable_demo(engine, monkeypatch, hr)
        base, _, _, public = await prepare(hr)
        await employee.post(public + "/responses", json=VALID)
        await hr.post(base + "/close")
        snapshot = (await hr.get(base + "/analysis")).json()
        response_id = snapshot["evidence"][0]["response_id"]
        refs = [{**ref, "response_id": response_id if ref["response_id"] == "REAL" else ref["response_id"]} for ref in refs]
        result = await hr.post(base + "/analysis/versions", json=payload(snapshot, themes=[{"id": "bad", "title": "Bad", "sources": refs}]))
        assert result.status_code == 422


async def test_common_standard_cannot_theme_individuals_and_demo_preserves_legacy_categories(workspace, monkeypatch):
    from test_reports import enable_demo
    app, engine = workspace
    async with account(app, "hr@example.test") as hr, account(app, None) as employee:
        base, _, _, public = await prepare(hr, "pulse")
        await employee.post(public + "/responses", json=VALID)
        await hr.post(base + "/close")
        snapshot = (await hr.get(base + "/analysis")).json()
        theme = {"id": "a", "title": "A", "sources": [{"response_id": "unknown", "question_id": "text"}]}
        assert (await hr.post(base + "/analysis/versions", json=payload(snapshot, themes=[theme]))).status_code == 403
        assert (await hr.post(base + "/analysis/versions", json=payload(snapshot))).status_code == 201  # Aggregate-only manual summary.
        enable_demo(engine, monkeypatch, hr)
        with Session(engine) as database:
            database.scalar(select(SurveyResponse)).comment_categories = {"text": "Старая тема"}
            database.commit()
        demo = (await hr.get(base + "/analysis")).json()
        assert demo["source_access"] and demo["legacy_themes"][0]["title"] == "Старая тема"
        assert demo["fingerprint"] == snapshot["fingerprint"]  # Category edits do not rewrite evidence.


@pytest.mark.parametrize("kind,bad", [("scale", True), ("scale", 6), ("text", 4), ("single_choice", "unknown"), ("multiple_choice", ["tools", "tools"]), ("multiple_choice", ["tools", {}])])
async def test_historical_invalid_answers_are_not_denominators(kind, bad):
    question = SurveyQuestion.model_validate(next(row for row in QUESTIONS if row["type"] == kind))
    valid = VALID["answers"][question.id]
    result = question_metrics(question, [{question.id: valid}] * 4 + [{question.id: bad}, {}])
    assert result["valid_count"] == 4 and result["invalid_count"] == 1 and result["missing_count"] == 1
    assert result["mean"] is None and result["choice_distribution"] is None


async def test_half_up_rounding_and_uncombined_scale_ranges():
    question = SurveyQuestion.model_validate(QUESTIONS[0])
    rows = [{"scale": value, "other": value * 2} for value in [1] * 7 + [2]]
    metric = question_metrics(question, rows)
    assert metric["mean"] == 1.13
    assert metric["distribution"][1]["percent"] == 87.5
    other = question.model_copy(update={"id": "other", "scale_min": 0, "scale_max": 10})
    assert question_metrics(other, rows)["mean"] == 2.25
    assert metric["valid_count"] == 8


async def test_theme_counts_comments_responses_and_cases_independently():
    from hr_platform.surveys.analysis import checked_themes
    from hr_platform.surveys.analysis_router import ManualTheme
    evidence = [{"response_id": "one", "question_id": q, "state": "valid", "case_id": "same-case"} for q in ("text1", "text2", "scale")]
    snapshot = {"evidence": evidence, "collection_kind": "personal", "questions": [{"question": {"id": q, "type": "text" if q.startswith("text") else "scale"}} for q in ("text1", "text2", "scale")]}
    refs = [{key: source[key] for key in ("response_id", "question_id")} for source in evidence]
    themes = checked_themes([ManualTheme(id="a", title="A", sources=refs), ManualTheme(id="b", title="B", sources=refs[:1])], snapshot)
    assert themes[0]["source_count"] == 3 and themes[0]["comment_count"] == 2
    assert themes[0]["response_count"] == themes[0]["case_count"] == 1
    assert themes[1]["comment_count"] == 1


async def test_orphan_personal_records_are_explicitly_excluded_from_both_reports(workspace):
    app, engine = workspace
    async with account(app, "hr@example.test") as hr, account(app, None) as employee:
        base, _, _, public = await prepare(hr)
        await employee.post(public + "/responses", json=VALID)
        with Session(engine) as database:
            database.add(SurveyResponse(survey_id=base.split("/")[-1], language="ru", answers=VALID["answers"]))
            database.commit()
        snapshot = (await hr.get(base + "/analysis")).json()
        assert snapshot["excluded_count"] == 0 and snapshot["total_responses"] == 2 and snapshot["case_count"] is None
        await hr.post(base + "/close")
        assert (await hr.get(base + "/report")).json()["total_responses"] == 2
