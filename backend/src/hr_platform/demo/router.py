from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from hr_platform.auth.dependencies import AuthenticatedContext, get_authenticated_context
from hr_platform.database import get_database_session, require_demo_database
from hr_platform.demo.models import DemoDataset
from hr_platform.demo.showcase import DATASET_ID
from hr_platform.surveys.models import Survey

router = APIRouter(prefix="/api/demo", tags=["fictional showcase"])


@router.get("/showcase")
def showcase(_: AuthenticatedContext = Depends(get_authenticated_context), database: Session = Depends(get_database_session)):
    require_demo_database(database)
    dataset = database.get(DemoDataset, DATASET_ID)
    if not dataset:
        return {"installed":False}
    manifest = dataset.manifest
    live = database.get(Survey, manifest["surveys"]["pulse-live"])
    return {"installed":True,"version":dataset.version,"anchor_date":dataset.anchor_date.isoformat(),"company_ru":manifest["company_ru"],"company_kk":manifest["company_kk"],"context_headcount":manifest["context_headcount"],"routes":manifest["routes"],"public_form":f"/s/{live.public_token}" if live and live.status=="published" and live.public_token else None}
