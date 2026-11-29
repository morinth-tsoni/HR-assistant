from datetime import date, timedelta
from hr_platform.employees.importing import parse_file, workbook
from hr_platform.employees.models import Employee
from hr_platform.surveys.models import SurveyResponse


def test_csv_excel_and_segments():
    day = date(2026, 5, 1)
    row = dict(
        full_name="Алина",
        email="TEST@example.kz",
        department="Продажи",
        hire_date=day,
        status="active",
        position=None,
    )
    rows, errors = parse_file(workbook([row]), "xlsx")
    assert not errors and rows[0]["email"] == row["email"].lower()
    csv = "Имя;Email;Отдел;Дата выхода;Статус\nАлина;TEST@example.kz;Продажи;01.05.2026;Работает"
    assert parse_file(csv.encode("cp1251"), "csv") == (rows, [])
    person = Employee(**rows[0])
    assert person.segment(day + timedelta(days=89)) == "onboarding"
    assert person.segment(day + timedelta(days=90)) == "team"
    person.status = "offboarding"
    assert person.segment(day) == "exit"
    assert {"employee_id", "email", "invitation_id", "case_id"}.isdisjoint(
        SurveyResponse.__table__.columns.keys()
    )


import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from hr_platform.automation import service as mail
from hr_platform.automation.models import Dispatch
from hr_platform.employees.models import local_day
from hr_platform.ai.pii import provider_basis
from hr_platform.surveys.executive import cell
from hr_platform.surveys.risk import risk
from test_personal_collection import prepare, VALID
from test_product_foundation import workspace, account


def test_pii_audit_and_small_cells(caplog):
    value = "Иванов Пётр Олегович, Асанова А. Б., Amina Karimova, +7 (701) 123-45-67, +44 20 7946 0958, boss@example.kz"
    cleaned = provider_basis({"evidence": [{"response_id": "r1", "value": value}]})
    assert cleaned["evidence"][0] == {"response_id": "r1", "value": "[…], […], […], […], […], […]"}
    assert "provider_pii_redacted" in caplog.text and "Иванов" not in caplog.text
    rows = [(75, ["Переработки"])] * 4
    assert cell(rows, [True] * 4) == {"hidden": True}
    assert risk({}, cell(rows, [True] * 4), rows) == {}
    rows.append((25, ["Переработки"]))
    current = cell(rows, [True] * 5 + [False] * 5)
    assert current == {"hidden": False, "score": 65, "rate": 50}
    assert risk({"score": 85, "rate": 80}, current, rows) == {
        "risk": "red",
        "reasons": ["score", "rate", "workload"],
    }


@pytest.mark.anyio
async def test_import_atomic_preview_and_mail_deduplication(workspace, monkeypatch):
    app, engine = workspace
    day = local_day()
    row = dict(
        full_name="Алия",
        email="ALYA@example.test",
        department="Продажи",
        position=None,
        hire_date=day - timedelta(days=100),
        status="active",
    )
    path = "/api/employees/import?extension=xlsx"
    async with account(app, "hr@example.test") as hr, account(app, None) as guest:
        assert (await guest.get("/api/employees")).status_code == 401
        assert (await hr.post(path, content=workbook([row]), headers={"X-CSRF-Token": ""})).status_code == 403
        preview = (await hr.post(path, content=workbook([row]))).json()
        assert preview == dict(created=1, updated=0, errors=[], saved=False)
        assert (await hr.get("/api/employees")).json() == []
        bad = (await hr.post(path + "&save=true", content=workbook([row, {**row, "email": "?"}]))).json()
        assert not bad["saved"] and bad["errors"][0]["row"] == 3
        assert (await hr.get("/api/employees")).json() == []
        assert (await hr.post(path + "&save=true", content=workbook([row]))).json()["created"] == 1
        assert (await hr.post(path + "&save=true", content=workbook([row]))).json()["updated"] == 1
        people = (await hr.get("/api/employees?segment=team")).json()
        assert len(people) == 1 and people[0]["email"] == "alya@example.test"
        base, _, _, _ = await prepare(hr, "pulse")
        survey_id = base.split("/")[-1]
        assert (
            await hr.put("/api/automation/monthly", json={"enabled": True, "survey_id": survey_id})
        ).status_code == 200
        paths = []

        def delivery(address, path):
            paths.append((address, path))
            return "console"

        monkeypatch.setattr(mail, "deliver", delivery)
        monkeypatch.setattr(mail, "get_database_engine", lambda: engine)
        mail.tick()
        mail.tick()
        assert len(paths) == 1
        await hr.post(path + "&save=true", content=workbook([{**row, "department": "Маркетинг"}]))
        route = "/api/public/invitations/" + paths[0][1].split("/")[-1] + "/responses"
        assert (await guest.post(route, json=VALID)).status_code == 201
        assert (await guest.post(route, json=VALID)).status_code == 409
        with Session(engine) as db:
            assert db.scalar(select(SurveyResponse)).department == "Продажи"
            assert db.scalar(select(func.count()).select_from(Dispatch)) == 1
        groups = (await hr.get("/api/overview/departments")).json()["departments"]
        assert all(group["points"][-1] == {"hidden": True} and "risk" not in group for group in groups)
        for _ in range(5):
            reply = await hr.post(
                "/api/automation/test", json={"email": row["email"], "survey_id": survey_id}
            )
            assert reply.status_code == 200 and reply.json()["path"].startswith("/i/")
        assert (
            await hr.post("/api/automation/test", json={"email": row["email"], "survey_id": survey_id})
        ).status_code == 429
        assert "answers" not in (await hr.get("/api/automation")).text


def test_smtp_transport(monkeypatch):
    from unittest.mock import MagicMock

    server = MagicMock()
    monkeypatch.setattr(mail.smtplib, "SMTP", lambda *args, **kwargs: server)
    for key, value in {
        "EMAIL_DELIVERY_MODE": "smtp",
        "SMTP_HOST": "example.test",
        "SMTP_PORT": "587",
        "SMTP_FROM": "hr@example.test",
        "SMTP_USER": "hr",
        "SMTP_PASSWORD": "sample",
        "WEB_ORIGIN": "https://demo.example.test",
    }.items():
        monkeypatch.setenv(key, value)
    assert mail.deliver("guest@example.test", "/i/synthetic") == "sent"
    server.starttls.assert_called_once()
    server.login.assert_called_once_with("hr", "sample")
    msg = server.send_message.call_args.args[0]
    assert msg["To"] == "guest@example.test" and "https://demo.example.test/i/synthetic" in msg.get_content()
