"""CLI publisher for pushing events directly to the Kairos Supabase Realtime topic.

Usage:
    .venv/bin/python -m jarvis.publish_event \
        --source gemini_desktop \
        --topic responses \
        --summary "India leads New Zealand by 45 runs at tea on Day 3."
"""

from __future__ import annotations

import argparse
import asyncio
import sys

from dotenv import load_dotenv

from jarvis.domain.entities.events import KairosEvent
from jarvis.domain.value_objects.vault import VaultScope
from jarvis.infrastructure.config import get_settings
from jarvis.infrastructure.events.supabase_realtime_bus import SupabaseRealtimeEventBus

load_dotenv(".env")
load_dotenv(".env.local")


async def _publish(
    *,
    summary: str,
    topic: str,
    source: str,
    full_body: str = "",
    correlation_id: str | None = None,
) -> KairosEvent:
    settings = get_settings()
    bus = SupabaseRealtimeEventBus(
        supabase_url=settings.supabase_url,
        api_key=settings.effective_supabase_key,
        table=settings.supabase_realtime_table,
    )
    event = KairosEvent(
        topic=topic or settings.supabase_realtime_topic,
        source=source,
        spoken_summary=summary,
        full_body=full_body,
        correlation_id=correlation_id,
        vault=VaultScope.PERSONAL,
    )
    return await bus.publish(event)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Publish a Kairos event to Supabase Realtime.")
    parser.add_argument("--summary", required=True, help="Concise 1-2 sentence spoken summary.")
    parser.add_argument("--topic", default="responses", help="Target Realtime topic (default: responses).")
    parser.add_argument("--source", default="gemini_desktop", help="Event producer name.")
    parser.add_argument("--body", default="", help="Optional full markdown body.")
    parser.add_argument("--correlation-id", default=None, help="Optional request correlation ID.")
    args = parser.parse_args(argv)

    try:
        published = asyncio.run(
            _publish(
                summary=args.summary,
                topic=args.topic,
                source=args.source,
                full_body=args.body,
                correlation_id=args.correlation_id,
            )
        )
        print(f"Published event {published.id} to Supabase Realtime topic '{published.topic}'.")
        return 0
    except Exception as exc:
        print(f"Failed to publish event to Supabase Realtime: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
