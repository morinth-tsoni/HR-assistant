from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from hr_platform.actions.models import ActionEvent, HRAction
from hr_platform.demo.models import DemoDataset
from hr_platform.demo.showcase import DATASET_ID, fid, install_showcase
from hr_platform.database import InstanceSettings
from hr_platform.surveys.models import AnalysisVersion, Survey, SurveyResponse
from test_product_foundation import account, workspace

pytestmark=pytest.mark.anyio


def enable_demo(engine,monkeypatch):
    monkeypatch.setenv("APP_DATA_MODE","demo")
    with Session(engine) as db:
        db.get(InstanceSettings,1).data_mode="demo";db.commit()


async def test_showcase_counts_sources_timing_and_latest_case_bases(workspace,monkeypatch):
    app,engine=workspace;enable_demo(engine,monkeypatch)
    with Session(engine) as db:
        installed=install_showcase(db,"hr@example.test",acknowledged=True)
        assert installed["created"] and installed["initial_counts"]["responses"]==251
        assert db.scalar(select(func.count()).select_from(Survey))==14
        assert db.scalar(select(func.count()).select_from(SurveyResponse))==251
        assert db.scalar(select(func.count()).select_from(AnalysisVersion))==5
        for response in db.scalars(select(SurveyResponse)):
            survey=db.get(Survey,response.survey_id)
            assert survey.published_at <= response.submitted_at
            assert not survey.closed_at or response.submitted_at <= survey.closed_at
        assert db.scalar(select(func.count()).select_from(HRAction))==6
        for action in db.scalars(select(HRAction)):
            event=db.scalar(select(ActionEvent).where(ActionEvent.action_id==action.id,ActionEvent.revision==action.revision))
            assert event and event.snapshot["description"]==action.description
    async with account(app,"peer@example.test") as hr,account(app,None) as guest:
        story=(await hr.get("/api/demo/showcase")).json();assert story["installed"] and story["context_headcount"]==72
        assert (await guest.get("/api/demo/showcase")).status_code==401
        overview=(await hr.get("/api/overview")).json();directions={d["scenario"]:d for d in overview["directions"]}
        assert (directions["onboarding"]["response_count"],directions["onboarding"]["case_count"] )==(13,None)
        assert (directions["exit"]["response_count"],directions["exit"]["case_count"])==(6,None)
        assert directions["pulse"]["response_count"]==232 and directions["pulse"]["case_count"] is None
        clarity=next(m for m in directions["onboarding"]["metrics"] if m["question"]["id"]=="week1-clarity")
        assert clarity["base_count"]==6 and clarity["mean"] in (2.67,4)
        exit_metric=next(m for m in directions["exit"]["metrics"] if m["question"]["id"]=="exit-factors")
        assert exit_metric["valid_count"]==3 and exit_metric["status"]=="insufficient_data"
        waves=(await hr.get(f"/api/surveys/{fid('pulse-2')}/series")).json()["waves"]
        closed=[w for w in waves if w["status"]=="closed"]
        assert [w["metrics"][0]["mean"] for w in closed]==[2.2,3.2]
        assert closed[1]["metrics"][0]["mean_delta"]==1
        assert not next(w for w in waves if w["status"]=="draft")["comparison"]["core_matches"]
        form=(await guest.get('/api/public/surveys/'+story["public_form"].split('/')[-1])).json()
        assert form["collection_mode"]=="synthetic" and form["questions"]
        assert {s["kind"] for s in overview["signals"]} >= {"overdue_action","effect_pending","review_pending"}


async def test_repeat_install_preserves_hr_changes_and_original_dates(workspace,monkeypatch):
    _,engine=workspace;enable_demo(engine,monkeypatch)
    with Session(engine) as db:
        first=install_showcase(db,"hr@example.test",acknowledged=True)
        db.get(Survey,fid("pulse-draft")).title="Ручная работа HR"
        db.commit()
        again=install_showcase(db,"peer@example.test",acknowledged=True,anchor_date=datetime.now(UTC).date()-timedelta(days=10))
        assert not again["created"] and again["anchor_date"]==first["anchor_date"]
        assert db.get(Survey,fid("pulse-draft")).title=="Ручная работа HR"
        assert db.scalar(select(func.count()).select_from(DemoDataset))==1
        assert db.scalar(select(func.count()).select_from(SurveyResponse))==251


async def test_install_refuses_standard_unacknowledged_missing_author_future_and_collisions(workspace,monkeypatch):
    from fastapi import HTTPException
    app,engine=workspace
    with Session(engine) as db:
        with pytest.raises(ValueError):install_showcase(db,"hr@example.test")
        with pytest.raises(HTTPException):install_showcase(db,"hr@example.test",acknowledged=True)
        assert db.scalar(select(func.count()).select_from(Survey))==0
    async with account(app,"hr@example.test") as hr:
        assert (await hr.get("/api/demo/showcase")).status_code==403
    enable_demo(engine,monkeypatch)
    with Session(engine) as db:
        with pytest.raises(ValueError):install_showcase(db,"missing@example.test",acknowledged=True)
        with pytest.raises(ValueError):install_showcase(db,"hr@example.test",acknowledged=True,anchor_date=datetime.now(UTC).date()+timedelta(days=1))
    async with account(app,"hr@example.test") as hr:
        created=(await hr.post('/api/surveys',json={"title":"Существующий объект","scenario":"pulse"})).json()
    with Session(engine) as db:
        db.get(Survey,created['id']).id=fid('pulse-1');db.commit()
        with pytest.raises(ValueError,match="nothing was overwritten"):install_showcase(db,"hr@example.test",acknowledged=True)
        assert db.scalar(select(func.count()).select_from(Survey))==1
        assert not db.get(DemoDataset,DATASET_ID)


async def test_install_rolls_back_everything_on_midway_failure(workspace,monkeypatch):
    _,engine=workspace;enable_demo(engine,monkeypatch)
    with Session(engine) as db,patch('hr_platform.demo.showcase.validate_answers',side_effect=ValueError('fixture failure')):
        with pytest.raises(ValueError,match='fixture failure'):install_showcase(db,'hr@example.test',acknowledged=True)
        assert db.scalar(select(func.count()).select_from(Survey))==0
        assert not db.get(DemoDataset,DATASET_ID)
