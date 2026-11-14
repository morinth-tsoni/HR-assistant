import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from hr_platform.surveys.catalog import TEMPLATE_CATALOG
from hr_platform.surveys.models import Survey
from test_product_foundation import account, workspace

pytestmark = pytest.mark.anyio


async def test_catalog_has_six_bilingual_bases_and_persists_selected_origin(workspace):
    app, engine = workspace
    async with account(app, "hr@example.test") as client:
        response = await client.get("/api/surveys/templates")
        assert response.status_code == 200
        bases = response.json()
        assert len(bases) == 6 and len({item["id"] for item in bases}) == 6
        assert {scenario: sum(item["scenario"] == scenario for item in bases) for scenario in ("onboarding", "pulse", "exit")} == {"onboarding": 3, "pulse": 2, "exit": 1}
        for item in bases:
            assert item["version"] == 1 and item["translations_need_review"]
            assert item["description_ru"].strip() and item["description_kk"].strip()
            created = await client.post("/api/surveys", json={"title": item["title_ru"], "scenario": item["scenario"], "template_id": item["id"]})
            assert created.status_code == 201
            survey = created.json()
            assert survey["template_id"] == item["id"] and survey["template_version"] == 1
            assert survey["questions"] == item["questions"]
            updated = await client.patch(f"/api/surveys/{survey['id']}", json={"expected_revision": 1, "title": "Адаптированная основа"})
            assert updated.json()["template_id"] == item["id"]
        with Session(engine) as database:
            assert len(list(database.scalars(select(Survey)))) == 6


@pytest.mark.parametrize("template_id,scenario", [("missing", "pulse"), ("exit_reasons", "onboarding"), ("onboarding_week1", "exit")])
async def test_template_must_belong_to_selected_direction(workspace, template_id, scenario):
    app, _ = workspace
    async with account(app, "hr@example.test") as client:
        assert (await client.post("/api/surveys", json={"title": "Invalid base", "scenario": scenario, "template_id": template_id})).status_code == 422


async def test_edit_move_options_and_publish_delete_use_the_saved_revision(workspace):
    app, _ = workspace
    async with account(app, "hr@example.test") as first, account(app, "peer@example.test") as peer:
        created = (await first.post("/api/surveys", json={"title": "Four type editing", "scenario": "exit", "template_id": "exit_reasons"})).json()
        path = f"/api/surveys/{created['id']}"
        questions = created["questions"]
        ids = [item["id"] for item in questions[0]["options"]]
        questions[0]["options"].reverse()
        questions.reverse()
        edited = await peer.patch(path, json={"expected_revision": 1, "questions": questions})
        assert edited.status_code == 200 and edited.json()["revision"] == 2
        assert [item["id"] for item in edited.json()["questions"][-1]["options"]] == list(reversed(ids))
        assert (await first.delete(path + "?expected_revision=1")).status_code == 409
        assert (await first.get(path)).status_code == 200
        assert (await peer.delete(path + "?expected_revision=2")).status_code == 204
        pulse = (await first.post("/api/surveys", json={"title": "Pulse version", "scenario": "pulse", "template_id": "pulse_short"})).json()
        path = f"/api/surveys/{pulse['id']}"
        assert (await peer.patch(path, json={"expected_revision": 1, "title": "Peer updated"})).status_code == 200
        assert (await first.post(path + "/publish", json={"expected_revision": 1})).status_code == 409
        published = await first.post(path + "/publish", json={"expected_revision": 2})
        assert published.status_code == 200 and published.json()["title"] == "Peer updated"
        assert published.json()["revision"] == 3
        assert (await first.patch(path, json={"expected_revision": 3, "title": "After publish"})).status_code == 409


async def test_common_choices_publish_and_personal_bases_require_a_case(workspace):
    app, _ = workspace
    async with account(app, "hr@example.test") as client:
        for template in TEMPLATE_CATALOG.values():
            if template.id == "pulse_short":
                continue
            created = (await client.post("/api/surveys", json={"title": template.title_ru, "scenario": template.scenario, "template_id": template.id})).json()
            assert (await client.post(f"/api/surveys/{created['id']}/publish", json={"expected_revision": 1})).status_code == (200 if template.scenario == "pulse" else 409)
