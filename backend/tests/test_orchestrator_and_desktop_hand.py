import asyncio
from pathlib import Path

import pytest

from jarvis.application.use_cases.orchestrate_command import OrchestrateCommandUseCase
from jarvis.domain.value_objects.orchestration import ExecutionRoute
from jarvis.domain.value_objects.vault import VaultBoundaryViolationError, VaultScope
from jarvis.infrastructure.desktop.gemini_desktop_hand import MacOsGeminiDesktopHand
from jarvis.voice_agent import JarvisAssistant


def test_orchestrator_routes_coding_and_self_upgrade_to_gemini_desktop_active_chat() -> None:
    orchestrator = OrchestrateCommandUseCase(repo_path="/Users/nikhilprajapati/Desktop/Jarvis")

    decision = orchestrator.decide("Create a new wake word flow in the Jarvis backend and run pytest")
    assert decision.route == ExecutionRoute.GEMINI_DESKTOP
    assert decision.open_new_chat is False
    assert decision.requires_confirmation is False
    assert "/Users/nikhilprajapati/Desktop/Jarvis" in decision.refined_prompt


def test_orchestrator_flags_confirmation_for_git_push() -> None:
    orchestrator = OrchestrateCommandUseCase()
    decision = orchestrator.decide("Refactor voice_agent.py and git push to main")
    assert decision.route == ExecutionRoute.GEMINI_DESKTOP
    assert decision.open_new_chat is False
    assert decision.requires_confirmation is True


def test_orchestrator_routes_workspace_queries_to_mcp() -> None:
    orchestrator = OrchestrateCommandUseCase()

    email_decision = orchestrator.decide("Check my unread emails in Gmail")
    assert email_decision.route == ExecutionRoute.WORKSPACE_MCP

    cal_decision = orchestrator.decide("What meetings are on my calendar tomorrow?")
    assert cal_decision.route == ExecutionRoute.WORKSPACE_MCP


def test_orchestrator_routes_google_web_search_to_gemini_desktop_connected_chat() -> None:
    orchestrator = OrchestrateCommandUseCase()

    search_decision = orchestrator.decide("Search the web for latest Python 3.13 release notes")
    assert search_decision.route == ExecutionRoute.GEMINI_DESKTOP
    assert search_decision.open_new_chat is False
    assert "Google Web Search" in search_decision.refined_prompt
    assert "AGENTS.md" not in search_decision.refined_prompt

    cricket_decision = orchestrator.decide(
        "Provide the latest Test cricket match results for India versus New Zealand for today."
    )
    assert cricket_decision.route == ExecutionRoute.GEMINI_DESKTOP
    assert cricket_decision.open_new_chat is False
    assert "Google Web Search" in cricket_decision.refined_prompt
    assert "AGENTS.md" not in cricket_decision.refined_prompt
    assert "pytest" not in cricket_decision.refined_prompt

    note_decision = orchestrator.decide("Save a quick note about buying headphones")
    assert note_decision.route == ExecutionRoute.LOCAL_VAULT


def test_orchestrator_blocks_company_vault() -> None:
    orchestrator = OrchestrateCommandUseCase()
    with pytest.raises(VaultBoundaryViolationError):
        orchestrator.decide("Check company Jira", vault=VaultScope.COMPANY)


def test_applescript_waits_for_cold_launch_window_and_new_chat() -> None:
    script = MacOsGeminiDesktopHand._build_applescript(
        app_name="Gemini", new_chat=True, auto_submit=True
    )
    assert 'application "Gemini" is running' in script
    assert "(count of windows) > 0" in script
    assert "if not wasRunning then" in script
    assert 'keystroke "n" using command down' in script
    assert 'keystroke "v" using command down' in script
    assert "key code 36" in script


def test_dispatch_text_uses_supabase_realtime_instead_of_reply_file(tmp_path: Path) -> None:
    hand = MacOsGeminiDesktopHand(
        app_name="Gemini",
        data_dir=tmp_path,
        dry_run=True,
        use_realtime_bus=True,
        realtime_topic="responses",
    )
    outbox = tmp_path / "personal" / "gemini_reply.txt"
    text = hand._build_dispatch_text(
        "Get the current score for today's Test match.",
        outbox_path=outbox,
        expect_reply_file=True,
    )
    assert "publish_kairos_notification" in text
    assert 'topic="responses"' in text
    assert "gemini_reply.txt" not in text


async def test_mcp_server_lists_and_publishes_kairos_notification() -> None:
    from jarvis.domain.entities.events import KairosEvent
    from jarvis.mcp_server import handle_jsonrpc_request

    published: list[KairosEvent] = []

    class _FakeBus:
        is_configured = True

        async def publish(self, event: KairosEvent) -> KairosEvent:
            published.append(event)
            return event

        def subscribe(self, topic: str, *, vault: VaultScope = VaultScope.PERSONAL):
            raise NotImplementedError

    list_resp = await handle_jsonrpc_request(
        {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, event_bus=_FakeBus()
    )
    assert list_resp is not None
    assert list_resp["result"]["tools"][0]["name"] == "publish_kairos_notification"

    call_resp = await handle_jsonrpc_request(
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {
                "name": "publish_kairos_notification",
                "arguments": {
                    "spoken_summary": "India and New Zealand are playing the second Test.",
                    "topic": "responses",
                },
            },
        },
        event_bus=_FakeBus(),
    )
    assert call_resp is not None
    assert call_resp["result"]["isError"] is False
    assert len(published) == 1
    assert published[0].spoken_summary == "India and New Zealand are playing the second Test."


async def test_gemini_desktop_hand_dry_run_and_outbox_reply(tmp_path: Path) -> None:
    hand = MacOsGeminiDesktopHand(app_name="Gemini", data_dir=tmp_path, dry_run=True)

    result = await hand.dispatch_prompt("Add a weather tool to Jarvis", auto_submit=True)
    assert result.dispatched is True
    assert result.app_name == "Gemini"
    assert "DRY RUN" in result.message

    assert await hand.read_latest_reply() is None

    outbox = tmp_path / "personal" / "gemini_reply.txt"
    outbox.write_text("Added the weather tool and all 12 tests passed.", encoding="utf-8")
    assert await hand.read_latest_reply() == "Added the weather tool and all 12 tests passed."


async def test_gemini_desktop_hand_event_driven_wait_for_reply(tmp_path: Path) -> None:
    hand = MacOsGeminiDesktopHand(app_name="Gemini", data_dir=tmp_path, dry_run=True)
    outbox = tmp_path / "personal" / "gemini_reply.txt"

    async def _simulate_gemini_finish() -> None:
        await asyncio.sleep(0.15)
        outbox.parent.mkdir(parents=True, exist_ok=True)
        outbox.write_text("Optimization audit complete and tests pass.", encoding="utf-8")

    writer = asyncio.create_task(_simulate_gemini_finish())
    reply = await hand.wait_for_reply(timeout_seconds=5.0, vault=VaultScope.PERSONAL)
    await writer
    assert reply == "Optimization audit complete and tests pass."


async def test_gemini_desktop_hand_catches_reply_written_before_watcher_starts(tmp_path: Path) -> None:
    hand = MacOsGeminiDesktopHand(app_name="Gemini", data_dir=tmp_path, dry_run=True)
    outbox = tmp_path / "personal" / "gemini_reply.txt"
    outbox.parent.mkdir(parents=True, exist_ok=True)
    outbox.write_text("Old reply from previous task.", encoding="utf-8")

    # Dispatch records the pre-dispatch baseline snapshot
    await hand.dispatch_prompt("Check weather", new_chat=True, auto_submit=True)

    # Simulate Gemini Desktop replying BEFORE wait_for_reply() is even invoked (atomic rename)
    tmp_file = outbox.with_suffix(".tmp")
    tmp_file.write_text("New reply written before watcher attached.", encoding="utf-8")
    tmp_file.replace(outbox)

    reply = await hand.wait_for_reply(timeout_seconds=2.0, vault=VaultScope.PERSONAL)
    assert reply == "New reply written before watcher attached."


async def test_assistant_notification_listener_announces_with_tool_choice_none(tmp_path: Path) -> None:
    hand = MacOsGeminiDesktopHand(app_name="Gemini", data_dir=tmp_path, dry_run=True)
    assistant = JarvisAssistant(desktop_hand=hand)

    announced: list[tuple[str, str]] = []

    class _FakeSession:
        def generate_reply(self, *, instructions: str = "", tool_choice: str = "auto") -> None:
            announced.append((instructions, tool_choice))

    assistant.attach_session(_FakeSession())  # type: ignore[arg-type]
    await hand.dispatch_prompt("Run test", auto_submit=True)
    assistant._start_reply_notification_listener(None, timeout_seconds=3.0)

    await asyncio.sleep(0.1)
    outbox = tmp_path / "personal" / "gemini_reply.txt"
    outbox.write_text("All 25 tests passed cleanly.", encoding="utf-8")

    assert assistant._reply_watcher_task is not None
    await assistant._reply_watcher_task

    assert len(announced) == 1
    assert "All 25 tests passed cleanly." in announced[0][0]
    assert announced[0][1] == "none"


async def test_gemini_desktop_hand_wait_for_reply_times_out_cleanly(tmp_path: Path) -> None:
    hand = MacOsGeminiDesktopHand(app_name="Gemini", data_dir=tmp_path, dry_run=True)
    reply = await hand.wait_for_reply(timeout_seconds=0.25, vault=VaultScope.PERSONAL)
    assert reply is None


async def test_gemini_desktop_hand_blocks_company_vault(tmp_path: Path) -> None:
    hand = MacOsGeminiDesktopHand(app_name="Gemini", data_dir=tmp_path, dry_run=True)
    with pytest.raises(VaultBoundaryViolationError):
        await hand.dispatch_prompt("Dump company logs", vault=VaultScope.COMPANY)
    with pytest.raises(VaultBoundaryViolationError):
        await hand.wait_for_reply(timeout_seconds=0.1, vault=VaultScope.COMPANY)
