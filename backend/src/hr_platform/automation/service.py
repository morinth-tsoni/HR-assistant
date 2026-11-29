import logging
import os
import smtplib
import ssl
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from hr_platform.auth.security import new_token, token_digest
from hr_platform.cases.models import SurveyInvitation
from hr_platform.database import (
    InstanceSettings,
    get_database_engine,
    validate_database_mode,
)
from hr_platform.employees.models import Employee, local_day
from hr_platform.surveys.collection import get_collection_mode
from hr_platform.surveys.models import Survey

from .models import Dispatch, Rule

SCENARIOS = {"day7": "onboarding", "day30": "onboarding", "monthly": "pulse", "exit": "exit"}


def period(rule, employee, day):
    if rule.departments and employee.department not in rule.departments:
        return None
    if rule.id == "exit":
        return employee.exit_event if employee.status == "offboarding" else None
    if rule.id == "monthly":
        return day.strftime("%Y-%m") if employee.segment(day) == "team" else None
    age = (day - employee.hire_date).days
    if employee.status == "active" and age == {"day7": 7, "day30": 30}[rule.id]:
        return employee.hire_date.isoformat()


def deliver(address, path):
    mode = os.getenv("EMAIL_DELIVERY_MODE", "console")
    if mode == "console":
        logging.getLogger(__name__).info("Console invitation prepared")
        return "console"
    if mode != "smtp":
        raise ValueError("Invalid delivery mode")
    message = EmailMessage()
    message["To"], message["From"], message["Subject"] = (
        address,
        os.environ["SMTP_FROM"],
        "Kadro · Приглашение на опрос",
    )
    message.set_content(
        "Пройдите опрос по личной ссылке. Сауалнамадан жеке сілтеме арқылы өтіңіз.\n"
        + os.environ["WEB_ORIGIN"].rstrip("/")
        + path
    )
    port = int(os.getenv("SMTP_PORT", "587"))
    tls = ssl.create_default_context()
    smtp = (
        smtplib.SMTP_SSL(os.environ["SMTP_HOST"], port, timeout=10, context=tls)
        if port == 465
        else smtplib.SMTP(os.environ["SMTP_HOST"], port, timeout=10)
    )
    with smtp:
        if port != 465:
            smtp.starttls(context=tls)
        if os.getenv("SMTP_USER"):
            smtp.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
        smtp.send_message(message)
    return "sent"


def dispatch(db, rule, address, key, survey_id, department=None, employee=None):
    """Reserve before transport. Ambiguous SMTP outcomes are never replayed."""
    db.scalar(select(InstanceSettings).where(InstanceSettings.id == 1).with_for_update())
    now = datetime.now(UTC)
    if get_collection_mode() == "disabled":
        return "disabled", None
    if rule != "test":
        settings = db.get(Rule, rule, populate_existing=True)
        if not employee:
            return "ineligible", None
        db.refresh(employee)
        if (
            not settings
            or not settings.enabled
            or settings.survey_id != survey_id
            or period(settings, employee, local_day()) != key
        ):
            return "ineligible", None
        address, department = employee.email, employee.department
    survey = db.scalar(
        select(Survey).where(Survey.id == survey_id, Survey.status == "published").with_for_update()
    )
    if not survey or rule != "test" and survey.scenario != SCENARIOS[rule]:
        return "noSurvey", None
    if db.scalar(
        select(Dispatch.id).where(
            Dispatch.rule_id == rule, Dispatch.recipient == address, Dispatch.period == key
        )
    ):
        return "duplicate", None
    recent = select(func.count()).select_from(Dispatch).where(Dispatch.created_at >= now - timedelta(hours=1))
    if db.scalar(recent) >= 60 or rule == "test" and db.scalar(recent.where(Dispatch.rule_id == "test")) >= 5:
        return "limited", None
    token = new_token()
    inv = SurveyInvitation(
        survey_id=survey.id,
        department=department,
        token_hash=token_digest(token),
        link_revision=1,
        issued_at=now,
        expires_at=now + timedelta(days=30),
    )
    log = Dispatch(rule_id=rule, recipient=address, period=key, state="reserved", created_at=now)
    db.add_all([inv, log])
    db.commit()
    path = "/i/" + token
    try:
        log.state = deliver(address, path)
    except (OSError, ValueError, KeyError, smtplib.SMTPException):
        log.state = "failed"
        inv.revoked_at = datetime.now(UTC)
    db.commit()
    return log.state, path if rule == "test" and log.state == "console" else None


def tick():
    if get_collection_mode() == "disabled":
        return
    with Session(get_database_engine()) as db:
        validate_database_mode(db)
        day = local_day()
        for rule in db.scalars(select(Rule).where(Rule.enabled.is_(True))).all():
            for employee in db.scalars(select(Employee).where(Employee.status != "inactive")).all():
                key = period(rule, employee, day)
                if key:
                    state, _ = dispatch(db, rule.id, employee.email, key, rule.survey_id, employee=employee)
                    db.commit()
                    if state == "limited":
                        return
