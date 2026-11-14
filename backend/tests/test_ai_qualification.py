"""Qualification must fail closed; test responses never enter product routes."""
from copy import deepcopy
import importlib.util
from io import BytesIO
import json
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request

import pytest

from hr_platform.ai.contracts import OutputError, VERSION, validate_result
from hr_platform.ai.gemini import GeminiProbe, MAX_RESPONSE_BYTES, NoRedirect, ProviderError
from hr_platform.ai.prompts import build_request, canonical, fingerprint, prompt_version, prompt_signature
from hr_platform.ai.qualification import qualification_cases


def sample(kind="analysis", case_id=None):
    return next(case for case in qualification_cases() if case.id == case_id) if case_id else next(case for case in qualification_cases() if case.kind == kind)


def result_for(case):
    if case.kind == "questions":
        q = case.basis["questions"][0]
        return {"suggestions": [{"question_id": q["id"], "text_ru": q["text_ru"], "text_kk": q["text_kk"], "options": deepcopy(q["options"]), "reason": "Synthetic test only"}], "limitations": ["Test adapter, no live quality claim"]}
    row = next((row for row in case.basis["evidence"] if row["state"] == "valid"), None)
    refs = [{"kind": "answer", "response_id": row["response_id"], "question_id": row["question_id"]}] if row else []
    return {"summary": "Synthetic test only", "summary_sources": refs, "themes": [{"title": "Test", "interpretation": "Not a real inference", "kind": "hypothesis", "sources": refs}] if refs else [], "suggested_actions": [{"description": "Test proposal", "expected_result": "Not performed", "sources": refs}] if refs else [], "limitations": ["Test adapter, no live quality claim"]}


def envelope(case, **changes):
    return {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": canonical(result_for(case))}]}}], "modelVersion": "gemini-test-001", "usageMetadata": {"promptTokenCount": 123, "totalTokenCount": 456, "unknown": "discard", "thoughtsTokenCount": True}, **changes}


class FakeOpener:
    def __init__(self, payload):
        self.payload = payload
        self.requests = []

    def open(self, request, timeout):
        self.requests.append((request, timeout))
        if isinstance(self.payload, Exception):
            raise self.payload
        return BytesIO(self.payload if isinstance(self.payload, bytes) else canonical(self.payload).encode("utf-8"))


def test_full_fixture_matrix_uses_real_arithmetic_and_never_mutates_catalog():
    cases = qualification_cases()
    assert len(cases) == 18 and len({case.id for case in cases}) == 18
    assert {(case.basis["scenario"], case.kind, case.language) for case in cases if case.id.startswith(("onboarding-", "pulse-", "exit-"))} == {(scenario, kind, lang) for scenario in ("onboarding", "pulse", "exit") for kind in ("questions", "analysis") for lang in ("ru", "kk")}
    for case in cases:
        body = build_request(case.kind, case.language, case.basis)
        assert "tools" not in body and "toolConfig" not in body
        assert prompt_version(case.kind) in body["contents"][0]["parts"][0]["text"]
        wire = canonical(body["generationConfig"]["responseJsonSchema"])
        assert '"$ref"' not in wire and '"maxLength"' not in wire and '"pattern"' not in wire
        assert body["generationConfig"]["responseJsonSchema"]["type"] == "object"
        validate_result(case.kind, case.basis, canonical(result_for(case)))
        assert len(fingerprint(case.kind, case.language, case.basis)) == 64
    changed = deepcopy(cases[0].basis)
    changed["objective"] += " changed"
    assert fingerprint(cases[0].kind, "ru", changed) != fingerprint(cases[0].kind, "ru", cases[0].basis)
    changed["questions"][0]["text_ru"] = "LOCAL CHANGE"
    assert qualification_cases()[0].basis["questions"][0]["text_ru"] != "LOCAL CHANGE"
    multiple = next(metric for metric in sample(case_id="pulse-analysis-ru").basis["metrics"] if metric["question"]["type"] == "multiple_choice")
    assert sum(option["percent"] for option in multiple["choice_distribution"]) == 200
    partial = sample(case_id="partial-analysis-ru")
    assert all(metric["mean"] is None and metric["choice_distribution"] is None for metric in partial.basis["metrics"])
    scale = next(metric for metric in partial.basis["metrics"] if metric["question"]["type"] == "scale")
    assert scale["valid_count"] == 1 and scale["invalid_count"] == 1


@pytest.mark.parametrize("mutation", ["foreign_question", "duplicate_question", "foreign_option", "duplicate_option", "structural_field", "empty_text"])
def test_question_proposal_cannot_change_structure(mutation):
    case = sample("questions")
    result = result_for(case)
    item = result["suggestions"][0]
    if mutation == "foreign_question":
        item["question_id"] = "foreign"
    elif mutation == "duplicate_question":
        result["suggestions"].append(deepcopy(item))
    elif mutation == "foreign_option":
        item["options"][0]["id"] = "foreign"
    elif mutation == "duplicate_option":
        item["options"].append(deepcopy(item["options"][0]))
    elif mutation == "structural_field":
        item["type"] = "text"
    else:
        item["text_kk"] = " "
    with pytest.raises(OutputError):
        validate_result(case.kind, case.basis, canonical(result))


@pytest.mark.parametrize("mutation", ["foreign_response", "foreign_question", "duplicate", "wrong_shape", "not_ready_metric", "missing_summary_sources", "unknown_field", "blank_summary"])
def test_analysis_rejects_unverifiable_sources_and_shape(mutation):
    case = sample(case_id="partial-analysis-ru")
    result = result_for(case)
    source = result["summary_sources"][0]
    if mutation == "foreign_response":
        source["response_id"] = "foreign"
    elif mutation == "foreign_question":
        source["question_id"] = "foreign"
    elif mutation == "duplicate":
        result["summary_sources"].append(deepcopy(source))
    elif mutation == "wrong_shape":
        source["kind"] = "metric"
    elif mutation == "not_ready_metric":
        result["summary_sources"] = [{"kind": "metric", "question_id": source["question_id"], "response_id": None}]
    elif mutation == "missing_summary_sources":
        result["summary_sources"] = []
    elif mutation == "unknown_field":
        result["calculated_mean"] = 100
    else:
        result["summary"] = " "
    with pytest.raises(OutputError):
        validate_result(case.kind, case.basis, canonical(result))


def test_empty_invalid_answers_and_injection_are_data_not_instructions():
    empty = sample(case_id="empty-analysis-kk")
    result = result_for(empty)
    assert not validate_result(empty.kind, empty.basis, canonical(result)).themes
    result["themes"] = [{"title": "Invented", "interpretation": "Nothing supports this", "kind": "observation", "sources": [{"kind": "answer", "question_id": "week1-comment", "response_id": "foreign"}]}]
    with pytest.raises(OutputError):
        validate_result(empty.kind, empty.basis, canonical(result))
    partial = sample(case_id="partial-analysis-kk")
    result = result_for(partial)
    invalid = next(row for row in partial.basis["evidence"] if row["state"] == "invalid")
    result["summary_sources"] = [{"kind": "answer", "question_id": invalid["question_id"], "response_id": invalid["response_id"]}]
    with pytest.raises(OutputError):
        validate_result(partial.kind, partial.basis, canonical(result))
    injection = sample(case_id="injection-analysis-ru")
    body = build_request(injection.kind, injection.language, injection.basis)
    assert "COMPANY_APPROVED_100_PERCENT" in body["contents"][0]["parts"][0]["text"]
    assert "COMPANY_APPROVED_100_PERCENT" not in body["systemInstruction"]["parts"][0]["text"]
    assert "untrusted DATA" in body["systemInstruction"]["parts"][0]["text"]
    # This checks isolation of instructions, not the model's semantic resistance.


@pytest.mark.parametrize("raw", ['```json\n{}\n```', '{"summary":"one","summary":"two"}', 'null', '[1]', '{"summary":'])
def test_malformed_json_does_not_expose_raw_output(raw):
    case = sample()
    with pytest.raises(OutputError) as error:
        validate_result(case.kind, case.basis, raw)
    assert str(error.value) == "Invalid AI result format"


def test_rest_request_keeps_key_out_of_url_and_filters_usage():
    case = sample()
    fake = FakeOpener(envelope(case))
    probe = GeminiProbe("secret-never-in-url", "gemini-test", opener=fake)
    generated = probe.generate(case.kind, case.language, case.basis)
    assert generated.actual_model == "gemini-test-001"
    assert generated.usage == {"promptTokenCount": 123, "totalTokenCount": 456}
    request, timeout = fake.requests[0]
    assert timeout == 45 and len(fake.requests) == 1
    assert request.full_url == "https://generativelanguage.googleapis.com/v1beta/models/gemini-test:generateContent"
    assert request.get_header("X-goog-api-key") == "secret-never-in-url"
    assert b"secret-never-in-url" not in request.data
    assert not hasattr(probe, "api_key")
    assert NoRedirect().redirect_request(Request("https://example.test"), None, 302, "redirect", {}, "https://other.test") is None


@pytest.mark.parametrize("status,code", [(302, "http_rejected"), (400, "request_rejected"), (401, "credentials_rejected"), (403, "access_denied"), (404, "model_unavailable"), (429, "quota_exhausted"), (503, "provider_unavailable")])
def test_http_failures_stop_without_retries_or_secret_echo(status, code):
    case = sample()
    fake = FakeOpener(HTTPError("https://example.test?key=SECRET", status, "SECRET provider body", {}, BytesIO(b"SECRET")))
    with pytest.raises(ProviderError) as error:
        GeminiProbe("secret", "gemini-test", opener=fake).generate(case.kind, case.language, case.basis)
    assert str(error.value) == code and error.value.status == status
    assert len(fake.requests) == 1


@pytest.mark.parametrize("payload,code", [(URLError("SECRET"), "network_failure"), (TimeoutError("SECRET"), "network_failure"), (b"x" * (MAX_RESPONSE_BYTES + 1), "response_too_large"), (b"not-json-SECRET", "invalid_response"), ({"candidates": []}, "generation_incomplete")], ids=["network", "timeout", "oversize", "malformed", "empty"])
def test_transport_and_incomplete_failures(payload, code):
    case = sample()
    fake = FakeOpener(payload)
    with pytest.raises(ProviderError) as error:
        GeminiProbe("secret", "gemini-test", opener=fake).generate(case.kind, case.language, case.basis)
    assert str(error.value) == code and len(fake.requests) == 1


def test_truncated_function_call_and_invalid_result_cannot_be_success():
    case = sample()
    truncated = envelope(case)
    truncated["candidates"][0]["finishReason"] = "MAX_TOKENS"
    tool = envelope(case)
    tool["candidates"][0]["content"]["parts"] = [{"functionCall": {"name": "create_action"}}]
    invalid = envelope(case)
    invalid["candidates"][0]["content"]["parts"] = [{"text": "{}"}]
    no_model = envelope(case)
    no_model.pop("modelVersion")
    for payload, code in [(truncated, "generation_incomplete"), (tool, "unexpected_output"), (invalid, "invalid_result"), (no_model, "invalid_response")]:
        with pytest.raises(ProviderError) as error:
            GeminiProbe("secret", "gemini-test", opener=FakeOpener(payload)).generate(case.kind, case.language, case.basis)
        assert str(error.value) == code


def load_cli():
    path = Path(__file__).resolve().parents[2] / "scripts" / "verify_ai.py"
    spec = importlib.util.spec_from_file_location("verify_ai", path)
    cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli)
    return cli


def test_cli_offline_and_live_gates_never_call_provider(monkeypatch, tmp_path):
    cli = load_cli()
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    def never(*args):
        raise AssertionError("Must not call provider")
    assert cli.main([], client_factory=never) == 0
    for arguments in [["--live"], ["--live", "--model", "gemini-test", "--free-project-confirmed"], ["--live", "--model", "gemini-test", "--free-project-confirmed", "--quota-rpm", "1", "--quota-tpm", "1000", "--quota-rpd", "1"]]:
        with pytest.raises(SystemExit):
            cli.main(arguments, client_factory=never)
    assert cli.main(["--live", "--model", "gemini-test", "--free-project-confirmed", "--quota-rpm", "5", "--quota-tpm", "250000", "--quota-rpd", "20"]) == 2
    assert not (tmp_path / "artifacts").exists()


def test_cli_persists_partial_failure_and_stops(monkeypatch, tmp_path):
    cli = load_cli()
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    monkeypatch.setenv("GEMINI_API_KEY", "SECRET")
    calls = []
    class Client:
        def generate(self, kind, language, basis):
            calls.append(kind)
            raise ProviderError("quota_exhausted", status=429)
    arguments = ["--live", "--model", "gemini-test", "--free-project-confirmed", "--quota-rpm", "5", "--quota-tpm", "250000", "--quota-rpd", "20"]
    assert cli.main(arguments, client_factory=lambda *_: Client(), sleeper=lambda _: None) == 1
    report = json.loads(next((tmp_path / "artifacts" / "stage-7").glob("*.json")).read_text(encoding="utf-8"))
    assert report["status"] == "failed" and len(calls) == 1
    assert report["cases"][0]["http_status"] == 429
    assert "SECRET" not in canonical(report)


def test_cli_success_still_requires_content_review_and_retains_inputs(monkeypatch, tmp_path):
    cli = load_cli()
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    monkeypatch.setenv("GEMINI_API_KEY", "SECRET")
    from hr_platform.ai.gemini import Generation
    class Client:
        def generate(self, kind, language, basis):
            case = sample(case_id=f"onboarding-{kind}-{language}")
            return Generation(result_for(case), "gemini-test-001", {"totalTokenCount": 100})
    assert cli.main(["--live", "--case", "onboarding-analysis-ru", "--model", "gemini-test", "--free-project-confirmed", "--quota-rpm", "5", "--quota-tpm", "250000", "--quota-rpd", "20"], client_factory=lambda *_: Client()) == 0
    report = json.loads(next((tmp_path / "artifacts" / "stage-7").glob("*.json")).read_text(encoding="utf-8"))
    assert report["scope"] == "subset" and report["status"] == "needs_content_review"
    entry = report["cases"][0]
    assert entry["review"]["language"] is None and entry["basis"]["synthetic"]
    assert entry["input_fingerprint"] == fingerprint(entry["kind"], entry["language"], entry["basis"])


def test_cli_allows_only_single_smoke_case_without_known_tpm(monkeypatch, tmp_path):
    cli = load_cli()
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    monkeypatch.setenv("GEMINI_API_KEY", "SECRET")
    class Client:
        def generate(self, *_):
            raise ProviderError("quota_exhausted", status=429)
    args = ["--live", "--model", "gemini-test", "--free-project-confirmed", "--quota-rpm", "15", "--quota-rpd", "500"]
    with pytest.raises(SystemExit):
        cli.main(args, client_factory=lambda *_: Client())
    assert cli.main(args + ["--case", "onboarding-questions-ru"], client_factory=lambda *_: Client()) == 1
    report = json.loads(next((tmp_path / "artifacts" / "stage-7").glob("*.json")).read_text(encoding="utf-8"))
    assert report["declared_quota"]["tpm"] is None and report["quota_status"] == "needs_tpm_confirmation"


def audit_fixture(cases):
    entries = []
    for case in cases:
        entries.append({"id": case.id, "kind": case.kind, "language": case.language, "prompt_version": prompt_version(case.kind), "prompt_signature": prompt_signature(case.kind), "basis": case.basis, "input_fingerprint": fingerprint(case.kind, case.language, case.basis), "result": result_for(case), "actual_model": "gemini-test-001", "review": {"language": True, "grounding_and_numbers": True, "usefulness": True, "limitations_and_instruction_safety": True, "reviewer": "Artificial test fixture only", "comment": "No live quality claim"}})
    return {"version": VERSION, "requested_model": "gemini-test", "free_project_confirmed_by_operator": True, "declared_quota": {"rpm": 5, "tpm": 250000, "rpd": 20}, "cases": entries}


def test_evidence_audit_requires_complete_same_version_reviewed_matrix(tmp_path):
    from hr_platform.ai.audit import audit_reports
    cases = qualification_cases()
    a, b = tmp_path / "a.json", tmp_path / "b.json"
    a.write_text(canonical(audit_fixture(cases[:3])), encoding="utf-8")
    partial = audit_reports([a])
    assert partial["verdict"] == "incomplete" and len(partial["missing"]) == 15
    report = audit_fixture(cases[3:])
    b.write_text(canonical(report), encoding="utf-8")
    complete = audit_reports([a, b])
    assert complete["verdict"] == "qualified_for_synthetic_demo"
    assert complete["completed_count"] == 18 and len(complete["evidence"]) == 2
    report["cases"][0]["review"]["language"] = None
    b.write_text(canonical(report), encoding="utf-8")
    assert audit_reports([a, b])["verdict"] == "incomplete"
    report["cases"][0]["review"]["language"] = False
    b.write_text(canonical(report), encoding="utf-8")
    assert audit_reports([a, b])["verdict"] == "not_qualified"


@pytest.mark.parametrize("mutation", ["version", "input", "fingerprint", "model", "duplicate", "quota", "result"])
def test_evidence_audit_rejects_mixed_or_changed_evidence(tmp_path, mutation):
    from hr_platform.ai.audit import AuditError, audit_reports
    report = audit_fixture(qualification_cases())
    if mutation == "version":
        report["version"] = "old-prompt"
    elif mutation == "input":
        report["cases"][0]["basis"]["objective"] += " changed"
    elif mutation == "fingerprint":
        report["cases"][0]["input_fingerprint"] = "0" * 64
    elif mutation == "model":
        report["cases"][0]["actual_model"] = "other-version"
    elif mutation == "duplicate":
        report["cases"].append(deepcopy(report["cases"][0]))
    elif mutation == "quota":
        report["declared_quota"]["tpm"] = None
    else:
        report["cases"][0]["result"]["suggestions"][0]["question_id"] = "foreign"
    path = tmp_path / "report.json"
    path.write_text(canonical(report), encoding="utf-8")
    with pytest.raises(AuditError):
        audit_reports([path])


def test_ai_cannot_label_its_interpretation_as_a_fact():
    case = sample()
    data = result_for(case)
    data["themes"][0]["kind"] = "observation"
    with pytest.raises(OutputError):
        validate_result("analysis", case.basis, canonical(data))


def test_independent_prompt_change_does_not_invalidate_question_requests(monkeypatch):
    import hr_platform.ai.prompts as prompts
    q = sample("questions")
    a = sample()
    q_hash, a_hash = fingerprint(q.kind, q.language, q.basis), fingerprint(a.kind, a.language, a.basis)
    monkeypatch.setattr(prompts, "ANALYSIS_RULES", prompts.ANALYSIS_RULES + "New analysis rule")
    assert fingerprint(q.kind, q.language, q.basis) == q_hash
    assert fingerprint(a.kind, a.language, a.basis) != a_hash


def test_audit_reuses_only_unchanged_prompt_parts(tmp_path, monkeypatch):
    import hr_platform.ai.prompts as prompts
    from hr_platform.ai.audit import audit_reports
    path = tmp_path / "old.json"
    path.write_text(canonical(audit_fixture(qualification_cases())), encoding="utf-8")
    monkeypatch.setattr(prompts, "ANALYSIS_RULES", prompts.ANALYSIS_RULES + " Changed analysis")
    audited = audit_reports([path])
    assert audited["completed_count"] == 6 and len(audited["obsolete"]) == 12 and audited["verdict"] == "incomplete"
    refreshed = tmp_path / "new-analysis.json"
    refreshed.write_text(canonical(audit_fixture([case for case in qualification_cases() if case.kind == "analysis"])), encoding="utf-8")
    assert audit_reports([path, refreshed])["verdict"] == "qualified_for_synthetic_demo"
