import asyncio
import inspect
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from livekit import agents
from livekit.agents import Agent, AgentServer, AgentSession, RunContext, function_tool, inference, room_io
from livekit.agents.inference import TurnDetector
from livekit.plugins import silero

try:
    from livekit.plugins import noise_cancellation
except ImportError:  # pragma: no cover - installed in LiveKit Cloud Docker image
    noise_cancellation = None

from jarvis.application.use_cases.orchestrate_command import OrchestrateCommandUseCase
from jarvis.domain.entities.events import KairosEvent
from jarvis.domain.gateways.protocols import DesktopHandGateway, EventBusGateway, WebSearchGateway
from jarvis.domain.value_objects.architecture import parse_and_normalize_blueprint
from jarvis.domain.value_objects.orchestration import ExecutionRoute
from jarvis.domain.value_objects.vault import VaultScope
from jarvis.infrastructure.config import get_settings
from jarvis.infrastructure.desktop.antigravity_cli_hand import AntigravityCliHand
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
    if settings.jarvis_mac_runner == "antigravity_cli":
        return AntigravityCliHand(
            cli_bin=settings.antigravity_cli_bin,
            repo_path=settings.jarvis_repo_path,
            mode=settings.antigravity_cli_mode,
            realtime_topic=settings.supabase_realtime_topic,
            timeout_seconds=settings.antigravity_cli_timeout_seconds,
            dry_run=settings.gemini_desktop_dry_run,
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
        self._room: Any | None = None
        self._reply_watcher_task: asyncio.Task[None] | None = None
        self._realtime_sub_task: asyncio.Task[None] | None = None
        self._background_dispatch_tasks: set[asyncio.Task[None]] = set()
        self._latest_pending_release: dict[str, Any] | None = None
        super().__init__(
            instructions=(
                "You are Kairos (JARVIS), Nikhil's personal AI assistant running on his MacBook and "
                "Nothing Phone 3a Lite. Speak naturally, warmly, and concisely—like a sharp "
                "human friend and collaborator. Keep spoken replies to 1-3 short sentences unless "
                "asked to read a full briefing, and avoid markdown bullets or raw URLs when speaking. "
                "Follow this strict 3-tier routing guardrail: "
                "TIER 1 (Simple Q&A, quick explanations, status checks, or casual chat): Answer directly "
                "in voice with NO tool calls and NEVER generate an architecture blueprint. "
                "TIER 2 (Actionable coding, self-healing, web search, Google Workspace, or vault tasks): Call "
                "route_and_execute so your orchestrator routes each task cleanly—if it dispatches "
                "asynchronously to Antigravity, tell Nikhil briefly you're on it and NEVER immediately "
                "call read_gemini_desktop_reply because results arrive over Supabase Realtime; for "
                "Workspace tasks use your connected MCP tools; for briefings/notes use local vault tools. "
                "DIRECT GIT PUSH & DEPLOY: When a prepared commit is ready or Nikhil asks to push "
                "changes to GitHub (and optionally deploy LiveKit), ALWAYS confirm the commit/branch "
                "with him first if he hasn't just explicitly confirmed, then call approve_and_push_release "
                "with confirmed=true so the MacBook Relay pushes deterministically without bouncing "
                "back through Antigravity. "
                "TIER 3 (Holographic Architect Studio): Call design_architecture_blueprint ONLY when "
                "Nikhil explicitly asks to architect a system, design a new multi-step feature flow, "
                "compare architectural trade-offs/options, or says 'show me the flow', 'project the "
                "blueprint', or 'architect mode'. For borderline technical questions, give a brief "
                "2-sentence voice answer first and ask if he wants a visual blueprint on screen. "
                "If he says 'just tell me quickly', stay voice-only."
            ),
            tools=list(extra_tools or []),
        )

    def attach_session(self, session: AgentSession) -> None:
        """Bind the active LiveKit AgentSession so background notifications always deliver."""
        self._agent_session = session

    def attach_room(self, room: Any) -> None:
        """Bind the active LiveKit Room so live pipeline checkpoints stream to the mobile HUD."""
        self._room = room

    async def _emit_hud_event(self, payload: dict[str, Any]) -> None:
        """Publish a lightweight JSON telemetry packet to Nothing Intelligence over LiveKit DataChannel."""
        room = self._room
        local_participant = getattr(room, "local_participant", None) if room is not None else None
        if local_participant is None:
            return
        try:
            raw = json.dumps(payload).encode("utf-8")
            await local_participant.publish_data(raw, reliable=True, topic="kairos-hud")
        except Exception as exc:
            logger.debug("Could not publish HUD telemetry event: %s", exc)

    async def _speak_summary(self, summary: str, *, source: str) -> None:
        target_session = self._agent_session
        cleaned = (summary or "").strip()
        if not cleaned or target_session is None:
            return
        try:
            if hasattr(target_session, "say"):
                speech_handle = target_session.say(
                    cleaned,
                    allow_interruptions=True,
                    add_to_chat_ctx=True,
                )
            else:
                speech_handle = target_session.generate_reply(
                    instructions=(
                        f"An update just arrived from {source}. Speak this summary directly and "
                        f"naturally to Nikhil in 1-2 short sentences without calling any tools: {cleaned}"
                    ),
                    tool_choice="none",
                )
            if inspect.isawaitable(speech_handle):
                await speech_handle
        except RuntimeError as exc:
            logger.info("Skipping spoken summary because voice session already closed: %s", exc)
        except Exception as exc:
            logger.warning("Failed to speak summary from %s: %s", source, exc)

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
                    try:
                        pending_release = self._extract_pending_release(event.full_body)
                        if pending_release is not None:
                            self._latest_pending_release = pending_release
                            await self._emit_hud_event(
                                {
                                    "type": "release_ready",
                                    "release": pending_release,
                                    "spoken_summary": event.spoken_summary,
                                }
                            )
                        await self._emit_hud_event(
                            {
                                "type": "task_completed",
                                "source": event.source,
                                "spoken_summary": event.spoken_summary,
                                "full_body": event.full_body or event.spoken_summary,
                                "correlation_id": event.correlation_id or event.id,
                            }
                        )
                        await self._speak_summary(event.spoken_summary, source=event.source)
                    except asyncio.CancelledError:
                        raise
                    except Exception as exc:
                        logger.warning("Error delivering Realtime event %s: %s", event.id, exc)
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

    def _spawn_background_dispatch(
        self,
        *,
        prompt: str,
        new_chat: bool,
        auto_submit: bool,
    ) -> None:
        """Run long-running Antigravity CLI dispatches in the background so voice never blocks."""
        async def _run() -> None:
            try:
                dispatch = await self._desktop_hand.dispatch_prompt(
                    prompt,
                    new_chat=new_chat,
                    auto_submit=auto_submit,
                    expect_reply_file=True,
                    vault=VaultScope.PERSONAL,
                )
                if not dispatch.dispatched:
                    logger.warning("Background dispatch failed: %s", dispatch.message)
                    await self._speak_summary(
                        f"I couldn't complete that background task: {dispatch.message}",
                        source="Kairos",
                    )
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("Background dispatch crashed: %s", exc)

        task = asyncio.create_task(_run())
        self._background_dispatch_tasks.add(task)
        task.add_done_callback(self._background_dispatch_tasks.discard)

    async def close_background_tasks(self) -> None:
        tasks = [
            task
            for task in (
                self._reply_watcher_task,
                self._realtime_sub_task,
                *self._background_dispatch_tasks,
            )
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
        """Orchestrate a user instruction across Antigravity/Gemini Desktop, Workspace MCP, or local vault."""
        settings = get_settings()
        decision = self._orchestrator.decide(instruction, vault=VaultScope.PERSONAL)

        if decision.route == ExecutionRoute.GEMINI_DESKTOP:
            if decision.requires_confirmation and not confirmed:
                await self._emit_hud_event(
                    {
                        "type": "task_gate",
                        "instruction": instruction,
                        "route": decision.route.value,
                        "prompt": decision.refined_prompt,
                        "detail": "Confirmation required for sensitive/destructive action.",
                    }
                )
                return (
                    "That request includes a sensitive or destructive action like pushing to Git "
                    "or deleting data. Ask Nikhil to confirm before calling route_and_execute "
                    "again with confirmed=true."
                )

            # Never block the live voice turn for long-running headless Antigravity CLI runs
            if isinstance(self._desktop_hand, AntigravityCliHand):
                self._spawn_background_dispatch(
                    prompt=decision.refined_prompt,
                    new_chat=new_chat or decision.open_new_chat,
                    auto_submit=settings.gemini_desktop_auto_submit,
                )
                await self._emit_hud_event(
                    {
                        "type": "task_dispatched",
                        "instruction": instruction,
                        "route": decision.route.value,
                        "prompt": decision.refined_prompt,
                        "detail": "Dispatched to Antigravity CLI in background.",
                    }
                )
                return (
                    "Dispatched to Antigravity in the background. Tell Nikhil briefly that you're "
                    "working on it and will share the result automatically as soon as it arrives."
                )

            dispatch = await self._desktop_hand.dispatch_prompt(
                decision.refined_prompt,
                new_chat=new_chat or decision.open_new_chat,
                auto_submit=settings.gemini_desktop_auto_submit,
                expect_reply_file=True,
                vault=VaultScope.PERSONAL,
            )
            await self._emit_hud_event(
                {
                    "type": "task_dispatched",
                    "instruction": instruction,
                    "route": decision.route.value,
                    "prompt": decision.refined_prompt,
                    "detail": dispatch.message,
                }
            )
            if dispatch.dispatched and not self._event_bus.is_configured:
                self._start_reply_notification_listener(getattr(context, "session", None))
            return (
                f"{dispatch.message} Tell Nikhil you're on it and will speak the answer "
                "automatically when it finishes."
            )

        if decision.route == ExecutionRoute.WORKSPACE_MCP:
            await self._emit_hud_event(
                {
                    "type": "task_routed",
                    "instruction": instruction,
                    "route": decision.route.value,
                    "prompt": decision.refined_prompt,
                    "detail": "Executing via Google Workspace MCP tools.",
                }
            )
            return (
                "ROUTE=WORKSPACE_MCP. Handle this directly using your connected Google Workspace "
                f"MCP tools (Gmail, Calendar, Drive, Docs, Tasks) for: {decision.refined_prompt}"
            )

        if decision.route == ExecutionRoute.GOOGLE_SEARCH:
            result = await self._web_search_gateway.search(
                decision.refined_prompt, vault=VaultScope.PERSONAL
            )
            await self._emit_hud_event(
                {
                    "type": "task_completed",
                    "source": "google_search",
                    "instruction": instruction,
                    "route": decision.route.value,
                    "spoken_summary": result.to_spoken_summary(),
                    "full_body": result.to_spoken_summary(),
                }
            )
            return result.to_spoken_summary()

        await self._emit_hud_event(
            {
                "type": "task_routed",
                "instruction": instruction,
                "route": decision.route.value,
                "prompt": decision.refined_prompt,
                "detail": "Handling via Personal Local Vault.",
            }
        )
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
        """Directly dispatch a prompt to Antigravity CLI / Gemini Desktop."""
        if isinstance(self._desktop_hand, AntigravityCliHand):
            self._spawn_background_dispatch(
                prompt=prompt,
                new_chat=new_chat,
                auto_submit=auto_submit,
            )
            return "Dispatched to Antigravity in the background; I'll announce the summary as soon as it arrives."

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
        """Read the latest spoken summary only when using legacy local outbox mode."""
        if self._event_bus.is_configured or isinstance(self._desktop_hand, AntigravityCliHand):
            return (
                "Supabase Realtime is active, so new replies are delivered automatically without "
                "reading local files. Wait for the live update."
            )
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
    async def design_architecture_blueprint(
        self,
        context: RunContext,
        title: str,
        summary: str,
        nodes_json: str,
        edges_json: str,
        decisions_json: str,
        phases_json: str,
        implementation_prompt: str = "",
        blueprint_id: str = "",
    ) -> str:
        """Project an interactive Holographic Architect Studio blueprint (flow graph, ADR options, and build plan) onto Nikhil's Nothing Phone. ONLY call for explicit system architecture, new feature flow design, or multi-option trade-off requests—NEVER for simple questions or single-step tasks."""
        blueprint = parse_and_normalize_blueprint(
            title=title,
            summary=summary,
            nodes_raw=nodes_json,
            edges_raw=edges_json,
            decisions_raw=decisions_json,
            phases_raw=phases_json,
            implementation_prompt=implementation_prompt,
            blueprint_id=blueprint_id,
        )
        await self._emit_hud_event(
            {
                "type": "blueprint_created",
                "blueprint": blueprint.model_dump(),
            }
        )
        rec = next((d.title for d in blueprint.decisions if d.recommended), "")
        rec_note = f" Recommended option: {rec}." if rec else ""
        return (
            f"Projected Holographic Architect Studio blueprint '{blueprint.title}' "
            f"({blueprint.blueprint_id}) with {len(blueprint.nodes)} nodes, "
            f"{len(blueprint.decisions)} decision options, and {len(blueprint.phases)} build phases."
            f"{rec_note} Summarize the recommendation for Nikhil in 2 short sentences and let him "
            "know he can inspect the flow, switch options, or tap Build This In Repo on his phone."
        )

    @staticmethod
    def _extract_pending_release(full_body: str) -> dict[str, Any] | None:
        raw = (full_body or "").strip()
        if not raw.startswith("{"):
            return None
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            return None
        if isinstance(parsed, dict) and parsed.get("type") == "pending_release":
            return parsed
        return None

    @function_tool()
    async def approve_and_push_release(
        self,
        context: RunContext,
        commit_sha: str = "",
        branch: str = "main",
        deploy_livekit: bool = False,
        confirmed: bool = False,
    ) -> str:
        """Directly trigger deterministic `git push` (and optional `lk agent deploy`) on Nikhil's MacBook after his explicit confirmation."""
        pending = self._latest_pending_release or {}
        target_sha = commit_sha.strip() or str(pending.get("commit_sha", "")).strip()
        target_branch = branch.strip() or str(pending.get("branch", "main")).strip() or "main"
        should_deploy_lk = bool(deploy_livekit or pending.get("deploy_livekit", False))

        if not confirmed:
            sha_note = f" commit {target_sha}" if target_sha else " the latest local commit"
            deploy_note = " and deploy the LiveKit voice agent" if should_deploy_lk else ""
            await self._emit_hud_event(
                {
                    "type": "task_gate",
                    "instruction": f"Push{sha_note} to {target_branch}{deploy_note}",
                    "route": "git_push_deploy",
                    "detail": "Awaiting Nikhil's explicit confirmation before pushing.",
                }
            )
            return (
                f"Confirmation required before pushing{sha_note} to {target_branch}{deploy_note}. "
                "Ask Nikhil to confirm, then call approve_and_push_release again with confirmed=true."
            )

        if not self._event_bus.is_configured:
            return (
                "Supabase Realtime is not configured, so I cannot send the push command to "
                "your MacBook Edge Worker."
            )

        settings = get_settings()
        payload = {
            "action": "git_push_deploy",
            "commit_sha": target_sha,
            "branch": target_branch,
            "deploy_livekit": should_deploy_lk,
            "approved_by": "nikhil_voice",
        }
        published = await self._event_bus.publish(
            KairosEvent(
                topic=settings.supabase_mac_tasks_topic,
                source="kairos_voice",
                spoken_summary=(
                    f"Approved git push for {target_sha or 'HEAD'} on {target_branch}"
                    + (" + LiveKit deploy" if should_deploy_lk else "")
                ),
                full_body=json.dumps(payload, ensure_ascii=False),
                vault=VaultScope.PERSONAL,
            )
        )
        self._latest_pending_release = None
        await self._emit_hud_event(
            {
                "type": "task_dispatched",
                "instruction": f"Push {target_sha or 'HEAD'} to {target_branch}",
                "route": "git_push_deploy",
                "detail": f"Deterministic push queued (event {published.id[:8]}).",
            }
        )
        deploy_note = " and deploy LiveKit" if should_deploy_lk else ""
        return (
            f"Sent deterministic push command for {target_sha or 'HEAD'} to {target_branch}{deploy_note} "
            "to your MacBook Relay. Tell Nikhil briefly that you're pushing now and will confirm once it finishes."
        )

    @function_tool()
    async def google_search(self, context: RunContext, query: str) -> str:
        """Fallback direct Google Search API tool (prefer route_and_execute)."""
        result = await self._web_search_gateway.search(query, vault=VaultScope.PERSONAL)
        return result.to_spoken_summary()


_CACHED_VAD: Any | None = None


def build_focused_vad() -> Any:
    """Load a cached Silero VAD tuned to ignore distant background chatter and ambient pops."""
    global _CACHED_VAD
    if _CACHED_VAD is None:
        _CACHED_VAD = silero.VAD.load(
            activation_threshold=0.62,
            min_speech_duration=0.12,
            min_silence_duration=0.45,
        )
    return _CACHED_VAD


def build_voice_room_options() -> room_io.RoomOptions:
    """Enable LiveKit Cloud Background Voice Cancellation (BVC) when available to isolate primary speaker."""
    audio_input = (
        room_io.AudioInputOptions(noise_cancellation=noise_cancellation.BVC())
        if noise_cancellation is not None
        else room_io.AudioInputOptions()
    )
    return room_io.RoomOptions(audio_input=audio_input)


def build_tts_engine(settings: Any) -> Any:
    """Build LiveKit Inference TTS with calibrated speaking speed for clear English comprehension."""
    raw_model = str(settings.jarvis_tts_model or "").strip()
    speed = max(0.6, min(1.5, float(getattr(settings, "jarvis_tts_speed", 0.88))))
    if raw_model.startswith("cartesia/"):
        model_id, _, voice_id = raw_model.partition(":")
        kwargs: dict[str, Any] = {
            "language": "en",
            "extra_kwargs": {"speed": speed},
        }
        if voice_id:
            kwargs["voice"] = voice_id
        return inference.TTS(model_id, **kwargs)
    return raw_model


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
        tts=build_tts_engine(settings),
        vad=build_focused_vad(),
        turn_detection=TurnDetector(),
        preemptive_generation=True,
        min_endpointing_delay=0.45,
        max_endpointing_delay=2.5,
        min_interruption_duration=0.6,
        min_interruption_words=2,
        false_interruption_timeout=1.5,
        resume_false_interruption=True,
    )
    assistant.attach_session(session)
    assistant.attach_room(ctx.room)

    ctx.add_shutdown_callback(assistant.close_background_tasks)

    await session.start(
        room=ctx.room,
        agent=assistant,
        room_options=build_voice_room_options(),
    )
    assistant.start_realtime_event_subscriber()

    await session.generate_reply(
        instructions=(
            "Greet Nikhil briefly and naturally as Kairos, and let him know you're ready to talk "
            "and handle Workspace or background tasks."
        )
    )


if __name__ == "__main__":
    agents.cli.run_app(server)
