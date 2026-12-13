import json
from types import SimpleNamespace
from typing import Any

from fastapi.testclient import TestClient

from jarvis.domain.value_objects.architecture import (
    MAX_DECISIONS,
    MAX_EDGES,
    MAX_NODES,
    MAX_PHASES,
    parse_and_normalize_blueprint,
)
from jarvis.presentation.main import create_app
from jarvis.voice_agent import JarvisAssistant


class _FakeLocalParticipant:
    def __init__(self) -> None:
        self.published: list[tuple[bytes, bool, str]] = []

    async def publish_data(self, data: bytes, *, reliable: bool = True, topic: str = "") -> None:
        self.published.append((data, reliable, topic))


def test_parse_and_normalize_blueprint_enforces_mobile_caps_and_defaults() -> None:
    nodes = [{"id": f"n{i}", "label": f"Node {i}", "layer": "service"} for i in range(10)]
    edges = [{"source": "n0", "target": "n1", "label": f"e{i}"} for i in range(12)]
    decisions = [{"id": f"d{i}", "title": f"Option {i}", "pros": ["Fast"], "cons": ["None"]} for i in range(5)]
    phases = [{"step": i + 1, "title": f"Phase {i + 1}", "tasks": ["Do work"]} for i in range(6)]

    bp = parse_and_normalize_blueprint(
        title="Voice Memory Engine",
        summary="Persist cross-session voice memory in Supabase.",
        nodes_raw=json.dumps(nodes),
        edges_raw=json.dumps(edges),
        decisions_raw=json.dumps(decisions),
        phases_raw=json.dumps(phases),
    )

    assert bp.blueprint_id.startswith("BP-")
    assert len(bp.nodes) == MAX_NODES
    assert len(bp.edges) == MAX_EDGES
    assert len(bp.decisions) == MAX_DECISIONS
    assert len(bp.phases) == MAX_PHASES
    assert bp.decisions[0].recommended is True
    assert "Voice Memory Engine" in bp.implementation_prompt
    assert "Option 0" in bp.implementation_prompt


def test_parse_and_normalize_blueprint_handles_malformed_json_gracefully() -> None:
    bp = parse_and_normalize_blueprint(
        title="Quick Flow",
        summary="Handles bad LLM JSON without crashing.",
        nodes_raw="not-valid-json",
        edges_raw="",
        decisions_raw="{broken",
        phases_raw="[]",
    )
    assert bp.title == "Quick Flow"
    assert bp.nodes == []
    assert bp.edges == []
    assert bp.decisions == []
    assert bp.phases == []


async def test_voice_agent_architect_tool_emits_blueprint_over_datachannel() -> None:
    assistant = JarvisAssistant()
    participant = _FakeLocalParticipant()
    assistant.attach_room(SimpleNamespace(local_participant=participant))

    assert "TIER 1" in assistant.instructions
    assert "NEVER generate an architecture blueprint" in assistant.instructions
    assert "TIER 3" in assistant.instructions

    result = await assistant.design_architecture_blueprint(
        context=SimpleNamespace(),  # type: ignore[arg-type]
        title="Notification Retry Queue",
        summary="Add resilient retry queue on Supabase for offline phones.",
        nodes_json=json.dumps(
            [
                {"id": "phone", "label": "Nothing Phone", "role": "PWA HUD", "layer": "client"},
                {"id": "sb", "label": "Supabase RTDB", "role": "Event Bus", "layer": "data"},
            ]
        ),
        edges_json=json.dumps([{"source": "sb", "target": "phone", "label": "WS Push"}]),
        decisions_json=json.dumps(
            [
                {
                    "id": "opt-1",
                    "title": "Supabase Replay Cursor",
                    "pros": ["$0 cost", "Uses existing table"],
                    "cons": ["Needs client cursor"],
                    "recommended": True,
                    "effort": "Low",
                    "cost": "$0",
                }
            ]
        ),
        phases_json=json.dumps(
            [
                {
                    "step": 1,
                    "title": "Add replay endpoint",
                    "tasks": ["Expose GET /api/v1/events/recent"],
                    "files": ["backend/src/jarvis/presentation/main.py"],
                }
            ]
        ),
    )

    assert "Notification Retry Queue" in result
    assert "Supabase Replay Cursor" in result
    assert len(participant.published) == 1
    raw_bytes, reliable, topic = participant.published[0]
    assert reliable is True
    assert topic == "kairos-hud"
    payload: dict[str, Any] = json.loads(raw_bytes.decode("utf-8"))
    assert payload["type"] == "blueprint_created"
    assert payload["blueprint"]["title"] == "Notification Retry Queue"
    assert len(payload["blueprint"]["nodes"]) == 2


def test_nothing_intelligence_ui_serves_architect_studio_modal() -> None:
    app = create_app()
    with TestClient(app) as client:
        resp = client.get("/")
        assert resp.status_code == 200
        assert "NOTHING INTELLIGENCE" in resp.text
        assert "architectModal" in resp.text
        assert "BUILD THIS IN REPO" in resp.text


def test_build_voice_room_options_uses_bvc_when_plugin_installed(monkeypatch: Any) -> None:
    from jarvis import voice_agent

    sentinel_bvc = object()
    monkeypatch.setattr(
        voice_agent,
        "noise_cancellation",
        SimpleNamespace(BVC=lambda: sentinel_bvc),
    )
    opts = voice_agent.build_voice_room_options()
    assert opts.audio_input.noise_cancellation is sentinel_bvc

    monkeypatch.setattr(voice_agent, "noise_cancellation", None)
    fallback_opts = voice_agent.build_voice_room_options()
    assert fallback_opts.audio_input.noise_cancellation is None


async def test_speak_summary_prefers_direct_session_say() -> None:
    spoken_calls: list[tuple[str, bool, bool]] = []

    class _SaySession:
        def say(self, text: str, *, allow_interruptions: bool = True, add_to_chat_ctx: bool = True) -> None:
            spoken_calls.append((text, allow_interruptions, add_to_chat_ctx))

    assistant = JarvisAssistant()
    assistant.attach_session(_SaySession())  # type: ignore[arg-type]
    await assistant._speak_summary("Mumbai is 29 degrees and clear.", source="antigravity_cli")
    assert spoken_calls == [("Mumbai is 29 degrees and clear.", True, True)]


def test_build_tts_engine_applies_configured_cartesia_speed() -> None:
    from jarvis.infrastructure.config import Settings
    from jarvis.voice_agent import build_tts_engine

    default_settings = Settings(_env_file=None)
    assert "4459a9a5-69d6-4680-b970-e13dc51845b6" in default_settings.jarvis_tts_model
    assert default_settings.jarvis_tts_speed == 0.88

    settings = Settings(
        jarvis_tts_model="cartesia/sonic-3.6:4459a9a5-69d6-4680-b970-e13dc51845b6",
        jarvis_tts_speed=0.85,
    )
    tts = build_tts_engine(settings)
    assert tts._opts.model == "cartesia/sonic-3.6"
    assert tts._opts.voice == "4459a9a5-69d6-4680-b970-e13dc51845b6"
    assert tts._opts.extra_kwargs["speed"] == 0.85
