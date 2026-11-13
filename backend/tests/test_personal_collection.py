from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from hr_platform.auth.security import token_digest
from hr_platform.auth.dependencies import AuthenticatedContext
from hr_platform.auth.models import HRSession, HRUser
from hr_platform.cases.models import SurveyInvitation
from hr_platform.surveys.invitations_router import IssueLink, issue_link
from hr_platform.surveys.models import Survey, SurveyResponse
from test_product_foundation import OPTIONS, account, workspace

pytestmark = pytest.mark.anyio
QUESTIONS = [
    {"id": "scale", "type": "scale", "text_ru": "Оценка", "text_kk": "Баға", "scale_min": 0, "scale_max": 5},
    {"id": "text", "type": "text", "text_ru": "Комментарий", "text_kk": "Пікір"},
    {"id": "single", "type": "single_choice", "text_ru": "Одна причина", "text_kk": "Бір себеп", "options": OPTIONS},
    {"id": "multi", "type": "multiple_choice", "text_ru": "Несколько причин", "text_kk": "Бірнеше себеп", "options": OPTIONS},
    {"id": "optional", "type": "multiple_choice", "text_ru": "Ещё", "text_kk": "Тағы", "options": OPTIONS, "required": False},
]
VALID = {"answers": {"scale": 0, "text": "  Вымышленный ответ  ", "single": "tools", "multi": ["support", "tools"], "optional": []}, "language": "kk", "synthetic_acknowledged": True}


async def prepare(hr, scenario="onboarding"):
    survey = (await hr.post("/api/surveys", json={"title": "Personal collection test", "scenario": scenario, "questions": QUESTIONS, "company_context": "Private HR context"})).json()
    base = f"/api/surveys/{survey['id']}"
    assert survey["collection_kind"] == ("common" if scenario == "pulse" else "personal")
    if scenario == "pulse":
        published = await hr.post(base + "/publish", json={"expected_revision": 1})
        assert published.status_code == 200
        return base, None, None, "/api/public/surveys/" + published.json()["public_token"]
    assert (await hr.post(base + "/publish", json={"expected_revision": 1})).status_code == 409
    case = (await hr.post("/api/cases", json={"case_type": scenario, "person_name": "Вымышленная Анна", "event_date": "2026-11-13", "context": "Private case notes", "synthetic_acknowledged": True})).json()
    attached = await hr.put(f"/api/cases/{case['id']}/surveys/{survey['id']}")
    assert attached.status_code == 200
    invitation = attached.json()
    published = await hr.post(base + "/publish", json={"expected_revision": 1})
    assert published.status_code == 200 and published.json()["public_token"] is None
    assert published.json()["participation_notice"]["kind"] == "personal"
    issued = await hr.post(base + f"/invitations/{invitation['id']}/issue", json={"expected_revision": 0})
    assert issued.status_code == 200
    return base, case, issued.json()["invitation"], "/api/public/invitations/" + issued.json()["path"].removeprefix("/i/")


@pytest.mark.parametrize("scenario", ["onboarding", "exit", "pulse"])
async def test_four_types_follow_frozen_contract_and_named_answers_are_immediate(workspace, scenario):
    app, engine = workspace
    async with account(app, "hr@example.test") as hr, account(app, None) as employee, account(app, "peer@example.test") as peer:
        base, case, invitation, public = await prepare(hr, scenario)
        form = await employee.get(public)
        assert form.status_code == 200 and "Private" not in form.text
        assert form.json()["person_name"] == ("Вымышленная Анна" if case else None)
        assert len(form.json()["questions"]) == 5
        assert (await employee.post(public + "/responses", json=VALID)).status_code == 201
        with Session(engine) as database:
            response = database.scalar(select(SurveyResponse))
            assert response.answers == {"scale": 0, "text": "Вымышленный ответ", "single": "tools", "multi": ["support", "tools"]}
            assert response.invitation_id == (invitation["id"] if invitation else None)
            response_id = response.id
        assert (await employee.get(base + "/responses")).status_code == 401
        assert (await hr.get(base)).json()["status"] == "published"
        if case:
            detail = await peer.get(base + "/responses/" + response_id)
            assert detail.status_code == 200 and detail.json()["person_name"] == "Вымышленная Анна"
            assert detail.json()["questions"] == form.json()["questions"]
            assert (await peer.get(base + "/responses")).json()[0]["id"] == response_id
            assert (await employee.post(public + "/responses", json=VALID)).status_code == 409
            assert (await employee.get(public)).json()["detail"] == "invitation_used"
            assert (await hr.post(base + f"/invitations/{invitation['id']}/issue", json={"expected_revision": 1})).status_code == 409
            assert (await hr.get(base + "/responses/missing")).status_code == 404
            history = (await hr.get(f"/api/cases/{case['id']}")).json()["invitations"][0]
            assert history["status"] == "completed" and history["response_id"] == response_id
        else:
            assert (await hr.get(base + "/responses")).status_code == 403
            assert (await employee.post(public + "/responses", json=VALID)).status_code == 201  # Shared link is not a unique person count.
        assert (await hr.post(base + "/close")).status_code == 200
        assert (await employee.post(public + "/responses", json=VALID)).status_code == 410
        assert (await hr.get(base + "/report")).status_code == 409  # Stage 5 owns structured reporting.


@pytest.mark.parametrize("changes", [
    {"answers": {**VALID["answers"], "single": "unknown"}},
    {"answers": {**VALID["answers"], "single": ["tools"]}},
    {"answers": {**VALID["answers"], "multi": "tools"}},
    {"answers": {**VALID["answers"], "multi": []}},
    {"answers": {**VALID["answers"], "multi": ["tools", "tools"]}},
    {"answers": {**VALID["answers"], "multi": ["unknown"]}},
    {"answers": {**VALID["answers"], "multi": [True]}},
    {"answers": {**VALID["answers"], "scale": True}},
    {"answers": {**VALID["answers"], "scale": 6}},
    {"answers": {**VALID["answers"], "text": ["tools"]}},
    {"answers": {**VALID["answers"], "employee_id": "forged"}},
    {"person_name": "forged"}, {"invitation_id": "forged"}, {"synthetic_acknowledged": False},
])
async def test_bad_answer_neither_completes_nor_stores_invitation(workspace, changes):
    app, engine = workspace
    async with account(app, "hr@example.test") as hr, account(app, None) as employee:
        _, _, invitation, public = await prepare(hr)
        assert (await employee.post(public + "/responses", json={**VALID, **changes})).status_code == 422
        with Session(engine) as database:
            assert database.scalar(select(func.count()).select_from(SurveyResponse)) == 0
            assert database.get(SurveyInvitation, invitation["id"]).completed_at is None


async def test_rotation_revocation_expiry_snapshots_and_secrets(workspace):
    app, engine = workspace
    async with account(app, "hr@example.test") as hr, account(app, None) as employee, account(app, "peer@example.test") as peer:
        base, case, invitation, first_public = await prepare(hr)
        issue = base + f"/invitations/{invitation['id']}/issue"
        raw = first_public.split("/")[-1]
        with Session(engine) as database:
            assert database.get(SurveyInvitation, invitation["id"]).token_hash == token_digest(raw)
        state = await peer.get(base + "/collection")
        assert raw not in state.text and "token_hash" not in state.text
        assert (await employee.get("/api/public/surveys/" + raw)).status_code == 404
        assert (await peer.patch(f"/api/cases/{case['id']}", json={"expected_revision": 1, "person_name": "Изменённое вымышленное имя", "synthetic_acknowledged": True})).status_code == 200
        assert (await employee.get(first_public)).json()["person_name"] == "Вымышленная Анна"
        for payload in ({"expected_revision": 0}, {"expected_revision": 1, "expires_in_days": 0}, {"expected_revision": 1, "expires_in_days": 31}):
            assert (await hr.post(issue, json=payload)).status_code in (409, 422)
        issued = (await peer.post(issue, json={"expected_revision": 1, "expires_in_days": 1})).json()
        public = "/api/public/invitations/" + issued["path"].split("/")[-1]
        assert (await employee.get(first_public)).status_code == 404
        assert (await employee.post(first_public + "/responses", json=VALID)).status_code == 404
        assert (await employee.get(public)).json()["person_name"] == "Изменённое вымышленное имя"
        revoked = await hr.post(base + f"/invitations/{invitation['id']}/revoke", json={"expected_revision": 2})
        assert revoked.status_code == 200 and revoked.json()["link_revision"] == 3
        assert (await employee.get(public)).json()["detail"] == "invitation_revoked"
        assert (await employee.post(public + "/responses", json=VALID)).status_code == 410
        issued = (await hr.post(issue, json={"expected_revision": 3})).json()
        public = "/api/public/invitations/" + issued["path"].split("/")[-1]
        with Session(engine) as database:
            database.get(SurveyInvitation, invitation["id"]).expires_at = datetime.now(UTC) - timedelta(seconds=1)
            database.commit()
        assert (await employee.get(public)).json()["detail"] == "invitation_expired"
        assert (await employee.post(public + "/responses", json=VALID)).status_code == 410
        assert (await hr.get(base + "/collection")).json()["invitations"][0]["status"] == "expired"
        with Session(engine) as database:
            assert database.scalar(select(func.count()).select_from(SurveyResponse)) == 0


async def test_access_boundaries_close_and_disabled_collection(workspace, monkeypatch):
    app, engine = workspace
    async with account(app, "hr@example.test") as hr, account(app, None) as employee:
        base, _, invitation, public = await prepare(hr)
        issue = base + f"/invitations/{invitation['id']}/issue"
        assert (await employee.post(issue, json={"expected_revision": 1})).status_code == 401
        assert (await hr.post(issue, json={"expected_revision": 1}, headers={"X-CSRF-Token": ""})).status_code == 403
        assert (await hr.post(base + "/invitations/missing/issue", json={"expected_revision": 0})).status_code == 404
        for origin in ("", "https://attacker.example"):
            assert (await employee.post(public + "/responses", json=VALID, headers={"Origin": origin})).status_code == 403
        other_base, _, other_invitation, _ = await prepare(hr, "exit")
        assert (await hr.post(other_base + f"/invitations/{invitation['id']}/issue", json={"expected_revision": 1})).status_code == 404
        monkeypatch.setenv("SURVEY_COLLECTION_MODE", "disabled")
        assert (await hr.post(issue, json={"expected_revision": 1})).status_code == 503
        assert (await employee.post(public + "/responses", json=VALID)).status_code == 503
        assert (await hr.post(base + f"/invitations/{invitation['id']}/revoke", json={"expected_revision": 1})).status_code == 200
        assert (await hr.post(other_base + "/close")).status_code == 200
        monkeypatch.setenv("SURVEY_COLLECTION_MODE", "synthetic")
        assert (await hr.post(other_base + f"/invitations/{other_invitation['id']}/issue", json={"expected_revision": 1})).status_code == 409
        with Session(engine) as database:
            assert database.scalar(select(func.count()).select_from(SurveyResponse)) == 0


async def test_multiple_people_and_repeated_case_stages_keep_separate_histories(workspace):
    app, _ = workspace
    async with account(app, "hr@example.test") as hr, account(app, None) as employee:
        base, case, invitation, public = await prepare(hr)
        next_survey = (await hr.post("/api/surveys", json={"title": "Next onboarding stage", "scenario": "onboarding", "questions": QUESTIONS})).json()
        next_base = f"/api/surveys/{next_survey['id']}"
        later = (await hr.put(f"/api/cases/{case['id']}/surveys/{next_survey['id']}")).json()
        second_case = (await hr.post("/api/cases", json={"case_type": "onboarding", "person_name": "Другой вымышленный участник", "event_date": "2026-11-13", "synthetic_acknowledged": True})).json()
        attached_path = f"/api/cases/{second_case['id']}/surveys/{base.split('/')[-1]}"
        second = (await hr.put(attached_path)).json()
        assert (await hr.put(attached_path)).json()["id"] == second["id"]
        issue = await hr.post(base + f"/invitations/{second['id']}/issue", json={"expected_revision": 0})
        assert issue.status_code == 200
        second_public = "/api/public/invitations/" + issue.json()["path"].split("/")[-1]
        assert (await employee.post(public + "/responses", json=VALID)).status_code == 201
        assert (await employee.get(second_public)).json()["person_name"] == "Другой вымышленный участник"
        assert (await employee.post(second_public + "/responses", json=VALID)).status_code == 201
        rows = (await hr.get(base + "/responses")).json()
        assert {row["case_id"] for row in rows} == {case["id"], second_case["id"]}
        assert (await hr.get(next_base + "/responses/" + rows[0]["id"])).status_code == 404
        history = (await hr.get(f"/api/cases/{case['id']}")).json()["invitations"]
        assert {row["id"] for row in history} == {invitation["id"], later["id"]}
        assert (await hr.post(next_base + f"/invitations/{later['id']}/issue", json={"expected_revision": 0})).status_code == 409  # Draft.
        assert (await hr.post(base + "/close")).status_code == 200
        assert (await hr.put(f"/api/cases/{case['id']}/surveys/{base.split('/')[-1]}")).status_code == 409


async def test_issued_url_keeps_its_own_revision_when_another_rotation_commits_before_return(workspace, monkeypatch):
    app, engine = workspace
    async with account(app, "hr@example.test") as hr:
        base, _, invitation, _ = await prepare(hr)
    with Session(engine) as database:
        context = AuthenticatedContext(user=database.scalar(select(HRUser).where(HRUser.email == "hr@example.test")), session=HRSession())
        original_commit = database.commit

        def commit_then_rotate():
            original_commit()
            with Session(engine) as peer:
                row = peer.get(SurveyInvitation, invitation["id"])
                row.link_revision += 1
                row.token_hash = token_digest("peer-issued-synthetic-token")
                peer.commit()

        monkeypatch.setattr(database, "commit", commit_then_rotate)
        issued = issue_link(base.split("/")[-1], invitation["id"], IssueLink(expected_revision=1), context, database)
        assert issued["invitation"].link_revision == 2
        assert issued["path"].startswith("/i/")
    with Session(engine) as database:
        assert database.get(SurveyInvitation, invitation["id"]).link_revision == 3
