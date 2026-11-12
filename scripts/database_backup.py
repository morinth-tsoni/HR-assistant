"""Binary-safe PostgreSQL backup and restore into a NEW database only.

Uses the PostgreSQL tools inside a named Compose project's db container.
Never passes passwords as arguments or reads the prototype's database/.env.
"""

import argparse
from datetime import UTC, datetime
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import uuid


ROOT = Path(__file__).resolve().parents[1]


def capture(command: list[str], **kwargs) -> str:
    result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **kwargs)
    if result.returncode:
        raise RuntimeError(result.stderr.decode("utf-8", errors="replace").strip() or "PostgreSQL operation failed")
    return result.stdout.decode("utf-8").strip()


def db_container(compose_file: str, project: str, env_file: str) -> str:
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]+", project):
        raise ValueError("Provide the explicit Compose project name")
    ids = capture(["docker", "compose", "--env-file", str(ROOT / env_file), "-f", str(ROOT / compose_file), "-p", project, "ps", "-q", "db"], cwd=ROOT).splitlines()
    if len(ids) != 1:
        raise RuntimeError("Expected exactly one running db container in the selected project")
    return ids[0]


def sql(container: str, query: str, database: str | None = None) -> str:
    # All dynamic SQL identifiers below pass the strict database-name validator.
    script = 'exec psql -X -U "$POSTGRES_USER" -d "${1:-$POSTGRES_DB}" -v ON_ERROR_STOP=1 -At -c "$2"'
    return capture(["docker", "exec", container, "sh", "-c", script, "sh", database or "", query])


def metadata(container: str, database: str | None = None) -> dict:
    value = json.loads(sql(container, "SELECT json_build_object('database', current_database(), 'data_mode', (SELECT data_mode FROM instance_settings WHERE id=1), 'revision', (SELECT version_num FROM alembic_version), 'server_major', current_setting('server_version_num')::int / 10000)", database))
    if value["data_mode"] not in {"standard", "demo"} or not value["revision"]:
        raise ValueError("The database lacks a valid application mode or migration marker")
    return value


def sha256(path: Path) -> str:
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


def backup(container: str, output: Path, database: str | None = None) -> dict:
    output = output.resolve()
    manifest_path = output.with_suffix(output.suffix + ".json")
    if output.exists() or manifest_path.exists():
        raise FileExistsError("Choose a new backup path; existing files are never overwritten")
    if database and not re.fullmatch(r"[a-z][a-z0-9_]{0,62}", database):
        raise ValueError("Provide a lowercase database name (letters, digits, underscores)")
    source = metadata(container, database)
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_name(output.name + ".partial-" + uuid.uuid4().hex)
    try:
        with temporary.open("xb") as stream:
            result = subprocess.run(["docker", "exec", container, "sh", "-c", 'exec pg_dump -U "$POSTGRES_USER" -d "${1:-$POSTGRES_DB}" --format=custom --no-owner --no-acl', "sh", database or ""], stdout=stream, stderr=subprocess.PIPE)
        if result.returncode:
            raise RuntimeError(result.stderr.decode("utf-8", errors="replace"))
        with temporary.open("rb") as stream:
            capture(["docker", "exec", "-i", container, "pg_restore", "--list"], stdin=stream)
        manifest = {"format_version": 1, "created_at": datetime.now(UTC).isoformat(), "sha256": sha256(temporary), **source}
        # Both paths were checked above; exclusive creation avoids accidental replacement.
        with manifest_path.open("x", encoding="utf-8") as stream:
            json.dump(manifest, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        # Same-directory hard link is atomic and refuses replacement on Windows/Linux.
        os.link(temporary, output)
        return manifest
    finally:
        if temporary.exists():
            temporary.unlink()


def verified_manifest(archive: Path, expected_mode: str) -> dict:
    manifest = json.loads(archive.with_suffix(archive.suffix + ".json").read_text(encoding="utf-8"))
    if manifest.get("format_version") != 1 or manifest.get("data_mode") != expected_mode:
        raise ValueError("Backup format or data mode differs from the explicitly expected mode")
    if manifest.get("sha256") != sha256(archive):
        raise ValueError("Backup checksum mismatch; nothing was restored")
    return manifest


def restore(container: str, archive: Path, target: str, expected_mode: str) -> dict:
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,62}", target):
        raise ValueError("Target must be a new lowercase PostgreSQL database name (letters, digits, underscores)")
    manifest = verified_manifest(archive.resolve(), expected_mode)
    # Compare server major version before creating anything.
    major = int(sql(container, "SELECT current_setting('server_version_num')::int / 10000", "postgres"))
    if major != manifest["server_major"]:
        raise ValueError("Restore requires the same PostgreSQL major version as the backup")
    if sql(container, f"SELECT 1 FROM pg_database WHERE datname='{target}'", "postgres"):
        raise ValueError("Target database already exists; in-place restore is prohibited")
    capture(["docker", "exec", container, "sh", "-c", 'exec createdb -U "$POSTGRES_USER" --maintenance-db=postgres "$1"', "sh", target])
    with archive.open("rb") as stream:
        capture(["docker", "exec", "-i", container, "sh", "-c", 'exec pg_restore -U "$POSTGRES_USER" --dbname="$1" --no-owner --no-acl --exit-on-error --single-transaction', "sh", target], stdin=stream)
    restored = metadata(container, target)
    if restored["data_mode"] != expected_mode or restored["revision"] != manifest["revision"]:
        raise RuntimeError("Restored database markers differ; do not start an application against it")
    sql(container, "UPDATE hr_sessions SET revoked_at=CURRENT_TIMESTAMP WHERE revoked_at IS NULL", target)
    return restored


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True)
    parser.add_argument("--compose-file", default="compose.yaml")
    parser.add_argument("--env-file", default=".env.example")
    commands = parser.add_subparsers(dest="operation", required=True)
    save = commands.add_parser("backup")
    save.add_argument("--output", required=True, type=Path)
    save.add_argument("--database", help="Explicit source name, required after switching the app to a restored database")
    load = commands.add_parser("restore")
    load.add_argument("--archive", required=True, type=Path)
    load.add_argument("--target-database", required=True)
    load.add_argument("--expected-mode", required=True, choices=["standard", "demo"])
    args = parser.parse_args()
    try:
        container = db_container(args.compose_file, args.project, args.env_file)
        if args.operation == "backup":
            backup(container, args.output, args.database)
            print(f"Backup and checksum manifest created: {args.output.resolve()}")
        else:
            restored = restore(container, args.archive, args.target_database, args.expected_mode)
            print(f"Restored into new database {restored['database']}; mode/revision verified and sessions revoked")
    except (RuntimeError, ValueError, OSError, KeyError) as error:
        raise SystemExit(str(error)) from None


if __name__ == "__main__":
    main()
