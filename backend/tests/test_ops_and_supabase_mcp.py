"""Unit tests for expanded kairos-supabase-notifier MCP, kairos-ops MCP, and direct Kairos git push."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from jarvis.domain.entities.events import KairosEvent
from jarvis.domain.value_objects.vault import VaultBoundaryViolationError, VaultScope
from jarvis.infrastructure.events.supabase_realtime_bus import SupabaseRealtimeEventBus
from jarvis.infrastructure.ops.release_ops import (
    execute_git_push_and_deploy,
    is_secret_path,
    prepare_release,
    redact_secrets,
    tail_mac_relay_logs,
)
from jarvis.mac_relay_worker import parse_mac_task_payload, process_mac_task_event
from jarvis.mcp_server import handle_jsonrpc_request
from jarvis.ops_mcp_server import handle_ops_jsonrpc_request
from jarvis.voice_agent import JarvisAssistant


class _FakeEventBus:
    def __init__(self, initial_events: list[KairosEvent] | None = None) -> None:
        self.is_configured = True
        self.published: list[KairosEvent] = []
        self._events = list(initial_events or [])

    async def publish(self, event: KairosEvent) -> KairosEvent:
        self.published.append(event)
        self._events.insert(0, event)
        return event

    async def list_recent_events(
        self,
        *,
        topic: str = "",
        limit: int = 15,
        vault: VaultScope = VaultScope.PERSONAL,
    ) -> list[KairosEvent]:
        if vault == VaultScope.COMPANY:
            raise VaultBoundaryViolationError("Company vault blocked")
        filtered = [ev for ev in self._events if not topic or ev.topic == topic]
        return filtered[:limit]

    async def check_health(self, *, vault: VaultScope = VaultScope.PERSONAL) -> dict[str, Any]:
        if vault == VaultScope.COMPANY:
            raise VaultBoundaryViolationError("Company vault blocked")
        return {"configured": True, "ok": True, "latency_ms": 12.4, "table": "kairos_events"}

    async def subscribe(self, topic: str, *, vault: VaultScope = VaultScope.PERSONAL):
        if False:  # pragma: no cover
            yield


class _NeverCalledDesktopHand:
    async def dispatch_prompt(self, *args: Any, **kwargs: Any) -> Any:
        raise AssertionError("Antigravity CLI must NOT be called for deterministic git_push_deploy")

    async def read_latest_reply(self, *, vault: VaultScope = VaultScope.PERSONAL) -> str | None:
        return None

    async def wait_for_reply(
        self, *, timeout_seconds: float = 180.0, vault: VaultScope = VaultScope.PERSONAL
    ) -> str | None:
        return None


def _init_temp_git_repo_with_origin(tmp_path: Path) -> tuple[Path, Path]:
    origin = tmp_path / "origin.git"
    repo = tmp_path / "repo"
    subprocess.run(["git", "init", "--bare", str(origin)], check=True, capture_output=True)
    subprocess.run(["git", "init", "-b", "main", str(repo)], check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@jarvis.local"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "Jarvis Test"], cwd=repo, check=True)
    subprocess.run(["git", "remote", "add", "origin", str(origin)], cwd=repo, check=True)
    (repo / "README.md").write_text("# Jarvis\n", encoding="utf-8")
    subprocess.run(["git", "add", "README.md"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-m", "initial commit"], cwd=repo, check=True)
    subprocess.run(["git", "push", "-u", "origin", "main"], cwd=repo, check=True, capture_output=True)
    return repo, origin


@pytest.mark.asyncio
async def test_supabase_mcp_lists_all_four_tools_and_queries_failures() -> None:
    bus = _FakeEventBus(
        initial_events=[
            KairosEvent(
                topic="responses",
                source="mac_relay_worker",
                spoken_summary="MacBook relay failed: Antigravity CLI timed out after 300s.",
                full_body="timeout traceback",
                vault=VaultScope.PERSONAL,
            ),
            KairosEvent(
                topic="responses",
                source="antigravity_cli",
                spoken_summary="All 41 tests passed successfully.",
                full_body="ok",
                vault=VaultScope.PERSONAL,
            ),
        ]
    )

    tools_resp = await handle_jsonrpc_request(
        {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, event_bus=bus
    )
    tool_names = [t["name"] for t in tools_resp["result"]["tools"]]
    assert tool_names == [
        "publish_kairos_notification",
        "query_recent_events",
        "query_failed_events",
        "check_supabase_health",
    ]

    failed_resp = await handle_jsonrpc_request(
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {"name": "query_failed_events", "arguments": {"limit": 10}},
        },
        event_bus=bus,
    )
    assert failed_resp["result"]["isError"] is False
    parsed = json.loads(failed_resp["result"]["content"][0]["text"])
    assert parsed["count"] == 1
    assert "timed out" in parsed["failed_events"][0]["spoken_summary"].lower()

    health_resp = await handle_jsonrpc_request(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "check_supabase_health", "arguments": {}},
        },
        event_bus=bus,
    )
    health_data = json.loads(health_resp["result"]["content"][0]["text"])
    assert health_data["ok"] is True


@pytest.mark.asyncio
async def test_supabase_bus_blocks_company_vault_reads() -> None:
    bus = SupabaseRealtimeEventBus(supabase_url="https://example.supabase.co", api_key="test-key")
    with pytest.raises(VaultBoundaryViolationError):
        await bus.list_recent_events(vault=VaultScope.COMPANY)
    with pytest.raises(VaultBoundaryViolationError):
        await bus.check_health(vault=VaultScope.COMPANY)


def test_secret_redaction_and_secret_path_guards(tmp_path: Path) -> None:
    raw = (
        "SUPABASE_SECRET_KEY=sb_secret_abc123456789 "
        "Authorization: Bearer super_secret_token_987654321 "
        "OPENAI_API_KEY=sk-proj1234567890abcdef"
    )
    redacted = redact_secrets(raw)
    assert "sb_secret_abc123456789" not in redacted
    assert "super_secret_token_987654321" not in redacted
    assert "sk-proj1234567890abcdef" not in redacted

    assert is_secret_path(".env") is True
    assert is_secret_path("backend/.env.local") is True
    assert is_secret_path("certs/private.pem") is True
    assert is_secret_path("backend/.env.example") is False
    assert is_secret_path("backend/src/jarvis/voice_agent.py") is False

    (tmp_path / "kairos-mac-relay.err.log").write_text(
        "line1 ok\nline2 error sb_secret_topsecret123\n", encoding="utf-8"
    )
    logs = tail_mac_relay_logs(log_dir=tmp_path, stream="stderr", lines=10, search="error")
    err_content = logs["streams"]["stderr"]["content"]
    assert "line2 error" in err_content
    assert "sb_secret_topsecret123" not in err_content


@pytest.mark.asyncio
async def test_prepare_release_blocks_env_and_pushes_deterministically_after_approval(
    tmp_path: Path,
) -> None:
    repo, origin = _init_temp_git_repo_with_origin(tmp_path)
    bus = _FakeEventBus()

    # 1. Secret file must hard-block prepare_release
    (repo / ".env").write_text("SECRET_KEY=topsecret\n", encoding="utf-8")
    blocked = await prepare_release(
        repo_path=repo, commit_message="bad commit", run_tests=False, vault=VaultScope.PERSONAL
    )
    assert blocked["ok"] is False
    assert ".env" in blocked["blocked_files"]
    (repo / ".env").unlink()

    # 2. Clean code change commits locally via kairos-ops MCP and publishes pending_release (no push yet)
    (repo / "feature.py").write_text("VALUE = 42\n", encoding="utf-8")
    ops_resp = await handle_ops_jsonrpc_request(
        {
            "jsonrpc": "2.0",
            "id": 7,
            "method": "tools/call",
            "params": {
                "name": "prepare_release",
                "arguments": {
                    "commit_message": "feat: add sample feature",
                    "run_tests": False,
                    "deploy_livekit": False,
                },
            },
        },
        repo_path=repo,
        event_bus=bus,
    )
    assert ops_resp["result"]["isError"] is False
    prep_data = json.loads(ops_resp["result"]["content"][0]["text"])
    commit_sha = prep_data["commit_sha"]
    assert prep_data["ok"] is True
    assert len(bus.published) == 1
    assert bus.published[0].source == "kairos_ops"

    # Verify origin does NOT have the commit yet (LLM never pushed)
    origin_log_before = subprocess.run(
        ["git", "--git-dir", str(origin), "log", "--oneline"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    assert "feat: add sample feature" not in origin_log_before

    # 3. Kairos voice assistant tracks pending_release, blocks confirmed=False, then queues deterministic push
    assistant = JarvisAssistant(event_bus=bus, desktop_hand=_NeverCalledDesktopHand())
    assistant._latest_pending_release = assistant._extract_pending_release(bus.published[0].full_body)
    assert assistant._latest_pending_release is not None
    assert assistant._latest_pending_release["commit_sha"] == commit_sha

    gate_msg = await assistant.approve_and_push_release(None, confirmed=False)  # type: ignore[arg-type]
    assert "Confirmation required" in gate_msg
    assert commit_sha in gate_msg

    push_msg = await assistant.approve_and_push_release(None, confirmed=True)  # type: ignore[arg-type]
    assert "deterministic push" in push_msg.lower()
    mac_task_event = bus.published[-1]
    assert mac_task_event.topic == "mac_tasks"

    parsed_task = parse_mac_task_payload(mac_task_event)
    assert parsed_task["action"] == "git_push_deploy"
    assert parsed_task["commit_sha"] == commit_sha

    # 4. Mac Relay executes deterministic push without invoking Antigravity CLI
    ok = await process_mac_task_event(
        mac_task_event,
        desktop_hand=_NeverCalledDesktopHand(),
        event_bus=bus,
        responses_topic="responses",
        repo_path=repo,
    )
    assert ok is True
    assert "Pushed commit" in bus.published[-1].spoken_summary

    # Verify origin now has the commit!
    origin_log_after = subprocess.run(
        ["git", "--git-dir", str(origin), "log", "--oneline"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    assert "feat: add sample feature" in origin_log_after


@pytest.mark.asyncio
async def test_execute_git_push_rejects_mismatched_sha_and_company_vault(tmp_path: Path) -> None:
    repo, _ = _init_temp_git_repo_with_origin(tmp_path)
    with pytest.raises(VaultBoundaryViolationError):
        await execute_git_push_and_deploy(repo_path=repo, vault=VaultScope.COMPANY)

    mismatch = await execute_git_push_and_deploy(
        repo_path=repo, commit_sha="deadbeef", branch="main", vault=VaultScope.PERSONAL
    )
    assert mismatch["ok"] is False
    assert "does not match approved commit" in mismatch["spoken_summary"]
