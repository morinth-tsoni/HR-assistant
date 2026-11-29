import asyncio
from contextlib import suppress
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError

from hr_platform.auth.router import router as auth_router
from hr_platform.auth.admin_router import router as admin_router
from hr_platform.cases.router import router as cases_router
from hr_platform.auth.security import is_production, validate_security_settings
from hr_platform.surveys.router import router as surveys_router
from hr_platform.surveys.invitations_router import router as invitations_router
from hr_platform.surveys.public_router import router as public_surveys_router
from hr_platform.surveys.collection import validate_collection_settings
from hr_platform.surveys.reports_router import router as reports_router
from hr_platform.surveys.analysis_router import router as analysis_router
from hr_platform.actions.router import router as actions_router
from hr_platform.ai.router import router as ai_router
from hr_platform.surveys.series import router as series_router
from hr_platform.surveys.overview import router as overview_router
from hr_platform.demo.router import router as demo_router
from hr_platform.database import get_database_engine, validate_database_mode
from hr_platform.settings import get_data_mode
from sqlalchemy.orm import Session
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError


logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    validate_security_settings()
    validate_collection_settings()
    get_data_mode()
    with Session(get_database_engine()) as database:
        validate_database_mode(database)
    from hr_platform.automation.service import tick
    async def scheduler():
        while True:
            try:
                await asyncio.to_thread(tick)
            except Exception as exc:
                logger.error("Dispatch scheduler failed (%s)", type(exc).__name__)
            await asyncio.sleep(60)
    task = asyncio.create_task(scheduler())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


app = FastAPI(title="HR Platform API", version="0.1.0", lifespan=lifespan)


@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, error: RequestValidationError) -> JSONResponse:
    # Validation diagnostics must not echo submitted passwords or HR free text.
    details = [{key: item[key] for key in ("type", "loc", "msg")} for item in error.errors()]
    return JSONResponse(status_code=422, content={"detail": details})


@app.middleware("http")
async def enforce_https_in_production(request: Request, call_next):
    try:
        proto = request.headers.get("x-forwarded-proto", request.url.scheme)
        if is_production() and proto != "https" and request.url.path not in {"/api/health", "/api/ready"}:
            return JSONResponse(status_code=400, content={"detail": "HTTPS is required"})
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response
    except Exception as exc:
        logger.error("Request failed (%s)", type(exc).__name__)
        return JSONResponse(status_code=500, content={"detail": "Internal server error"})


from hr_platform.employees.router import router as employees_router
from hr_platform.surveys.executive import router as executive_router
from hr_platform.automation.router import router as automation_router
app.include_router(automation_router)
app.include_router(executive_router)
app.include_router(employees_router)
app.include_router(auth_router)
app.include_router(admin_router)
app.include_router(cases_router)
app.include_router(surveys_router)
app.include_router(invitations_router)
app.include_router(public_surveys_router)
app.include_router(reports_router)
app.include_router(analysis_router)
app.include_router(actions_router)
app.include_router(ai_router)
app.include_router(series_router)
app.include_router(overview_router)
app.include_router(demo_router)


@app.get("/api/health", tags=["health"])
def health_check() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/ready", tags=["health"])
def readiness_check() -> JSONResponse:
    try:
        with Session(get_database_engine()) as database:
            validate_database_mode(database)
            revisions = set(database.scalars(text("SELECT version_num FROM alembic_version")))
            if revisions != {"0014_dispatch"}:
                raise RuntimeError("Database migrations are not current")
        return JSONResponse(content={"status": "ready"})
    except (RuntimeError, SQLAlchemyError):
        return JSONResponse(status_code=503, content={"status": "unavailable"})