"""Finite, injected CI provider for an owned disposable demo container only.

Sent over stdin by verify_delivery. There is no test-adapter environment switch
or endpoint in the product. This process never instantiates the live adapter.
"""
from datetime import UTC, datetime
import json
import os
from pathlib import Path
import time

from hr_platform.ai.contracts import VERSION
from hr_platform.ai.gemini import Generation, ProviderError
from hr_platform.ai.prompts import prompt_signature
from hr_platform.ai.settings import get_ai_settings
from hr_platform.ai.worker import initialize_gate, run_once
from hr_platform.database import get_database_engine


class SyntheticCIProvider:
    def generate(self, kind, language, basis):
        if "CI_QUOTA_TEST" in basis.get("objective", ""):
            raise ProviderError("quota_exhausted", status=429)
        if kind == "questions":
            q = basis["questions"][0]
            result = {"suggestions": [{"question_id": q["id"], "text_ru": "ТЕСТ CI: уточнённая формулировка", "text_kk": "CI ТЕСТІ: нақтыланған тұжырым", "options": q["options"], "reason": "Искусственный ответ тестового адаптера, не реальная генерация"}], "limitations": ["CI-only synthetic adapter; no live quality claim"]}
        else:
            row = next(item for item in basis["evidence"] if item["state"] == "valid")
            refs = [{"kind": "answer", "question_id": row["question_id"], "response_id": row["response_id"]}]
            metric = next((item for item in basis["metrics"] if item["status"] == "ready"), None)
            if metric:
                refs.append({"kind": "metric", "question_id": metric["question"]["id"], "response_id": None})
            result = {"summary": "ТЕСТ CI: предложение сводки, не живая генерация", "summary_sources": refs, "themes": [{"title": "ТЕСТ CI: гипотеза", "interpretation": "Возможно, вымышленный процесс требует проверки HR. Это тестовый текст.", "kind": "hypothesis", "sources": refs}], "suggested_actions": [{"description": "ТЕСТ CI: проверить вымышленный процесс", "expected_result": "ТЕСТ CI: получить проверяемый результат", "sources": refs}], "limitations": ["Искусственный адаптер CI, реальные модель и качество не проверяются этим ответом"]}
        return Generation(result, "gemini-test-001", {"totalTokenCount": 10})


def main():
    if os.getenv("HR_AI_TEST_DISPOSABLE") != "1" or os.getenv("APP_DATA_MODE") != "demo" or os.getenv("AI_MODEL") != "gemini-test" or os.getenv("GEMINI_API_KEY") != "CI-TEST-ONLY-NOT-A-REAL-KEY":
        raise RuntimeError("Run only through the disposable delivery harness")
    receipt = {"version": VERSION, "verdict": "qualified_for_synthetic_demo", "requested_model": "gemini-test", "actual_model": "gemini-test-001", "completed_count": 18, "expected_count": 18, "missing": [], "rejected": [], "unreviewed": [], "prompt_signatures": {kind: prompt_signature(kind) for kind in ("questions", "analysis")}, "qualified_at": datetime.now(UTC).isoformat(), "test_only": True}
    Path("/tmp/ai-ci-receipt.json").write_text(json.dumps(receipt), encoding="utf-8")
    settings, engine = get_ai_settings(), get_database_engine()
    initialize_gate(engine)
    Path("/tmp/ai-ci-ready").touch()
    deadline = time.monotonic() + 20 * 60
    while time.monotonic() < deadline and not Path("/tmp/ai-ci-stop").exists():
        run_once(engine, settings, provider=SyntheticCIProvider())
        time.sleep(1)
    engine.dispose()
    print("Disposable synthetic AI handler stopped", flush=True)
