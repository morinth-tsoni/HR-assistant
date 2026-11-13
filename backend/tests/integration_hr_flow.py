"""Exercise the local HR flow against a disposable running instance.

Requires HR_INTEGRATION_ORIGIN, HR_INTEGRATION_EMAIL and HR_INTEGRATION_PASSWORD.
The account and database must contain synthetic data only.
"""

import os
from urllib.parse import urlsplit

import httpx


def expect_status(response: httpx.Response, expected: int) -> None:
    if response.status_code != expected:
        raise RuntimeError(f"{response.request.method} {response.request.url.path}: expected {expected}, got {response.status_code}")


def main() -> None:
    origin = os.environ["HR_INTEGRATION_ORIGIN"].rstrip("/")
    email = os.environ["HR_INTEGRATION_EMAIL"]
    password = os.environ["HR_INTEGRATION_PASSWORD"]
    parsed = urlsplit(origin)
    if parsed.scheme not in {"http", "https"} or parsed.hostname not in {"localhost", "127.0.0.1"}:
        raise RuntimeError("The integration check only runs against a local disposable instance")

    with httpx.Client(base_url=origin, headers={"Origin": origin}, timeout=15, trust_env=False) as client:
        login = client.post("/api/auth/login", json={"email": email, "password": password})
        expect_status(login, 200)
        csrf = login.json()["csrf_token"]
        cookie_name = "hr_demo_session" if login.json().get("demo_mode") else "hr_session"
        session_cookie = client.cookies.get(cookie_name)
        if not session_cookie:
            raise RuntimeError("Login did not issue a session cookie")

        templates = client.get("/api/surveys/templates")
        expect_status(templates, 200)
        scenarios = {item["scenario"] for item in templates.json()}
        if scenarios != {"onboarding", "pulse", "exit"}:
            raise RuntimeError("Unexpected scenario templates")

        rejected = client.post("/api/surveys", json={"title": "Synthetic survey", "scenario": "pulse"})
        expect_status(rejected, 403)
        headers = {"X-CSRF-Token": csrf}
        created = client.post(
            "/api/surveys",
            json={"title": "Synthetic survey", "scenario": "pulse", "company_context": "Synthetic data only"},
            headers=headers,
        )
        expect_status(created, 201)
        survey = created.json()
        survey_id = survey["id"]
        deleted = False
        try:
            questions = survey["questions"]
            questions[0]["text_ru"] = "Synthetic edited question"
            updated = client.patch(
                f"/api/surveys/{survey_id}",
                json={"expected_revision": survey["revision"], "title": "Synthetic updated survey", "questions": questions},
                headers=headers,
            )
            expect_status(updated, 200)
            if updated.json()["questions"][0]["text_ru"] != "Synthetic edited question":
                raise RuntimeError("Question update was not persisted")
            listing = client.get("/api/surveys")
            expect_status(listing, 200)
            if survey_id not in {item["id"] for item in listing.json()}:
                raise RuntimeError("Created survey was not listed")
            expect_status(client.delete(f"/api/surveys/{survey_id}?expected_revision=2", headers=headers), 204)
            deleted = True
            expect_status(client.get(f"/api/surveys/{survey_id}"), 404)
        finally:
            if not deleted:
                client.delete(f"/api/surveys/{survey_id}?expected_revision=2", headers=headers)

        expect_status(client.post("/api/auth/logout", headers=headers), 200)
        expect_status(client.get("/api/auth/me", headers={"Cookie": f"{cookie_name}={session_cookie}"}), 401)

    print("Local HR integration flow passed.")


if __name__ == "__main__":
    main()
