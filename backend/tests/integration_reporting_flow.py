"""Exercise reports/actions/categories in a disposable local demo instance.

Uses the same HR_INTEGRATION_* environment variables as the other HTTP checks.
Leaves synthetic closed surveys in the demo database for inspection.
"""

import os
from urllib.parse import urlsplit

import httpx

from integration_hr_flow import expect_status


def main() -> None:
    origin = os.environ["HR_INTEGRATION_ORIGIN"].rstrip("/")
    if urlsplit(origin).hostname not in {"localhost", "127.0.0.1"}:
        raise RuntimeError("Use a local disposable demo instance")
    with httpx.Client(base_url=origin, headers={"Origin": origin}, trust_env=False, timeout=15) as client:
        login = client.post("/api/auth/login", json={"email": os.environ["HR_INTEGRATION_EMAIL"], "password": os.environ["HR_INTEGRATION_PASSWORD"]})
        expect_status(login, 200)
        if not login.json()["demo_mode"]:
            raise RuntimeError("The integration check requires isolated demo storage")
        client.headers["X-CSRF-Token"] = login.json()["csrf_token"]
        for scenario, count in (("onboarding", 12), ("pulse", 12), ("pulse", 0), ("pulse", 2)):
            created = client.post("/api/surveys", json={"title": f"Demo report: {scenario}, {count} responses", "scenario": scenario})
            expect_status(created, 201)
            base = f"/api/surveys/{created.json()['id']}"
            expect_status(client.post(base + "/publish", json={"expected_revision": 1}), 200)
            if count:
                expect_status(client.post(base + "/demo-responses", json={"count": count, "seed": 42}), 201)
            expect_status(client.post(base + "/close"), 200)
            response = client.get(base + "/report")
            expect_status(response, 200)
            report = response.json()
            if report["total_responses"] != count:
                raise RuntimeError("Wrong response denominator")
            for item in report["questions"]:
                if item["question"]["type"] != "scale":
                    continue
                if count < 5:
                    assert item["mean"] is None and item["distribution"] is None
                else:
                    assert sum(bucket["count"] for bucket in item["distribution"]) == item["valid_count"]
                    expected = round(sum(bucket["value"] * bucket["count"] for bucket in item["distribution"]) / item["valid_count"], 2)
                    assert item["mean"] == expected
            payload = {"expected_revision": 0, "items": [{"id": "demo-action", "description": "Проверить вымышленный процесс", "owner": "Demo HR", "due_date": "2026-12-01", "completed": False}]}
            expect_status(client.put(base + "/actions", json=payload), 200)
            expect_status(client.put(base + "/actions", json=payload), 409)
            saved = client.get(base + "/report").json()
            assert saved["actions"]["items"] == payload["items"] and saved["actions"]["revision"] == 1
            if report["comments"]:
                comment = report["comments"][0]
                category = base + f"/comments/{comment['response_id']}/{comment['question_id']}/category"
                expect_status(client.put(category, json={"category": "Ручная demo-тема"}), 200)
                assert client.get(base + "/report").json()["themes"] == [{"category": "Ручная demo-тема", "comment_count": 1}]
        expect_status(client.post("/api/auth/logout"), 200)
    print("PostgreSQL demo reporting flow passed for the current scale/text demo directions, empty and small samples.")


if __name__ == "__main__":
    main()
