"""Invitation access does not replace per-session ownership."""
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app


def test_invite_protects_api_and_docs_without_leaking_settings(monkeypatch):
    monkeypatch.setattr(settings, "demo_access_token", "synthetic-invitation")
    with TestClient(app) as client:
        assert client.get("/").status_code in {200, 404}
        assert client.get("/api/health").status_code == 200
        for path in ("/api/assessment/config", "/api/questions", "/api/demo/persona"):
            denied = client.get(path)
            assert denied.status_code == 403
            assert denied.headers["cache-control"] == "no-store"
            assert "synthetic-invitation" not in denied.text
        assert client.get("/api/assessment/config?invite=synthetic-invitation").status_code == 403
        assert client.get("/api/assessment/config", headers={"X-Demo-Access": "wrong"}).status_code == 403
        for path in ("/docs", "/redoc", "/openapi.json"):
            assert client.get(path).status_code == 404
        invite = {"X-Demo-Access": "synthetic-invitation"}
        assert client.get("/api/assessment/config", headers=invite).status_code == 200
        created = client.post("/api/assessment/start", json={"lang": "en", "consent": True}, headers=invite).json()
        path = f"/api/assessment/{created['session']['id']}"
        assert client.get(path, headers=invite).status_code == 401
        assert client.get(path, headers={**invite, "Authorization": "Bearer wrong"}).status_code == 404
        headers = {**invite, "Authorization": f"Bearer {created['access_token']}"}
        assert client.get(path, headers=headers).status_code == 200
        assert client.delete(path, headers=headers).status_code == 204


def test_loopback_development_needs_no_invitation(monkeypatch):
    monkeypatch.setattr(settings, "demo_access_token", "")
    with TestClient(app) as client:
        assert client.get("/api/assessment/config").status_code == 200
        assert client.get("/openapi.json").status_code == 200
