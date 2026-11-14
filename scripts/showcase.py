"""Manage the separate local fictional company without inheriting customer/AI configuration."""
import argparse
import os
from pathlib import Path
import subprocess

ROOT=Path(__file__).resolve().parents[1]
PROJECT="hr-showcase"


def clean_environment(source):
    result=dict(source)
    for key in list(result):
        if key.startswith(("AI_","POSTGRES_")) or key in {"DATABASE_URL","DEMO_DATABASE_URL","DEMO_API_PORT","DEMO_WEB_PORT","API_PORT","WEB_PORT","WEB_ORIGIN","APP_ENV","APP_DATA_MODE","SESSION_SECRET","GEMINI_API_KEY","GOOGLE_API_KEY","COMPOSE_FILE","COMPOSE_PROJECT_NAME","COMPOSE_ENV_FILES","COMPOSE_PROFILES"}:
            result.pop(key)
    return result


def command(action,*,email=None,owner_email=None,acknowledged=False,as_of=None):
    base=["docker","compose","--env-file",str(ROOT/".env.showcase.example"),"-f",str(ROOT/"compose.demo.yaml"),"-p",PROJECT]
    if action=="start":return base+["up","-d","--build","--wait","--wait-timeout","90"]
    if action=="stop":return base+["down"]  # Preserve the named database volume.
    if action=="status":return base+["ps"]
    if action=="create-admin" and email:
        return base+["exec","api","python","-m","hr_platform.auth.cli","create-hr","--admin","--email",email]
    if action=="install" and owner_email and acknowledged:
        return base+["exec","-T","api","python","-m","hr_platform.demo.cli","--owner-email",owner_email,"--acknowledge-synthetic"]+(["--as-of",as_of] if as_of else [])
    raise ValueError("Provide --email for create-admin, or --owner-email and --acknowledge-synthetic for install")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=["start","stop","status","create-admin","install"])
    parser.add_argument("--email")
    parser.add_argument("--owner-email")
    parser.add_argument("--acknowledge-synthetic",action="store_true")
    parser.add_argument("--as-of")
    args=parser.parse_args()
    try:argv=command(args.action,email=args.email,owner_email=args.owner_email,acknowledged=args.acknowledge_synthetic,as_of=args.as_of)
    except ValueError as error:parser.error(str(error))
    raise SystemExit(subprocess.run(argv,cwd=ROOT,env=clean_environment(os.environ)).returncode)


if __name__=="__main__":
    main()
