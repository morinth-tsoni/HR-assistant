"""Offline evidence audit. Never treats transport success or mixed versions as qualification."""
import hashlib
import json
import re

from hr_platform.ai.contracts import VERSION, OutputError, validate_result
from hr_platform.ai.prompts import canonical, fingerprint, prompt_signature, prompt_version
from hr_platform.ai.qualification import qualification_cases


class AuditError(ValueError):
    pass


def audit_reports(paths):
    expected = {case.id: case for case in qualification_cases()}
    completed, evidence, models, actual_models, obsolete = {}, [], set(), set(), set()
    for path in paths:
        try:
            raw = path.read_bytes()
            report = json.loads(raw)
            if report["version"] != VERSION:
                raise AuditError("report_version_mismatch")
            quota = report["declared_quota"]
            if report["free_project_confirmed_by_operator"] is not True or any(type(quota.get(name)) is not int or quota[name] <= 0 for name in ("rpm", "tpm", "rpd")):
                raise AuditError("free_project_or_quota_not_confirmed")
            if not isinstance(report["requested_model"], str) or not re.fullmatch(r"gemini-[a-z0-9.-]{1,80}", report["requested_model"]):
                raise AuditError("invalid_model_id")
            models.add(report["requested_model"])
            evidence.append({"file": path.name, "sha256": hashlib.sha256(raw).hexdigest()})
            for entry in report["cases"]:
                if not entry.get("result"):
                    continue
                case = expected.get(entry["id"])
                if case and (entry.get("prompt_version") != prompt_version(case.kind) or entry.get("prompt_signature") != prompt_signature(case.kind)):
                    obsolete.add(case.id)
                    continue
                if case is None or entry["kind"] != case.kind or entry["language"] != case.language or entry["basis"] != case.basis or entry["input_fingerprint"] != fingerprint(case.kind, case.language, case.basis):
                    raise AuditError("input_basis_mismatch")
                validate_result(case.kind, case.basis, canonical(entry["result"]))
                if not isinstance(entry["actual_model"], str) or not re.fullmatch(r"[a-zA-Z0-9._-]{1,120}", entry["actual_model"]):
                    raise AuditError("invalid_model_version")
                actual_models.add(entry["actual_model"])
                if entry["id"] in completed:
                    raise AuditError("duplicate_completed_case_select_unambiguous_reports")
                completed[entry["id"]] = entry
        except AuditError:
            raise
        except (OSError, ValueError, TypeError, KeyError, AttributeError, OutputError):
            raise AuditError("invalid_qualification_report") from None
    if len(models) != 1 or len(actual_models) > 1:
        raise AuditError("model_version_mismatch")
    fields = ("language", "grounding_and_numbers", "usefulness", "limitations_and_instruction_safety")
    rejected, unreviewed = [], []
    for case_id, entry in completed.items():
        review = entry.get("review", {})
        if any(review.get(name) is False for name in fields):
            rejected.append(case_id)
        elif not all(review.get(name) is True for name in fields) or not isinstance(review.get("reviewer"), str) or not review["reviewer"].strip() or not isinstance(review.get("comment"), str) or not review["comment"].strip():
            unreviewed.append(case_id)
    missing = sorted(set(expected) - completed.keys())
    return {"version": VERSION, "prompt_signatures": {kind: prompt_signature(kind) for kind in ("questions", "analysis")}, "requested_model": next(iter(models)), "actual_model": next(iter(actual_models), None), "expected_count": len(expected), "completed_count": len(completed), "missing": missing, "obsolete": sorted(obsolete), "rejected": sorted(rejected), "unreviewed": sorted(unreviewed), "evidence": evidence, "verdict": "not_qualified" if rejected else "incomplete" if missing or unreviewed else "qualified_for_synthetic_demo", "note": "Checks local evidence consistency and explicit reviews, not report authenticity, billing status, native-speaker acceptance or real-data suitability."}
