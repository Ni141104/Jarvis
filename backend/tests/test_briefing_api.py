from pathlib import Path

from fastapi.testclient import TestClient

from jarvis.infrastructure.config import Settings, get_settings
from jarvis.presentation.main import create_app


def _make_test_client(tmp_path: Path, api_token: str = "") -> TestClient:
    app = create_app()
    test_settings = Settings(
        jarvis_data_dir=tmp_path,
        jarvis_api_token=api_token,
        livekit_url="wss://example.livekit.cloud",
        livekit_api_key="test-key",
        livekit_api_secret="test-secret-that-is-at-least-32-chars-long",
    )
    app.dependency_overrides[get_settings] = lambda: test_settings
    return TestClient(app)


def test_healthcheck(tmp_path: Path) -> None:
    client = _make_test_client(tmp_path)
    resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_publish_and_get_latest_briefing(tmp_path: Path) -> None:
    client = _make_test_client(tmp_path)

    missing = client.get("/api/v1/briefings/latest")
    assert missing.status_code == 404

    payload = {
        "edition_date": "2026-11-22",
        "summary": "Clear calendar today; 2 AI/backend roles and 3 tech headlines.",
        "sections": [
            {
                "heading": "Tech, AI & Backend Headlines",
                "items": [
                    {
                        "title": "FastAPI 0.163.2",
                        "summary": "Adds official coding-agent skill.",
                        "url": "https://releasebot.io/updates/tiangolo/fastapi",
                    }
                ],
            }
        ],
    }
    pub = client.post("/api/v1/briefings", json=payload)
    assert pub.status_code == 200
    body = pub.json()
    assert body["saved"] is True
    assert body["edition_date"] == "2026-11-22"

    latest = client.get("/api/v1/briefings/latest")
    assert latest.status_code == 200
    assert latest.json()["edition_date"] == "2026-11-22"
    assert "FastAPI 0.163.2" in latest.json()["markdown"]


def test_bearer_token_enforcement(tmp_path: Path) -> None:
    client = _make_test_client(tmp_path, api_token="secret-123")
    unauth = client.get("/api/v1/briefings/latest")
    assert unauth.status_code == 401

    auth = client.post(
        "/api/v1/voice/token",
        json={"room_name": "jarvis-personal", "participant_name": "nikhil"},
        headers={"Authorization": "Bearer secret-123"},
    )
    assert auth.status_code == 200
    assert auth.json()["room_name"] == "jarvis-personal"
    assert len(auth.json()["token"]) > 20
