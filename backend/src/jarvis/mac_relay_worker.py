"""Outbound-only Mac Edge Worker for Cloud Kairos.

Subscribes to Supabase Realtime `topic="mac_tasks"` (no open ports, no ngrok,
no Gemini API key needed). Whenever Cloud Kairos or Nothing Intelligence
dispatches a task, this worker runs `MacOsGeminiDesktopHand` (AppleScript/pbcopy)
on your MacBook and publishes status or replies back to `topic="responses"`.

Run locally:
    cd /Users/nikhilprajapati/Desktop/Jarvis/backend
    .venv/bin/python -m jarvis.mac_relay_worker
"""

from __future__ import annotations

import asyncio
import json
import logging
import signal
from typing import Any

from dotenv import load_dotenv

from jarvis.domain.entities.events import KairosEvent
from jarvis.domain.gateways.protocols import DesktopHandGateway, EventBusGateway
from jarvis.domain.value_objects.vault import VaultScope
from jarvis.infrastructure.config import get_settings
from jarvis.infrastructure.desktop.gemini_desktop_hand import MacOsGeminiDesktopHand
from jarvis.infrastructure.events.supabase_realtime_bus import SupabaseRealtimeEventBus

load_dotenv(".env")
load_dotenv(".env.local")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("jarvis.mac_relay_worker")


def parse_mac_task_payload(event: KairosEvent) -> dict[str, Any]:
    """Extract structured Gemini Desktop parameters from a mac_tasks KairosEvent."""
    raw_body = (event.full_body or "").strip()
    if raw_body:
        try:
            parsed = json.loads(raw_body)
            if isinstance(parsed, dict) and parsed.get("prompt"):
                return {
                    "action": str(parsed.get("action", "gemini_desktop")),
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
) -> bool:
    """Execute one mac_tasks event locally on macOS and publish errors/results back."""
    task = parse_mac_task_payload(event)
    prompt = task["prompt"]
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
        await event_bus.publish(
            KairosEvent(
                topic=responses_topic,
                source="mac_relay_worker",
                correlation_id=event.id,
                spoken_summary=f"MacBook relay could not run Gemini Desktop: {dispatch.message}",
                full_body=dispatch.message,
                vault=VaultScope.PERSONAL,
            )
        )
        return False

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

    # Keep file-outbox relay enabled on Mac so Gemini Desktop replies always bridge back to Supabase
    desktop_hand = MacOsGeminiDesktopHand(
        app_name=settings.gemini_desktop_app_name,
        data_dir=settings.jarvis_data_dir,
        dry_run=settings.gemini_desktop_dry_run,
        use_realtime_bus=False,
        realtime_topic=settings.supabase_realtime_topic,
        backend_dir=settings.jarvis_repo_path / "backend",
    )

    # Announce MacBook online status to Supabase Realtime
    try:
        await event_bus.publish(
            KairosEvent(
                topic=settings.supabase_mac_status_topic,
                source="mac_relay_worker",
                spoken_summary="MacBook Edge Worker is online and ready.",
                vault=VaultScope.PERSONAL,
            )
        )
    except Exception as exc:
        logger.warning("Could not publish startup heartbeat: %s", exc)

    logger.info(
        "Mac Edge Worker subscribed to Supabase Realtime topic '%s' (app='%s')",
        settings.supabase_mac_tasks_topic,
        settings.gemini_desktop_app_name,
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
                    relay_file_outbox_to_bus=True,
                )
            )

    consumer = asyncio.create_task(_consume())
    await stop_event.wait()
    consumer.cancel()
    await asyncio.gather(consumer, return_exceptions=True)
    logger.info("Mac Edge Worker shut down cleanly.")


if __name__ == "__main__":
    asyncio.run(run_mac_relay_worker())
