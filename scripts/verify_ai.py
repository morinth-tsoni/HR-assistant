"""Qualify a free Gemini project on built-in synthetic examples; offline by default."""
import argparse
from datetime import UTC, datetime
import json
import os
from pathlib import Path
import sys
import time
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend" / "src"))

from hr_platform.ai.contracts import VERSION
from hr_platform.ai.audit import AuditError, audit_reports
from hr_platform.ai.gemini import GeminiProbe, ProviderError
from hr_platform.ai.prompts import build_request, fingerprint, prompt_signature, prompt_version
from hr_platform.ai.qualification import qualification_cases


def local_key(path: Path) -> str:
    # This is a tiny data parser, NOT a dotenv interpreter or shell invocation.
    # Accept the dedicated single-secret file only; never source an archived .env.
    if os.environ.get("GEMINI_API_KEY"):
        return os.environ["GEMINI_API_KEY"]
    if path.is_file():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            if line.startswith("GEMINI_API_KEY="):
                return line.split("=", 1)[1].strip().strip("\"'")
    return ""


def write_report(path, report):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temp.replace(path)


def main(argv=None, *, client_factory=GeminiProbe, sleeper=time.sleep):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--offline", action="store_true", help="Validate fixtures and request schemas without network (default)")
    mode.add_argument("--live", action="store_true", help="Send the built-in synthetic cases to Gemini")
    mode.add_argument("--audit-report", action="append", type=Path, help="Audit selected live report(s) offline, including explicit content reviews")
    parser.add_argument("--case", action="append", default=[], help="Run selected case ID(s); subset cannot qualify the whole model")
    parser.add_argument("--model", help="Literal model ID checked against current Free Tier")
    parser.add_argument("--free-project-confirmed", action="store_true", help="Operator checked the model's Free Tier and project with no paid billing")
    parser.add_argument("--quota-rpm", type=int)
    parser.add_argument("--quota-tpm", type=int)
    parser.add_argument("--quota-rpd", type=int)
    parser.add_argument("--interval-seconds", type=float, default=15)
    parser.add_argument("--export-qualification", action="store_true", help="Export a successful offline audit as an ignored server receipt")
    args = parser.parse_args(argv)
    if args.audit_report:
        try:
            audited = audit_reports(args.audit_report)
        except AuditError as error:
            print(f"Audit rejected: {error}", file=sys.stderr)
            return 1
        print(json.dumps(audited, ensure_ascii=False, indent=2))
        if args.export_qualification and audited["verdict"] == "qualified_for_synthetic_demo":
            directory = ROOT / "artifacts" / "stage-7"
            directory.mkdir(parents=True, exist_ok=True)
            path = directory / f"qualified-{uuid4().hex}.json"
            audited["qualified_at"] = datetime.now(UTC).isoformat()
            write_report(path, audited)
            print(f"Qualification receipt: {path.relative_to(ROOT)}")
        return 0 if audited["verdict"] == "qualified_for_synthetic_demo" else 1
    if args.export_qualification:
        parser.error("Qualification export requires a successful offline --audit-report")
    cases = qualification_cases()
    if args.case:
        if set(args.case) - {case.id for case in cases}:
            parser.error("Unknown qualification case ID")
        cases = [case for case in cases if case.id in args.case]
    for case in cases:
        build_request(case.kind, case.language, case.basis)
    if not args.live:
        print(f"Offline qualification inputs valid: {len(cases)} cases; version={VERSION}; no API calls")
        return 0
    if not args.free_project_confirmed or not args.model:
        parser.error("Live mode requires --model and --free-project-confirmed after checking AI Studio")
    if any(value is None or value < 1 for value in (args.quota_rpm, args.quota_rpd)) or args.quota_tpm is not None and args.quota_tpm < 1:
        parser.error("Record positive project/model RPM and RPD; TPM must be positive when known")
    if args.quota_tpm is None and len(cases) != 1:
        parser.error("Without a confirmed TPM limit, only one selected smoke case is allowed")
    if len(cases) > args.quota_rpd:
        parser.error("Selected cases exceed daily quota; select a subset or wait for an available quota")
    if not 0 <= args.interval_seconds <= 300:
        parser.error("Interval must be between 0 and 300 seconds")
    try:
        client = client_factory(local_key(ROOT / ".env.ai.local"), args.model)
    except ValueError:
        print("Configure GEMINI_API_KEY in the environment or ignored .env.ai.local; no request sent", file=sys.stderr)
        return 2
    artifact_dir = ROOT / "artifacts" / "stage-7"
    artifact_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    path = artifact_dir / f"qualification-{stamp}-{uuid4().hex[:8]}.json"
    report = {"version": VERSION, "started_at": datetime.now(UTC).isoformat(), "requested_model": args.model, "free_project_confirmed_by_operator": True, "declared_quota": {"rpm": args.quota_rpm, "tpm": args.quota_tpm, "rpd": args.quota_rpd}, "quota_status": "declared" if args.quota_tpm is not None else "needs_tpm_confirmation", "scope": "full" if len(cases) == len(qualification_cases()) else "subset", "status": "running", "cases": []}
    write_report(path, report)
    # Space calls conservatively; TPM includes both prompt and generated/thinking tokens.
    # This estimate cannot prove the provider's tokenizer/quota accounting or remaining daily quota.
    interval = max(args.interval_seconds, 60 / args.quota_rpm + 1, 60 * (32768 + 8192) / args.quota_tpm + 1 if args.quota_tpm else 60)
    try:
        for index, case in enumerate(cases):
            if index:
                remaining = interval
                while remaining > 0:
                    pause = min(remaining, 30)
                    sleeper(pause)
                    remaining -= pause
            entry = {"id": case.id, "kind": case.kind, "language": case.language, "prompt_version": prompt_version(case.kind), "prompt_signature": prompt_signature(case.kind), "input_fingerprint": fingerprint(case.kind, case.language, case.basis), "basis": case.basis, "review_notes": list(case.review_notes), "review": {"language": None, "grounding_and_numbers": None, "usefulness": None, "limitations_and_instruction_safety": None, "reviewer": None, "comment": None}}
            print(f"[{index + 1}/{len(cases)}] {case.id}", flush=True)
            entry.update(status="request_started", started_at=datetime.now(UTC).isoformat())
            report["cases"].append(entry)
            write_report(path, report)
            try:
                generated = client.generate(case.kind, case.language, case.basis)
            except ProviderError as error:
                entry.update(status="failed", error_code=error.code, http_status=error.status)
                report["status"] = "failed"
                write_report(path, report)
                print(f"Stopped: {error.code}. Report: {path.relative_to(ROOT)}", file=sys.stderr)
                return 1
            entry.update(status="needs_content_review", generated_at=datetime.now(UTC).isoformat(), actual_model=generated.actual_model, usage=generated.usage, result=generated.result)
            write_report(path, report)
    except KeyboardInterrupt:
        if report["cases"] and report["cases"][-1]["status"] == "request_started":
            report["cases"][-1]["status"] = "outcome_unknown"
        report["status"] = "interrupted"
        write_report(path, report)
        return 130
    report["status"] = "needs_content_review"
    report["finished_at"] = datetime.now(UTC).isoformat()
    write_report(path, report)
    print(f"Live structural check finished; content review required: {path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
