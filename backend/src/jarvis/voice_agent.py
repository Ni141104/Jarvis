import asyncio
import inspect
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from livekit import agents
from livekit.agents import Agent, AgentServer, AgentSession, RunContext, function_tool
from livekit.agents.inference import TurnDetector
from livekit.plugins import silero

from jarvis.application.use_cases.orchestrate_command import OrchestrateCommandUseCase
from jarvis.domain.gateways.protocols import DesktopHandGateway, EventBusGateway, WebSearchGateway
from jarvis.domain.value_objects.orchestration import ExecutionRoute
from jarvis.domain.value_objects.vault import VaultScope
from jarvis.infrastructure.config import get_settings
from jarvis.infrastructure.desktop.gemini_desktop_hand import MacOsGeminiDesktopHand
from jarvis.infrastructure.desktop.remote_mac_hand import RemoteMacDesktopHand
from jarvis.infrastructure.events.supabase_realtime_bus import SupabaseRealtimeEventBus
from jarvis.infrastructure.mcp.google_workspace_mcp import build_livekit_mcp_toolsets
from jarvis.infrastructure.persistence.briefing_store import JsonBriefingStore
from jarvis.infrastructure.search.gemini_search_gateway import GeminiGoogleSearchGateway

load_dotenv(".env")
load_dotenv(".env.local")

logger = logging.getLogger(__name__)


def _build_desktop_hand(
    *,
    event_bus: EventBusGateway,
) -> DesktopHandGateway:
    settings = get_settings()
    if settings.effective_is_cloud_mode:
        return RemoteMacDesktopHand(
            event_bus=event_bus,
            mac_tasks_topic=settings.supabase_mac_tasks_topic,
            app_name=settings.gemini_desktop_app_name,
        )
    return MacOsGeminiDesktopHand(
        app_name=settings.gemini_desktop_app_name,
        data_dir=settings.jarvis_data_dir,
        dry_run=settings.gemini_desktop_dry_run,
        use_realtime_bus=event_bus.is_configured,
        realtime_topic=settings.supabase_realtime_topic,
        backend_dir=settings.jarvis_repo_path / "backend",
    )


class JarvisAssistant(Agent):
    def __init__(
        self,
        *,
        extra_tools: list[Any] | None = None,
        web_search_gateway: WebSearchGateway | None = None,
        desktop_hand: DesktopHandGateway | None = None,
        orchestrator: OrchestrateCommandUseCase | None = None,
        event_bus: EventBusGateway | None = None,
        realtime_topic: str | None = None,
    ) -> None:
        settings = get_settings()
        self._web_search_gateway: WebSearchGateway = web_search_gateway or GeminiGoogleSearchGateway(
            api_key=settings.effective_google_api_key,
            model=settings.jarvis_google_search_model,
        )
        self._event_bus: EventBusGateway = event_bus or SupabaseRealtimeEventBus(
            supabase_url=settings.supabase_url,
            api_key=settings.effective_supabase_key,
            table=settings.supabase_realtime_table,
        )
        self._realtime_topic = realtime_topic or settings.supabase_realtime_topic
        self._desktop_hand: DesktopHandGateway = desktop_hand or _build_desktop_hand(
            event_bus=self._event_bus
        )
        self._orchestrator = orchestrator or OrchestrateCommandUseCase(
            repo_path=str(settings.jarvis_repo_path)
        )
        self._agent_session: AgentSession | None = None
        self._reply_watcher_task: asyncio.Task[None] | None = None
        self._realtime_sub_task: asyncio.Task[None] | None = None
        super().__init__(
            instructions=(
                "You are Kairos (JARVIS), Nikhil's personal AI assistant running on Cloud Kairos, "
                "his MacBook Edge Worker, and Nothing Intelligence on his Nothing Phone 3a Lite. "
                "Speak naturally, warmly, and concisely—like a sharp human friend and collaborator. "
                "Keep spoken replies to 1-3 short sentences unless asked to read a full briefing, "
                "and avoid markdown bullets or raw URLs when speaking. "
                "Always call route_and_execute for actionable user requests so your orchestrator "
                "routes each use case cleanly: "
                "(1) If the task requires live Google Web Search, route_and_execute opens a new "
                "Gemini Desktop chat (locally or via the Mac Edge Worker relay); "
                "(2) If the task involves coding, Jarvis self-upgrades, or deep synthesis, "
                "route_and_execute dispatches it to Gemini Desktop in the active project chat; "
                "(3) If the task requires Google Workspace (Gmail, Calendar, Drive, Docs, Sheets, "
                "or Tasks), use your connected Google Workspace MCP tools directly; "
                "(4) For morning briefings or quick notes, use your local vault tools. "
                "Whenever a task finishes and publishes to Supabase Realtime (or the local outbox), "
                "Kairos announces the spoken summary automatically."
            ),
            tools=list(extra_tools or []),
        )

    def attach_session(self, session: AgentSession) -> None:
        """Bind the active LiveKit AgentSession so background notifications always deliver."""
        self._agent_session = session

    async def _speak_summary(self, summary: str, *, source: str) -> None:
        target_session = self._agent_session
        if not summary or target_session is None:
            return
        speech_handle = target_session.generate_reply(
            instructions=(
                f"An update just arrived from {source}. Speak this summary directly and "
                f"naturally to Nikhil in 1-2 short sentences without calling any tools: {summary}"
            ),
            tool_choice="none",
        )
        if inspect.isawaitable(speech_handle):
            await speech_handle

    def start_realtime_event_subscriber(self) -> None:
        """Start one persistent Supabase Realtime topic subscriber for this voice session."""
        if not self._event_bus.is_configured:
            return
        if self._realtime_sub_task and not self._realtime_sub_task.done():
            return

        async def _consume_events() -> None:
            try:
                async for event in self._event_bus.subscribe(
                    self._realtime_topic, vault=VaultScope.PERSONAL
                ):
                    await self._speak_summary(event.spoken_summary, source=event.source)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("Supabase Realtime subscriber stopped with error: %s", exc)

        self._realtime_sub_task = asyncio.create_task(_consume_events())

    def _start_reply_notification_listener(
        self,
        session: AgentSession | None,
        *,
        timeout_seconds: float = 300.0,
    ) -> None:
        """Start an OS event-driven fallback listener when Supabase Realtime isn't configured."""
        if session is not None and self._agent_session is None:
            self._agent_session = session
        if self._reply_watcher_task and not self._reply_watcher_task.done():
            self._reply_watcher_task.cancel()

        async def _listen_and_announce() -> None:
            try:
                reply = await self._desktop_hand.wait_for_reply(
                    timeout_seconds=timeout_seconds,
                    vault=VaultScope.PERSONAL,
                )
                if reply:
                    await self._speak_summary(reply, source="Gemini Desktop")
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("Gemini Desktop notification listener failed: %s", exc)

        self._reply_watcher_task = asyncio.create_task(_listen_and_announce())

    async def close_background_tasks(self) -> None:
        tasks = [
            task
            for task in (self._reply_watcher_task, self._realtime_sub_task)
            if task and not task.done()
        ]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    @function_tool()
    async def route_and_execute(
        self,
        context: RunContext,
        instruction: str,
        new_chat: bool = False,
        confirmed: bool = False,
    ) -> str:
        """Orchestrate a user instruction across Gemini Desktop (local or Cloud-to-Mac Relay), Workspace MCP, or local vault."""
        settings = get_settings()
        decision = self._orchestrator.decide(instruction, vault=VaultScope.PERSONAL)

        if decision.route == ExecutionRoute.GEMINI_DESKTOP:
            if decision.requires_confirmation and not confirmed:
                return (
                    "That request includes a sensitive or destructive action like pushing to Git "
                    "or deleting data. Ask Nikhil to confirm before calling route_and_execute "
                    "again with confirmed=true."
                )
            dispatch = await self._desktop_hand.dispatch_prompt(
                decision.refined_prompt,
                new_chat=new_chat or decision.open_new_chat,
                auto_submit=settings.gemini_desktop_auto_submit,
                expect_reply_file=True,
                vault=VaultScope.PERSONAL,
            )
            if dispatch.dispatched and not self._event_bus.is_configured:
                self._start_reply_notification_listener(getattr(context, "session", None))
            return f"{dispatch.message} I'll let you know automatically as soon as Gemini Desktop finishes."

        if decision.route == ExecutionRoute.WORKSPACE_MCP:
            return (
                "ROUTE=WORKSPACE_MCP. Handle this directly using your connected Google Workspace "
                f"MCP tools (Gmail, Calendar, Drive, Docs, Tasks) for: {decision.refined_prompt}"
            )

        if decision.route == ExecutionRoute.GOOGLE_SEARCH:
            result = await self._web_search_gateway.search(
                decision.refined_prompt, vault=VaultScope.PERSONAL
            )
            return result.to_spoken_summary()

        return (
            "ROUTE=LOCAL_VAULT. Use read_morning_newspaper or save_quick_note to handle: "
            f"{decision.refined_prompt}"
        )

    @function_tool()
    async def send_to_gemini_desktop(
        self,
        context: RunContext,
        prompt: str,
        new_chat: bool = False,
        auto_submit: bool = True,
    ) -> str:
        """Directly dispatch a prompt to Gemini Desktop (locally on Mac or over the Mac Relay)."""
        dispatch = await self._desktop_hand.dispatch_prompt(
            prompt,
            new_chat=new_chat,
            auto_submit=auto_submit,
            expect_reply_file=True,
            vault=VaultScope.PERSONAL,
        )
        if dispatch.dispatched and not self._event_bus.is_configured:
            self._start_reply_notification_listener(getattr(context, "session", None))
        return f"{dispatch.message} I'll announce the summary as soon as it finishes."

    @function_tool()
    async def read_gemini_desktop_reply(self, context: RunContext) -> str:
        """Read the latest concise spoken summary written back by Gemini Desktop."""
        reply = await self._desktop_hand.read_latest_reply(vault=VaultScope.PERSONAL)
        if not reply:
            return "Gemini Desktop hasn't written a reply summary to the outbox yet."
        return reply

    @function_tool()
    async def read_morning_newspaper(self, context: RunContext) -> str:
        """Read the latest morning newspaper briefing saved in the personal vault."""
        settings = get_settings()
        store = JsonBriefingStore(settings.jarvis_data_dir)
        briefing = await store.get_latest()
        if briefing is None:
            return (
                "No morning newspaper has been published to your Jarvis backend yet. "
                "Publish one to /api/v1/briefings first."
            )
        return briefing.to_spoken_summary()

    @function_tool()
    async def save_quick_note(self, context: RunContext, note: str) -> str:
        """Save a quick personal note or idea to the personal vault without blocking the event loop."""
        settings = get_settings()
        notes_dir = Path(settings.jarvis_data_dir) / VaultScope.PERSONAL.value
        notes_file = notes_dir / "quick_notes.md"
        timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        cleaned = note.strip()

        def _append_note() -> None:
            notes_dir.mkdir(parents=True, exist_ok=True)
            with notes_file.open("a", encoding="utf-8") as fh:
                fh.write(f"- [{timestamp}] {cleaned}\n")

        await asyncio.to_thread(_append_note)
        return f"Saved your note: {cleaned}"

    @function_tool()
    async def google_search(self, context: RunContext, query: str) -> str:
        """Fallback direct Google Search API tool (prefer route_and_execute -> Gemini Desktop)."""
        result = await self._web_search_gateway.search(query, vault=VaultScope.PERSONAL)
        return result.to_spoken_summary()


server = AgentServer()


@server.rtc_session(agent_name="jarvis-voice")
async def jarvis_session(ctx: agents.JobContext) -> None:
    settings = get_settings()
    mcp_toolsets = await build_livekit_mcp_toolsets(settings, vault=VaultScope.PERSONAL)
    search_gateway = GeminiGoogleSearchGateway(
        api_key=settings.effective_google_api_key,
        model=settings.jarvis_google_search_model,
    )
    event_bus = SupabaseRealtimeEventBus(
        supabase_url=settings.supabase_url,
        api_key=settings.effective_supabase_key,
        table=settings.supabase_realtime_table,
    )
    desktop_hand = _build_desktop_hand(event_bus=event_bus)
    orchestrator = OrchestrateCommandUseCase(repo_path=str(settings.jarvis_repo_path))
    assistant = JarvisAssistant(
        extra_tools=mcp_toolsets,
        web_search_gateway=search_gateway,
        desktop_hand=desktop_hand,
        orchestrator=orchestrator,
        event_bus=event_bus,
        realtime_topic=settings.supabase_realtime_topic,
    )

    session = AgentSession(
        stt=settings.jarvis_stt_model,
        llm=settings.jarvis_llm_model,
        tts=settings.jarvis_tts_model,
        vad=silero.VAD.load(),
        turn_detection=TurnDetector(),
    )
    assistant.attach_session(session)
    assistant.start_realtime_event_subscriber()

    ctx.add_shutdown_callback(assistant.close_background_tasks)

    await session.start(room=ctx.room, agent=assistant)

    await session.generate_reply(
        instructions=(
            "Greet Nikhil briefly and naturally as Kairos, and let him know your orchestrator "
            "is ready to use Google Workspace MCP for Workspace tasks and Gemini Desktop for "
            "live Google Web Search or coding."
        )
    )


if __name__ == "__main__":
    agents.cli.run_app(server)
