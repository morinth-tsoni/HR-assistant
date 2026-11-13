"""Exercise shared HR/case/admin data before delivery backup in a disposable demo."""

import os
from urllib.parse import urlsplit

import httpx

from integration_hr_flow import expect_status


def main():
    origin = os.environ["HR_E2E_ORIGIN"].rstrip("/")
    if os.environ.get("HR_E2E_DISPOSABLE") != "1" or urlsplit(origin).hostname not in {"localhost", "127.0.0.1"}:
        raise RuntimeError("Use a disposable local verification instance")
    password = os.environ["HR_E2E_PASSWORD"]
    with httpx.Client(base_url=origin, headers={"Origin": origin}, trust_env=False) as admin, httpx.Client(base_url=origin, headers={"Origin": origin}, trust_env=False) as peer:
        login = admin.post("/api/auth/login", json={"email": os.environ["HR_E2E_EMAIL"], "password": password})
        expect_status(login, 200)
        assert login.json()["demo_mode"] and login.json()["user"]["is_admin"]
        admin.headers["X-CSRF-Token"] = login.json()["csrf_token"]
        new = admin.post("/api/admin/hr-users", json={"email": "foundation-peer@example.test", "password": password})
        expect_status(new, 201)
        peer_login = peer.post("/api/auth/login", json={"email": new.json()["email"], "password": password})
        expect_status(peer_login, 200)
        peer.headers["X-CSRF-Token"] = peer_login.json()["csrf_token"]
        expect_status(peer.get("/api/admin/hr-users"), 403)
        surveys = []
        for i in (1, 2):
            created = peer.post("/api/surveys", json={"title": f"Synthetic case stage {i}", "scenario": "onboarding"})
            expect_status(created, 201)
            surveys.append(created.json())
        created_case = peer.post("/api/cases", json={"case_type": "onboarding", "person_name": "Вымышленный участник поставки", "event_date": "2026-11-01", "synthetic_acknowledged": True})
        expect_status(created_case, 201)
        case_id = created_case.json()["id"]
        for survey in surveys:
            expect_status(admin.put(f"/api/cases/{case_id}/surveys/{survey['id']}"), 200)
        path = f"/api/surveys/{surveys[0]['id']}"
        expect_status(admin.patch(path, json={"expected_revision": 1, "title": "Synthetic shared revision"}), 200)
        expect_status(peer.patch(path, json={"expected_revision": 1, "title": "Stale changes"}), 409)
        assert peer.get(path).json()["revision"] == 2
        expect_status(admin.patch(f"/api/admin/hr-users/{new.json()['id']}", json={"is_active": False}), 200)
        expect_status(peer.get("/api/cases"), 401)
        history = admin.get(f"/api/cases/{case_id}")
        expect_status(history, 200)
        assert len(history.json()["invitations"]) == 2
        assert history.json()["created_by_id"] == new.json()["id"]
        expect_status(admin.post("/api/auth/logout"), 200)
    print("PostgreSQL shared workspace, case history, administrator and session revocation passed.")


if __name__ == "__main__":
    main()
