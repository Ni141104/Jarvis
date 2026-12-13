"""Outbound-only Mac Edge Worker for Cloud Kairos.

Subscribes to Supabase Realtime `topic="mac_tasks"` (no open ports, no ngrok,
no Gemini API key needed). Supports:
- `action="git_push_deploy"`: Deterministic git push (and optional `lk agent deploy`)
  triggered ONLY after Nikhil explicitly confirms a release via Kairos (zero LLM involved).
- `antigravity_cli` (default): Runs headless `agy -p` with `.antigravity/settings.json`
  so Antigravity calls `kairos-supabase-notifier` and `kairos-ops` MCP tools directly.
- `gemini_desktop`: Fallback AppleScript/pbcopy runner for the consumer Gemini app.

Run locally:
    cd /Users/nikhilprajapati/Desktop/Jarvis/backend
    .venv/bin/python -m jarvis.mac_relay_worker
"""

from __future__ import annotations

import asyncio
import json
import logging
import signal
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from jarvis.domain.entities.events import KairosEvent
from jarvis.domain.gateways.protocols import DesktopHandGateway, EventBusGateway
from jarvis.domain.value_objects.vault import VaultScope
from jarvis.infrastructure.config import get_settings
from jarvis.infrastructure.desktop.antigravity_cli_hand import AntigravityCliHand
from jarvis.infrastructure.desktop.gemini_desktop_hand import MacOsGeminiDesktopHand
from jarvis.infrastructure.events.supabase_realtime_bus import SupabaseRealtimeEventBus
from jarvis.infrastructure.ops.release_ops import execute_git_push_and_deploy

load_dotenv(".env")
load_dotenv(".env.local")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("jarvis.mac_relay_worker")


def parse_mac_task_payload(event: KairosEvent) -> dict[str, Any]:
    """Extract structured execution parameters from a mac_tasks KairosEvent."""
    raw_body = (event.full_body or "").strip()
    if raw_body:
        try:
            parsed = json.loads(raw_body)
            if isinstance(parsed, dict):
                action = str(parsed.get("action", "gemini_desktop")).strip() or "gemini_desktop"
                if action == "git_push_deploy":
                    return {
                        "action": "git_push_deploy",
                        "commit_sha": str(parsed.get("commit_sha", "")).strip(),
                        "branch": str(parsed.get("branch", "main")).strip() or "main",
                        "deploy_livekit": bool(parsed.get("deploy_livekit", False)),
                        "approved_by": str(parsed.get("approved_by", "nikhil_voice")).strip(),
                    }
                if parsed.get("prompt"):
                    return {
                        "action": action,
                        "prompt": str(parsed["prompt"]).strip(),
                        "new_chat": bool(parsed.get("new_chat", False)),
                        "auto_submit": bool(parsed.get("auto_submit", True)),
                        "expect_reply_file": bool(parsed.get("expect_reply_file", True)),
                    }
        except json.JSONDecodeError:
            pass

    return {
        "action": "gemini_desktop",
        "prompt": (raw_body or event.spoken_summary).strip(),
        "new_chat": False,
        "auto_submit": True,
        "expect_reply_file": True,
    }


async def process_mac_task_event(
    event: KairosEvent,
    *,
    desktop_hand: DesktopHandGateway,
    event_bus: EventBusGateway,
    responses_topic: str = "responses",
    relay_file_outbox_to_bus: bool = False,
    repo_path: Path | None = None,
) -> bool:
    """Execute one mac_tasks event locally on macOS and publish errors/results back."""
    task = parse_mac_task_payload(event)

    if task.get("action") == "git_push_deploy":
        target_repo = repo_path or get_settings().jarvis_repo_path
        logger.info(
            "Executing deterministic git_push_deploy for event %s (sha=%s, branch=%s, deploy_livekit=%s)",
            event.id[:8],
            task.get("commit_sha") or "HEAD",
            task.get("branch"),
            task.get("deploy_livekit"),
        )
        result = await execute_git_push_and_deploy(
            repo_path=target_repo,
            commit_sha=str(task.get("commit_sha", "")),
            branch=str(task.get("branch", "main")),
            deploy_livekit=bool(task.get("deploy_livekit", False)),
            vault=VaultScope.PERSONAL,
        )
        await event_bus.publish(
            KairosEvent(
                topic=responses_topic,
                source="mac_relay_worker",
                correlation_id=event.id,
                spoken_summary=str(result.get("spoken_summary") or "Release command finished."),
                full_body=json.dumps(result, ensure_ascii=False),
                vault=VaultScope.PERSONAL,
            )
        )
        return bool(result.get("ok", False))

    prompt = task.get("prompt", "")
    if not prompt:
        logger.warning("Ignoring empty mac_tasks event %s", event.id)
        return False

    logger.info(
        "Executing mac_tasks event %s (new_chat=%s, auto_submit=%s)",
        event.id[:8],
        task["new_chat"],
        task["auto_submit"],
    )
    dispatch = await desktop_hand.dispatch_prompt(
        prompt,
        new_chat=task["new_chat"],
        auto_submit=task["auto_submit"],
        expect_reply_file=task["expect_reply_file"],
        vault=VaultScope.PERSONAL,
    )

    if not dispatch.dispatched:
        logger.error("mac_tasks event %s failed: %s", event.id[:8], dispatch.message)
        await event_bus.publish(
            KairosEvent(
                topic=responses_topic,
                source="mac_relay_worker",
                correlation_id=event.id,
                spoken_summary=f"MacBook relay failed: {dispatch.message}",
                full_body=dispatch.message,
                vault=VaultScope.PERSONAL,
            )
        )
        return False

    logger.info(
        "mac_tasks event %s finished via %s: %s",
        event.id[:8],
        dispatch.app_name,
        dispatch.message[:160],
    )

    if relay_file_outbox_to_bus and task["expect_reply_file"]:
        reply = await desktop_hand.wait_for_reply(timeout_seconds=240.0, vault=VaultScope.PERSONAL)
        if reply:
            await event_bus.publish(
                KairosEvent(
                    topic=responses_topic,
                    source="gemini_desktop",
                    correlation_id=event.id,
                    spoken_summary=reply,
                    full_body=reply,
                    vault=VaultScope.PERSONAL,
                )
            )
    return True


async def run_mac_relay_worker() -> None:
    settings = get_settings()
    event_bus = SupabaseRealtimeEventBus(
        supabase_url=settings.supabase_url,
        api_key=settings.effective_supabase_key,
        table=settings.supabase_realtime_table,
    )
    if not event_bus.is_configured:
        raise RuntimeError(
            "Supabase Realtime is not configured. Set SUPABASE_URL and SUPABASE_SECRET_KEY in backend/.env."
        )

    use_antigravity = settings.jarvis_mac_runner == "antigravity_cli"
    desktop_hand: DesktopHandGateway
    if use_antigravity:
        desktop_hand = AntigravityCliHand(
            cli_bin=settings.antigravity_cli_bin,
            repo_path=settings.jarvis_repo_path,
            mode=settings.antigravity_cli_mode,
            realtime_topic=settings.supabase_realtime_topic,
            timeout_seconds=settings.antigravity_cli_timeout_seconds,
            dry_run=settings.gemini_desktop_dry_run,
        )
    else:
        desktop_hand = MacOsGeminiDesktopHand(
            app_name=settings.gemini_desktop_app_name,
            data_dir=settings.jarvis_data_dir,
            dry_run=settings.gemini_desktop_dry_run,
            use_realtime_bus=False,
            realtime_topic=settings.supabase_realtime_topic,
            backend_dir=settings.jarvis_repo_path / "backend",
        )

    try:
        await event_bus.publish(
            KairosEvent(
                topic=settings.supabase_mac_status_topic,
                source="mac_relay_worker",
                spoken_summary=f"MacBook Edge Worker is online (runner={settings.jarvis_mac_runner}).",
                vault=VaultScope.PERSONAL,
            )
        )
    except Exception as exc:
        logger.warning("Could not publish startup heartbeat: %s", exc)

    logger.info(
        "Mac Edge Worker subscribed to Supabase Realtime topic '%s' (runner='%s')",
        settings.supabase_mac_tasks_topic,
        settings.jarvis_mac_runner,
    )

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except NotImplementedError:
            pass

    async def _consume() -> None:
        async for event in event_bus.subscribe(
            settings.supabase_mac_tasks_topic, vault=VaultScope.PERSONAL
        ):
            asyncio.create_task(
                process_mac_task_event(
                    event,
                    desktop_hand=desktop_hand,
                    event_bus=event_bus,
                    responses_topic=settings.supabase_realtime_topic,
                    relay_file_outbox_to_bus=not use_antigravity,
                    repo_path=settings.jarvis_repo_path,
                )
            )

    consumer = asyncio.create_task(_consume())
    await stop_event.wait()
    consumer.cancel()
    await asyncio.gather(consumer, return_exceptions=True)
    logger.info("Mac Edge Worker shut down cleanly.")


if __name__ == "__main__":
    asyncio.run(run_mac_relay_worker())
