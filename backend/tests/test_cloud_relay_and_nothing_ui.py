import json
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from jarvis.domain.entities.events import KairosEvent
from jarvis.domain.value_objects.vault import VaultBoundaryViolationError, VaultScope
from jarvis.infrastructure.config import Settings, get_settings
from jarvis.infrastructure.desktop.antigravity_cli_hand import AntigravityCliHand
from jarvis.infrastructure.desktop.gemini_desktop_hand import MacOsGeminiDesktopHand
from jarvis.infrastructure.desktop.remote_mac_hand import RemoteMacDesktopHand
from jarvis.mac_relay_worker import parse_mac_task_payload, process_mac_task_event
from jarvis.presentation.dependencies import get_desktop_hand
from jarvis.presentation.main import create_app


class _MemoryEventBus:
    def __init__(self, configured: bool = True) -> None:
        self.is_configured = configured
        self.published: list[KairosEvent] = []

    async def publish(self, event: KairosEvent) -> KairosEvent:
        self.published.append(event)
        return event

    def subscribe(
        self, topic: str, *, vault: VaultScope = VaultScope.PERSONAL
    ) -> AsyncIterator[KairosEvent]:
        raise NotImplementedError


async def test_remote_mac_hand_publishes_structured_mac_task_and_blocks_company() -> None:
    bus = _MemoryEventBus(configured=True)
    hand = RemoteMacDesktopHand(event_bus=bus, mac_tasks_topic="mac_tasks", app_name="Gemini")

    res = await hand.dispatch_prompt(
        "Check today's Mumbai weather",
        new_chat=True,
        auto_submit=True,
        vault=VaultScope.PERSONAL,
    )
    assert res.dispatched is True
    assert len(bus.published) == 1
    evt = bus.published[0]
    assert evt.topic == "mac_tasks"
    parsed = parse_mac_task_payload(evt)
    assert parsed["prompt"] == "Check today's Mumbai weather"
    assert parsed["new_chat"] is True

    with pytest.raises(VaultBoundaryViolationError):
        await hand.dispatch_prompt("Internal company task", vault=VaultScope.COMPANY)


async def test_antigravity_cli_hand_builds_mcp_prompt_without_reply_file(tmp_path: Path) -> None:
    hand = AntigravityCliHand(
        cli_bin="agy",
        repo_path=tmp_path,
        mode="auto",
        realtime_topic="responses",
        dry_run=True,
    )

    prompt_text = hand.build_prompt("Search today's Mumbai weather", include_mcp_instruction=True)
    assert "publish_kairos_notification" in prompt_text
    assert 'topic="responses"' in prompt_text
    assert "gemini_reply.txt" not in prompt_text

    cmd = hand.build_command(prompt_text)
    assert cmd[:2] == ["agy", "-p"]
    assert "--output-format" in cmd and "text" in cmd
    assert "--mode" in cmd and "auto" in cmd

    res = await hand.dispatch_prompt("Search today's Mumbai weather", vault=VaultScope.PERSONAL)
    assert res.dispatched is True
    assert res.app_name == "Antigravity CLI (agy)"
    assert res.outbox_path == "supabase:responses"

    with pytest.raises(VaultBoundaryViolationError):
        await hand.dispatch_prompt("Internal company task", vault=VaultScope.COMPANY)


async def test_mac_relay_worker_executes_mac_task_with_antigravity_hand(tmp_path: Path) -> None:
    bus = _MemoryEventBus(configured=True)
    agy_hand = AntigravityCliHand(repo_path=tmp_path, realtime_topic="responses", dry_run=True)

    incoming = KairosEvent(
        topic="mac_tasks",
        source="cloud_kairos",
        spoken_summary="Dispatching weather task",
        full_body=json.dumps(
            {
                "action": "gemini_desktop",
                "prompt": "Search Mumbai weather today",
                "new_chat": False,
                "auto_submit": True,
                "expect_reply_file": True,
            }
        ),
        vault=VaultScope.PERSONAL,
    )

    ok = await process_mac_task_event(
        incoming,
        desktop_hand=agy_hand,
        event_bus=bus,
        responses_topic="responses",
        relay_file_outbox_to_bus=False,
    )
    assert ok is True


async def test_mac_relay_worker_executes_mac_task_locally(tmp_path: Path) -> None:
    bus = _MemoryEventBus(configured=True)
    local_hand = MacOsGeminiDesktopHand(app_name="Gemini", data_dir=tmp_path, dry_run=True)

    incoming = KairosEvent(
        topic="mac_tasks",
        source="cloud_kairos",
        spoken_summary="Dispatching weather task",
        full_body=json.dumps(
            {
                "action": "gemini_desktop",
                "prompt": "Search Mumbai weather today",
                "new_chat": True,
                "auto_submit": True,
                "expect_reply_file": False,
            }
        ),
        vault=VaultScope.PERSONAL,
    )

    ok = await process_mac_task_event(
        incoming,
        desktop_hand=local_hand,
        event_bus=bus,
        responses_topic="responses",
        relay_file_outbox_to_bus=False,
    )
    assert ok is True


def test_nothing_intelligence_ui_and_client_config_never_leak_secrets() -> None:
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: Settings(
        jarvis_execution_mode="cloud",
        supabase_url="https://demo.supabase.co",
        supabase_publishable_key="pub-demo-key",
        supabase_secret_key="super-secret-must-not-leak",
        livekit_url="wss://demo.livekit.cloud",
        livekit_api_key="lk-key",
        livekit_api_secret="lk-secret-must-not-leak",
    )

    with TestClient(app) as client:
        cfg_resp = client.get("/api/v1/client-config")
        assert cfg_resp.status_code == 200
        raw_text = cfg_resp.text
        assert "super-secret-must-not-leak" not in raw_text
        assert "lk-secret-must-not-leak" not in raw_text
        data = cfg_resp.json()
        assert data["execution_mode"] == "cloud"
        assert data["supabase_publishable_key"] == "pub-demo-key"
        assert data["has_livekit"] is True

        ui_resp = client.get("/")
        assert ui_resp.status_code == 200
        assert "NOTHING INTELLIGENCE" in ui_resp.text


def test_tasks_dispatch_endpoint_relays_to_mac_hand() -> None:
    bus = _MemoryEventBus(configured=True)
    remote_hand = RemoteMacDesktopHand(event_bus=bus, mac_tasks_topic="mac_tasks")

    app = create_app()
    app.dependency_overrides[get_desktop_hand] = lambda: remote_hand

    with TestClient(app) as client:
        resp = client.post(
            "/api/v1/tasks/dispatch",
            json={"instruction": "Search the web for today's Mumbai weather"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["route"] == "gemini_desktop"
        assert body["dispatched"] is True
        assert len(bus.published) == 1
        assert bus.published[0].topic == "mac_tasks"


def test_voice_token_includes_explicit_jarvis_voice_agent_dispatch() -> None:
    import base64

    app = create_app()
    app.dependency_overrides[get_settings] = lambda: Settings(
        livekit_url="wss://demo.livekit.cloud",
        livekit_api_key="lk-test-key",
        livekit_api_secret="lk-test-secret-at-least-32-characters-long",
    )

    with TestClient(app) as client:
        resp = client.post(
            "/api/v1/voice/token",
            json={"room_name": "jarvis-personal", "participant_name": "nothing-phone"},
        )
        assert resp.status_code == 200
        jwt_token = resp.json()["token"]
        payload_b64 = jwt_token.split(".")[1]
        payload_b64 += "=" * (-len(payload_b64) % 4)
        claims = json.loads(base64.urlsafe_b64decode(payload_b64).decode("utf-8"))
        agents = (claims.get("roomConfig") or {}).get("agents") or []
        assert any(a.get("agentName") == "jarvis-voice" for a in agents)
