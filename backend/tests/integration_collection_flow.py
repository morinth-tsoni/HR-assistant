"""Run the synthetic collection flow against a disposable local PostgreSQL instance.

Uses HR_INTEGRATION_ORIGIN, HR_INTEGRATION_EMAIL and HR_INTEGRATION_PASSWORD.
The published/closed survey remains in the disposable database for inspection.
"""

import os
from urllib.parse import urlsplit

import httpx

from integration_hr_flow import expect_status


def main() -> None:
    origin = os.environ["HR_INTEGRATION_ORIGIN"].rstrip("/")
    parsed = urlsplit(origin)
    if parsed.scheme not in {"http", "https"} or parsed.hostname not in {"localhost", "127.0.0.1"}:
        raise RuntimeError("The integration check requires a local disposable instance")
    with httpx.Client(base_url=origin, headers={"Origin": origin}, trust_env=False, timeout=15) as hr:
        login = hr.post("/api/auth/login", json={
            "email": os.environ["HR_INTEGRATION_EMAIL"], "password": os.environ["HR_INTEGRATION_PASSWORD"],
        })
        expect_status(login, 200)
        hr.headers["X-CSRF-Token"] = login.json()["csrf_token"]
        created = hr.post("/api/surveys", json={
            "title": "Synthetic collection integration", "scenario": "pulse",
            "objective": "Synthetic demonstration only", "company_context": "Private synthetic context",
            "questions": [
                {"id": "scale", "type": "scale", "text_ru": "Оцените поддержку", "text_kk": "Қолдауды бағалаңыз", "scale_min": 0, "scale_max": 10},
                {"id": "text", "type": "text", "text_ru": "Что улучшить?", "text_kk": "Нені жақсарту керек?", "required": False},
            ],
        })
        expect_status(created, 201)
        survey_id = created.json()["id"]
        published = hr.post(f"/api/surveys/{survey_id}/publish", json={"expected_revision": 1})
        expect_status(published, 200)
        public_path = f"/api/public/surveys/{published.json()['public_token']}"
        expect_status(hr.patch(f"/api/surveys/{survey_id}", json={"expected_revision": published.json()["revision"], "title": "Immutable publication"}), 409)
        expect_status(hr.post(f"/api/surveys/{survey_id}/publish", json={"expected_revision": 1}), 409)
        with httpx.Client(base_url=origin, headers={"Origin": origin}, trust_env=False, timeout=15) as public:
            form = public.get(public_path)
            expect_status(form, 200)
            if "company_context" in form.json() or "created_by_id" in form.json():
                raise RuntimeError("Internal fields leaked to the public form")
            payload = {"language": "kk", "answers": {"scale": 0, "text": "Ойдан шығарылған жауап"}, "synthetic_acknowledged": True}
            expect_status(public.post(public_path + "/responses", json={**payload, "answers": {"scale": 11}}), 422)
            expect_status(public.post(public_path + "/responses", json=payload), 201)
            expect_status(hr.post(f"/api/surveys/{survey_id}/close"), 200)
            expect_status(public.get(public_path), 410)
            expect_status(public.post(public_path + "/responses", json=payload), 410)
        expect_status(hr.post("/api/auth/logout"), 200)
    print("Synthetic PostgreSQL collection flow passed.")


if __name__ == "__main__":
    main()
