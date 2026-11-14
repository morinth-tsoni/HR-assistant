"""Verify clean standard/demo deployments, browser flow and PostgreSQL recovery.

Creates only uniquely named disposable Docker projects; preserves the user's
running hr-demo project. Requires locked Python/npm dependencies and Chromium.
"""

import argparse
from datetime import datetime, UTC
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid

from database_backup import backup, db_container, metadata, restore, sql


ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / "artifacts"


def run(command: list[str], *, env: dict | None = None, capture: bool = False) -> str:
    result = subprocess.run(command, cwd=ROOT, env=env, stdout=subprocess.PIPE if capture else None, stderr=subprocess.PIPE if capture else None, text=capture)
    if result.returncode:
        if capture:
            print(result.stderr[-6000:], file=sys.stderr)
        raise RuntimeError(f"Command failed: {command[0]} {command[1]}")
    return result.stdout.strip() if capture else ""


def unused_port() -> int:
    with socket.socket() as connection:
        connection.bind(("127.0.0.1", 0))
        return connection.getsockname()[1]


def wait_ready(origin: str) -> None:
    deadline = time.monotonic() + 90
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    while time.monotonic() < deadline:
        try:
            with opener.open(origin + "/api/ready", timeout=3) as response:
                if json.load(response) == {"status": "ready"}:
                    return
        except (OSError, urllib.error.URLError):
            pass
        time.sleep(1)
    raise RuntimeError("The disposable deployment did not become ready")


def database_fingerprint(container: str, database: str | None = None) -> dict:
    names = ["demo_datasets", "hr_users", "survey_series", "surveys", "survey_responses", "survey_cases", "survey_invitations", "survey_analysis_versions", "hr_actions", "hr_action_events", "ai_jobs", "ai_queue_gate", "instance_settings"]
    # Deterministic fingerprints retain no HR text in artifacts or logs.
    return {name: sql(container, f"SELECT md5(COALESCE(string_agg(row_to_json(t)::text, '' ORDER BY t.id), '')) FROM {name} t", database) for name in names}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-no-cache", action="store_true")
    parser.add_argument("--skip-unit-checks", action="store_true", help="Local delivery debugging after unit/build checks already passed; CI never uses this")
    args = parser.parse_args()
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if not npm:
        raise SystemExit("npm must be available")
    ARTIFACTS.mkdir(exist_ok=True)
    suffix = uuid.uuid4().hex[:10]
    standard_project, demo_project = f"hr-delivery-{suffix}-standard", f"hr-delivery-{suffix}-demo"
    env = os.environ.copy()
    for name in ("AI_ENABLED", "AI_FREE_PROJECT_CONFIRMED", "AI_MODEL", "GEMINI_API_KEY", "GOOGLE_API_KEY", "AI_QUALIFICATION_FILE"):
        env.pop(name, None)
    # Do not inherit a user's restored/demo/customer database address or credentials.
    env.pop("DEMO_DATABASE_URL", None)
    env.update(APP_ENV="development", APP_DATA_MODE="standard", POSTGRES_DB="hr_delivery_standard", POSTGRES_USER="hr_delivery_standard", POSTGRES_PASSWORD=secrets.token_urlsafe(24), DATABASE_URL="postgresql+psycopg://unused:unused@127.0.0.1:1/standard_reference", SESSION_SECRET="delivery-check-only-session-secret-isolated")
    ports = set()
    while len(ports) < 5:
        ports.add(unused_port())
    db_port, api_port, web_port, demo_api, demo_web = sorted(ports)
    env.update(DB_PORT=str(db_port), API_PORT=str(api_port), WEB_PORT=str(web_port), WEB_ORIGIN=f"http://localhost:{web_port}", DEMO_API_PORT=str(demo_api), DEMO_WEB_PORT=str(demo_web))
    standard = ["docker", "compose", "--env-file", ".env.example", "-f", "compose.yaml", "-p", standard_project]
    demo = ["docker", "compose", "--env-file", ".env.example", "-f", "compose.demo.yaml", "-p", demo_project]
    # API only: no live worker. The explicit test process below injects a
    # synthetic provider and a throwaway receipt inside this container's /tmp.
    ai_overlay = ARTIFACTS / f"ai-ci-{suffix}.json"
    ai_overlay.write_text(json.dumps({"services": {"api": {"environment": {"AI_ENABLED": "true", "AI_FREE_PROJECT_CONFIRMED": "true", "AI_MODEL": "gemini-test", "GEMINI_API_KEY": "CI-TEST-ONLY-NOT-A-REAL-KEY", "AI_QUALIFICATION_FILE": "/tmp/ai-ci-receipt.json"}}}}), encoding="utf-8")
    demo[demo.index("-p"):demo.index("-p")] = ["-f", str(ai_overlay)]
    success = False
    started = []
    ai_handler = None
    ai_handler_log = None
    try:
        print("[1/6] Backend/frontend checks", flush=True)
        if not args.skip_unit_checks:
            run([sys.executable, "-m", "pytest", "-c", "backend/pyproject.toml", "backend/tests"], env=env)
            run(["node", "scripts/verify_palette.cjs"], env=env)
            run([npm, "--prefix", "web", "test"], env=env)
            run([npm, "--prefix", "web", "run", "build"], env=env)
        else:
            print("Unit/build checks explicitly skipped in this local delivery run", flush=True)

        print("[2/6] Clean standard and demo Docker projects", flush=True)
        for compose in (standard, demo):
            run(compose + ["build"] + (["--no-cache"] if args.build_no_cache else []), env=env, capture=True)
            started.append(compose)
            run(compose + ["up", "-d", "--wait", "--wait-timeout", "90"], env=env, capture=True)
        origin = f"http://localhost:{demo_web}"
        wait_ready(f"http://localhost:{web_port}")
        wait_ready(origin)
        standard_db = db_container("compose.yaml", standard_project, ".env.example")
        demo_db = db_container("compose.demo.yaml", demo_project, ".env.example")
        assert metadata(standard_db)["data_mode"] == "standard"
        assert metadata(demo_db)["data_mode"] == "demo"
        normal_before = database_fingerprint(standard_db)
        api_id = run(demo + ["ps", "-q", "api"], env=env, capture=True)

        # Migrate populated old history and test real PostgreSQL locks/constraints
        # in a third, newly created DB inside this disposable project's container.
        foundation_database = "foundation_" + uuid.uuid4().hex
        sql(demo_db, f'CREATE DATABASE "{foundation_database}"', "postgres")
        foundation_script = (ROOT / "backend/tests/foundation_checks.py").read_text(encoding="utf-8") + "\nrun_disposable_postgres_checks()\n"
        checked = subprocess.run(["docker", "exec", "-i", "-e", "HR_FOUNDATION_DISPOSABLE=1", "-e", "HR_FOUNDATION_DATABASE=" + foundation_database, api_id, "python", "-"], input=foundation_script, text=True, encoding="utf-8", stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if checked.returncode:
            print(checked.stderr[-6000:], file=sys.stderr)
            raise RuntimeError("PostgreSQL foundation verification failed")
        print(checked.stdout.strip(), flush=True)

        ai_handler_log = (ARTIFACTS / f"ai-ci-handler-{suffix}.log").open("w", encoding="utf-8")
        ai_handler = subprocess.Popen(["docker", "exec", "-i", "-e", "HR_AI_TEST_DISPOSABLE=1", api_id, "python", "-"], stdin=subprocess.PIPE, stdout=ai_handler_log, stderr=ai_handler_log, text=True, encoding="utf-8")
        ai_script = (ROOT / "backend/tests/ai_e2e_worker.py").read_text(encoding="utf-8") + "\nmain()\n"
        ai_handler.stdin.write(ai_script)
        ai_handler.stdin.close()
        for _ in range(30):
            if subprocess.run(["docker", "exec", api_id, "test", "-f", "/tmp/ai-ci-ready"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
                break
            if ai_handler.poll() is not None:
                raise RuntimeError("Synthetic AI handler failed; see the local CI handler log")
            time.sleep(1)
        else:
            raise RuntimeError("Synthetic AI handler did not become ready")

        print("[3/6] Provision disposable HR account and run real Playwright flow", flush=True)
        env.update(HR_DELIVERY_PASSWORD=secrets.token_urlsafe(20), HR_E2E_ORIGIN=origin, HR_E2E_EMAIL="delivery@example.test", HR_E2E_DISPOSABLE="1")
        env["HR_E2E_PASSWORD"] = env["HR_DELIVERY_PASSWORD"]
        seed = "import os; from hr_platform.auth import cli; cli.getpass=lambda _:os.environ['HR_DELIVERY_PASSWORD']; cli.create_hr_account('delivery@example.test', is_admin=True)"
        run(["docker", "exec", "-e", "HR_DELIVERY_PASSWORD", api_id, "python", "-c", seed], env=env, capture=True)
        run(["docker", "exec", api_id, "python", "-m", "hr_platform.demo.cli", "--owner-email", "delivery@example.test", "--acknowledge-synthetic"], env=env, capture=True)
        run([npm, "--prefix", "web", "run", "test:e2e"], env=env)
        run([sys.executable, "backend/tests/integration_foundation_flow.py"], env=env)
        run(["docker", "exec", api_id, "touch", "/tmp/ai-ci-stop"], env=env, capture=True)
        if ai_handler.wait(timeout=20) != 0:
            raise RuntimeError("Synthetic AI handler failed")
        ai_handler_log.close()

        print("[4/6] Binary PostgreSQL backup, checksum and restore to a NEW database", flush=True)
        archive = ARTIFACTS / f"delivery-{suffix}.dump"
        before = database_fingerprint(demo_db)
        backup(demo_db, archive)
        restored_name = "delivery_restored_" + suffix
        restore(demo_db, archive, restored_name, "demo")
        assert database_fingerprint(demo_db, restored_name) == before
        assert sql(demo_db, "SELECT count(*) FROM hr_sessions WHERE revoked_at IS NULL", restored_name) == "0"
        # Repeating restore must refuse the now-existing target, without changing it.
        try:
            restore(demo_db, archive, restored_name, "demo")
        except ValueError as error:
            assert "already exists" in str(error)
        else:
            raise AssertionError("Restore unexpectedly accepted an existing target")

        print("[5/6] Report from restored storage; source and standard DB remain unchanged", flush=True)
        restore_url = "postgresql+psycopg://hr_demo:local-demo-only@db:5432/" + restored_name
        verify_report = "from sqlalchemy import select,func; from sqlalchemy.orm import Session; from hr_platform.actions.models import HRAction; from hr_platform.database import get_database_engine,validate_database_mode; from hr_platform.surveys.models import Survey,SurveyResponse; from hr_platform.surveys.reporting import build_report; s=Session(get_database_engine()); validate_database_mode(s); survey=s.scalar(select(Survey).where(Survey.status=='closed',Survey.collection_kind=='common',Survey.template_id=='pulse_short',Survey.title.like('E2E synthetic pulse %'))); rows=list(s.scalars(select(SurveyResponse).where(SurveyResponse.survey_id==survey.id))); report=build_report(survey,rows,demo_mode=True); assert report.total_responses==13 and s.scalar(select(func.count()).select_from(HRAction).where(HRAction.survey_id==survey.id, HRAction.removed_at.is_(None)))>=1 and survey.template_id=='pulse_short' and survey.template_version==1; s.close(); print('Restored report and action plan verified')"
        run(["docker", "exec", "-e", "DEMO_DATABASE_URL=" + restore_url, api_id, "python", "-c", verify_report], env=env, capture=True)
        assert int(sql(demo_db, "SELECT count(*) FROM survey_cases", restored_name)) >= 2
        assert int(sql(demo_db, "SELECT count(*) FROM survey_invitations", restored_name)) >= 3
        assert int(sql(demo_db, "SELECT count(*) FROM survey_responses r JOIN survey_invitations i ON i.id=r.invitation_id AND i.survey_id=r.survey_id WHERE i.completed_at IS NOT NULL AND i.person_name_snapshot IS NOT NULL", restored_name)) >= 1
        assert sql(demo_db, "SELECT count(*) FROM survey_cases c JOIN hr_users h ON h.id=c.created_by_id WHERE NOT h.is_active", restored_name) == "1"
        assert int(sql(demo_db, "SELECT count(*) FROM survey_analysis_versions", restored_name)) >= 3
        assert sql(demo_db, "SELECT count(*) FROM survey_analysis_versions v JOIN hr_users h ON h.id=v.created_by_id WHERE v.snapshot->>'method_version'='demo-v1' AND jsonb_array_length(v.snapshot::jsonb->'questions') > 0", restored_name) == sql(demo_db, "SELECT count(*) FROM survey_analysis_versions", restored_name)
        assert int(sql(demo_db, "SELECT count(*) FROM hr_actions", restored_name)) >= 3
        assert sql(demo_db, "SELECT count(*) FROM hr_actions a WHERE NOT EXISTS (SELECT 1 FROM hr_action_events e WHERE e.action_id=a.id AND e.revision=a.revision)", restored_name) == "0"
        assert int(sql(demo_db, "SELECT count(*) FROM ai_jobs WHERE state='succeeded' AND result IS NOT NULL", restored_name)) >= 2
        assert sql(demo_db, "SELECT paused_reason FROM ai_queue_gate WHERE id=1", restored_name) == "quota_exhausted"
        assert int(sql(demo_db, "SELECT count(*) FROM survey_series", restored_name)) >= 1
        assert int(sql(demo_db, "SELECT count(*) FROM surveys WHERE series_id IS NOT NULL AND repeated_from_id IS NOT NULL", restored_name)) >= 2
        assert sql(demo_db, "SELECT count(*) FROM demo_datasets WHERE id='keruen-lab-v1' AND version=1", restored_name) == "1"
        verify_showcase = "from sqlalchemy.orm import Session; from hr_platform.database import get_database_engine; from hr_platform.demo.models import DemoDataset; from hr_platform.surveys.overview import build_overview; s=Session(get_database_engine()); d=s.get(DemoDataset,'keruen-lab-v1'); assert d and len(d.manifest['surveys'])==10; o=build_overview(s); assert all(x['response_count']>0 for x in o['directions']); s.close(); print('Restored fictional company, dates, sources and overviews verified')"
        run(["docker", "exec", "-e", "DEMO_DATABASE_URL=" + restore_url, api_id, "python", "-c", verify_showcase], env=env, capture=True)
        assert database_fingerprint(demo_db) == before
        assert database_fingerprint(standard_db) == normal_before
        run(["docker", "exec", api_id, "alembic", "check"], env=env, capture=True)
        standard_api = run(standard + ["ps", "-q", "api"], env=env, capture=True)
        run(["docker", "exec", standard_api, "alembic", "check"], env=env, capture=True)
        for container in (api_id, run(demo + ["ps", "-q", "web"], env=env, capture=True)):
            assert run(["docker", "exec", container, "id", "-u"], capture=True) != "0"
        success = True
        result = {"status": "passed", "unit_checks": "skipped" if args.skip_unit_checks else "passed", "checked_at": datetime.now(UTC).isoformat(), "standard_project": standard_project, "demo_project": demo_project, "checks": ["unit tests", "palette contrast", "static build", "fresh Docker volumes", "standard/demo readiness", "populated 0004 migration and downgrade", "PostgreSQL FKs and uniqueness", "concurrent revisions and last administrator", "shared HR workspace and case history", "Playwright employee and HR flow", "deep links, history, mobile keyboard and RU/KZ", "four-type preparation, autosave, conflict and lost acknowledgement", "restored template origin", "four-type named collection and immediate answer", "personal token rotation, revocation, expiry and concurrent submits", "four-type live metrics, UTC periods and evidence", "manual versions, conflict and idempotent lost acknowledgement", "restored immutable analysis snapshots", "standalone early/theme actions, filtering and effect", "action CAS, legacy compatibility and event history", "restored action identities, sources and events", "durable AI proposals with an injected CI provider", "AI queue SKIP LOCKED, pacing, lease recovery and fencing", "selective question acceptance and preserved manual work", "AI answer/metric evidence and action provenance", "restored AI jobs and quota pause", "idempotent series repeats, strict core comparison and overview sources", "restored frozen series cores and repeat provenance", "fictional company installer, complete HR showcase and independent employee participation", "restored showcase provenance and scenario dates", "binary backup integrity", "restore without overwrite", "restored report/actions/cases/invitations", "revoked restored sessions", "source and standard isolation", "migration consistency", "non-root runtime"]}
        if args.skip_unit_checks:
            result["checks"] = [item for item in result["checks"] if item not in {"unit tests", "palette contrast", "static build"}]
        (ARTIFACTS / "delivery-result.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    finally:
        if ai_handler and ai_handler.poll() is None:
            try:
                run(["docker", "exec", api_id, "touch", "/tmp/ai-ci-stop"], env=env, capture=True)
                ai_handler.wait(timeout=15)
            except (RuntimeError, subprocess.TimeoutExpired):
                ai_handler.terminate()
        if ai_handler_log and not ai_handler_log.closed:
            ai_handler_log.close()
        if not success:
            for compose in started:
                try:
                    logs = run(compose + ["logs", "--no-color", "--tail", "30", "api", "web"], env=env, capture=True)
                    print(logs[-6000:], file=sys.stderr)
                except RuntimeError:
                    pass
        print("[6/6] Remove only the two disposable verification projects and their volumes", flush=True)
        for compose in reversed(started):
            try:
                run(compose + ["down", "--volumes", "--remove-orphans"], env=env, capture=True)
            except RuntimeError:
                print("Cleanup failed for " + compose[-1], file=sys.stderr)
    if success:
        print("Delivery verification passed; evidence is in artifacts/delivery-result.json", flush=True)


if __name__ == "__main__":
    main()
