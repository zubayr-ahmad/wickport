from fastapi.testclient import TestClient
from pydantic import SecretStr

from gateway.main import create_app
from gateway.models import utcnow

HEADERS = {"X-Wickport-Console": "1"}


def test_console_is_optional(client):
    assert client.get("/ui/").status_code == 404
    assert client.get("/api/admin/session", headers=HEADERS).status_code == 404


def test_operator_manages_access(settings, tmp_path):
    (tmp_path / "index.html").write_text("<title>Wickport Console</title>", encoding="utf-8")
    settings.wickport_ui_directory = tmp_path
    settings.wickport_ui_enabled = True
    settings.wickport_operator_email = "operator@example.com"
    settings.wickport_operator_password = SecretStr("a-local-test-password")
    with TestClient(create_app(settings), base_url="https://testserver") as client:
        assert client.get("/ui/").status_code == 200
        assert client.get("/api/admin/keys", headers=HEADERS).status_code == 401
        rejected = client.post(
            "/api/admin/session",
            json={"email": "operator@example.com", "password": "a-local-test-password"},
        )
        assert rejected.status_code == 403
        invalid = client.post(
            "/api/admin/session",
            json={"email": "unrecognized@example.com", "password": "a-local-test-password"},
            headers=HEADERS,
        )
        assert invalid.status_code == 401
        login = client.post(
            "/api/admin/session",
            json={"email": "operator@example.com", "password": "a-local-test-password"},
            headers=HEADERS,
        )
        assert login.status_code == 204
        assert {"httponly", "secure", "samesite=strict"} <= {
            part.strip().lower() for part in login.headers["set-cookie"].split(";")
        }

        user = client.post("/api/admin/users", json={"name": "Test client"}, headers=HEADERS)
        assert user.status_code == 201
        issued = client.post(
            "/api/admin/keys",
            json={"name": "Example", "user_id": user.json()["id"]},
            headers=HEADERS,
        )
        assert issued.status_code == 201
        api_key = issued.json()["api_key"]
        api_headers = {"Authorization": f"Bearer {api_key}"}
        assert client.get("/api/tags", headers=api_headers).status_code == 200
        keys = client.get("/api/admin/keys", headers=HEADERS)
        assert api_key not in keys.text
        assert keys.headers["Cache-Control"] == "no-store"
        assert keys.json()[0]["requests_today"] == 0
        assert keys.json()[0]["last_used_at"] is None
        assert client.get("/api/admin/users", headers=HEADERS).json()[0]["active_keys"] == 1
        assert client.get("/api/admin/overview", headers=HEADERS).json()["active_keys"] == 1
        activity = client.get("/api/admin/activity", headers=HEADERS).json()
        assert len(activity) == 7
        assert activity[-1]["day"] == utcnow().date().isoformat()
        assert activity[-1]["failed"] == 0
        breakdown = client.get("/api/admin/breakdown?by=model&days=30", headers=HEADERS)
        assert breakdown.status_code == 200
        assert breakdown.json() == []

        key_path = "/api/admin/keys/" + issued.json()["id"]
        assert client.delete(key_path, headers=HEADERS).status_code == 204
        assert client.get("/api/tags", headers=api_headers).status_code == 401
        revoked = client.get("/api/admin/keys?status=revoked", headers=HEADERS).json()
        assert [key["id"] for key in revoked] == [issued.json()["id"]]
        assert client.get("/api/admin/keys?status=active", headers=HEADERS).json() == []

        assert client.delete("/api/admin/session", headers=HEADERS).status_code == 204
        assert client.get("/api/admin/keys", headers=HEADERS).status_code == 401
