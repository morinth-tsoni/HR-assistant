from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from hr_platform.auth.dependencies import get_authenticated_context, require_csrf
from hr_platform.database import InstanceSettings, get_database_session

from .importing import HEADERS, LIMIT, parse_file, workbook
from .models import Employee

router = APIRouter(prefix="/api/employees", dependencies=[Depends(get_authenticated_context)])


@router.get("")
def employees(
    department: str | None = None, segment: str | None = None, db: Session = Depends(get_database_session)
):
    query = select(Employee).order_by(Employee.full_name, Employee.email)
    if department:
        query = query.where(Employee.department == department)
    return [
        dict(id=e.id, segment=e.segment(), **{k: getattr(e, k) for k in HEADERS})
        for e in db.scalars(query)
        if not segment or e.segment() == segment
    ]


@router.get("/template.xlsx")
def template():
    return Response(
        workbook(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=employees.xlsx"},
    )


@router.post("/import", dependencies=[Depends(require_csrf)])
async def import_file(
    request: Request, extension: str, save: bool = False, db: Session = Depends(get_database_session)
):
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > LIMIT:
            raise HTTPException(413, "fileLarge")
        data.extend(chunk)
    try:
        rows, errors = parse_file(data, extension)
    except Exception as exc:
        code = str(exc)
        raise HTTPException(
            422, code if code in {"fileLarge", "fileHeaders", "fileType"} else "fileInvalid"
        ) from None
    if save:
        db.scalar(select(InstanceSettings).where(InstanceSettings.id == 1).with_for_update())
    existing = {
        e.email: e for e in db.scalars(select(Employee).where(Employee.email.in_([r["email"] for r in rows])))
    }
    creates = sum(r["email"] not in existing for r in rows)
    if save and not errors:
        for row in rows:
            previous = existing.get(row["email"])
            if row["status"] == "offboarding" and (not previous or previous.status != "offboarding"):
                row["exit_event"] = str(uuid4())
            if row["email"] in existing:
                for k, value in row.items():
                    setattr(existing[row["email"]], k, value)
            else:
                db.add(Employee(**row))
        db.commit()
    return {
        "created": creates,
        "updated": len(rows) - creates,
        "errors": errors,
        "saved": save and not errors,
    }
