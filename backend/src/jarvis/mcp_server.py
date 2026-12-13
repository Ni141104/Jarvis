"""Lightweight stdio MCP server for Kairos Supabase Realtime & diagnostics.

Exposes 4 personal-vault tools to Antigravity CLI and Gemini Desktop:
- `publish_kairos_notification`: Push spoken summaries & full payloads to Supabase RTDB.
- `query_recent_events`: Read recent events from `public.kairos_events` (optional topic filter).
- `query_failed_events`: Find recent failed/errored/timed-out events for self-healing diagnostics.
- `check_supabase_health`: Verify Supabase connectivity, latency, and latest Mac Relay heartbeat.

Register in `.antigravity/settings.json` / Gemini Desktop MCP Settings:
  Command: /Users/nikhilprajapati/Desktop/Jarvis/backend/.venv/bin/python
  Args:    ["-m", "jarvis.mcp_server"]
  Cwd:     /Users/nikhilprajapati/Desktop/Jarvis/backend
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from jarvis.domain.entities.events import KairosEvent
from jarvis.domain.gateways.protocols import EventBusGateway
from jarvis.domain.value_objects.vault import VaultScope
from jarvis.infrastructure.config import get_settings
from jarvis.infrastructure.events.supabase_realtime_bus import SupabaseRealtimeEventBus

_BACKEND_DIR = Path(__file__).resolve().parents[2]
load_dotenv(_BACKEND_DIR / ".env")
load_dotenv(_BACKEND_DIR / ".env.local")

SERVER_INFO = {"name": "kairos-supabase-notifier", "version": "2.0.0"}
PROTOCOL_VERSION = "2024-11-05"

_FAILURE_KEYWORDS = (
    "failed",
    "error",
    "timed out",
    "timeout",
    "exception",
    "traceback",
    "denied",
    "refused",
    "crash",
)

TOOLS_SCHEMA = [
    {
        "name": "publish_kairos_notification",
        "description": (
            "Publish a concise spoken summary (and optional full body) directly to "
            "Kairos's Supabase Realtime database so the voice assistant speaks it aloud "
            "and notifies Nikhil's Nothing Phone."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "spoken_summary": {
                    "type": "string",
                    "description": "Concise 1-2 sentence plain-text summary suitable for speech.",
                },
                "topic": {
                    "type": "string",
                    "description": "Target Realtime topic (default: responses).",
                    "default": "responses",
                },
                "source": {
                    "type": "string",
                    "description": "Producer name (default: gemini_desktop).",
                    "default": "gemini_desktop",
                },
                "full_body": {
                    "type": "string",
                    "description": "Optional full details or markdown for mobile/desktop logs.",
                    "default": "",
                },
            },
            "required": ["spoken_summary"],
        },
    },
    {
        "name": "query_recent_events",
        "description": (
            "Read the most recent personal-vault events from Kairos's Supabase `kairos_events` "
            "table (e.g. `mac_tasks`, `responses`, `mac_status`) to inspect recent activity."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "topic": {
                    "type": "string",
                    "description": "Optional topic filter (e.g., 'responses', 'mac_tasks', 'mac_status'). Omit for all topics.",
                    "default": "",
                },
                "limit": {
                    "type": "integer",
                    "description": "Maximum number of events to return (1-50, default 15).",
                    "default": 15,
                },
            },
        },
    },
    {
        "name": "query_failed_events",
        "description": (
            "Find recent personal-vault Kairos events that contain errors, failures, or timeouts "
            "so you can diagnose and self-heal broken workflows."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "limit": {
                    "type": "integer",
                    "description": "Maximum number of failed events to return (1-30, default 15).",
                    "default": 15,
                },
            },
        },
    },
    {
        "name": "check_supabase_health",
        "description": (
            "Check Supabase Realtime PostgREST connectivity, response latency, and the latest "
            "MacBook Edge Worker (`mac_status`) heartbeat."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
    },
]


def _serialize_event(event: KairosEvent) -> dict[str, Any]:
    return {
        "id": event.id,
        "created_at": event.created_at,
        "topic": event.topic,
        "source": event.source,
        "correlation_id": event.correlation_id,
        "spoken_summary": event.spoken_summary,
        "full_body": (event.full_body or "")[:600],
    }


def _is_failure_event(event: KairosEvent) -> bool:
    haystack = f"{event.spoken_summary} {event.full_body}".lower()
    return any(keyword in haystack for keyword in _FAILURE_KEYWORDS)


def _tool_result(req_id: Any, text: str, *, is_error: bool = False) -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "result": {
            "content": [{"type": "text", "text": text}],
            "isError": is_error,
        },
    }


async def handle_jsonrpc_request(
    request: dict[str, Any],
    *,
    event_bus: EventBusGateway,
) -> dict[str, Any] | None:
    """Handle a single MCP JSON-RPC 2.0 request and return a response dict (or None for notifications)."""
    req_id = request.get("id")
    method = request.get("method", "")
    params = request.get("params") or {}

    if method == "notifications/initialized":
        return None

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": SERVER_INFO,
            },
        }

    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS_SCHEMA}}

    if method == "tools/call":
        tool_name = params.get("name")
        arguments = params.get("arguments") or {}

        if tool_name == "publish_kairos_notification":
            summary = str(arguments.get("spoken_summary", "")).strip()
            topic = str(arguments.get("topic", "responses")).strip() or "responses"
            source = str(arguments.get("source", "gemini_desktop")).strip() or "gemini_desktop"
            full_body = str(arguments.get("full_body", ""))

            if not summary:
                return _tool_result(req_id, "Error: spoken_summary is required.", is_error=True)

            try:
                event = KairosEvent(
                    topic=topic,
                    source=source,
                    spoken_summary=summary,
                    full_body=full_body,
                    vault=VaultScope.PERSONAL,
                )
                published = await event_bus.publish(event)
                return _tool_result(
                    req_id,
                    f"Published event {published.id} to Supabase Realtime topic '{published.topic}'.",
                )
            except Exception as exc:
                return _tool_result(
                    req_id, f"Failed to publish notification: {exc}", is_error=True
                )

        if tool_name == "query_recent_events":
            topic = str(arguments.get("topic", "")).strip()
            limit = max(1, min(int(arguments.get("limit", 15)), 50))
            if not hasattr(event_bus, "list_recent_events"):
                return _tool_result(
                    req_id, "Event bus does not support querying recent events.", is_error=True
                )
            try:
                events = await event_bus.list_recent_events(
                    topic=topic, limit=limit, vault=VaultScope.PERSONAL
                )
                payload = {
                    "count": len(events),
                    "topic_filter": topic or "all",
                    "events": [_serialize_event(ev) for ev in events],
                }
                return _tool_result(req_id, json.dumps(payload, indent=2, ensure_ascii=False))
            except Exception as exc:
                return _tool_result(req_id, f"Failed to query recent events: {exc}", is_error=True)

        if tool_name == "query_failed_events":
            limit = max(1, min(int(arguments.get("limit", 15)), 30))
            if not hasattr(event_bus, "list_recent_events"):
                return _tool_result(
                    req_id, "Event bus does not support querying events.", is_error=True
                )
            try:
                recent = await event_bus.list_recent_events(
                    topic="", limit=50, vault=VaultScope.PERSONAL
                )
                failed = [ev for ev in recent if _is_failure_event(ev)][:limit]
                payload = {
                    "count": len(failed),
                    "scanned": len(recent),
                    "failed_events": [_serialize_event(ev) for ev in failed],
                }
                return _tool_result(req_id, json.dumps(payload, indent=2, ensure_ascii=False))
            except Exception as exc:
                return _tool_result(req_id, f"Failed to query failed events: {exc}", is_error=True)

        if tool_name == "check_supabase_health":
            if not hasattr(event_bus, "check_health"):
                return _tool_result(
                    req_id,
                    json.dumps({"configured": bool(event_bus.is_configured), "ok": bool(event_bus.is_configured)}),
                )
            try:
                health = await event_bus.check_health(vault=VaultScope.PERSONAL)
                return _tool_result(req_id, json.dumps(health, indent=2, ensure_ascii=False))
            except Exception as exc:
                return _tool_result(req_id, f"Failed to check Supabase health: {exc}", is_error=True)

        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"Unknown tool: {tool_name}"},
        }

    if req_id is None:
        return None
    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


async def run_stdio_server() -> None:
    settings = get_settings()
    bus = SupabaseRealtimeEventBus(
        supabase_url=settings.supabase_url,
        api_key=settings.effective_supabase_key,
        table=settings.supabase_realtime_table,
    )

    loop = asyncio.get_running_loop()
    reader = asyncio.StreamReader()
    protocol = asyncio.StreamReaderProtocol(reader)
    await loop.connect_read_pipe(lambda: protocol, sys.stdin)

    while True:
        line = await reader.readline()
        if not line:
            break
        raw = line.decode("utf-8", errors="ignore").strip()
        if not raw:
            continue
        try:
            request = json.loads(raw)
        except json.JSONDecodeError:
            continue
        response = await handle_jsonrpc_request(request, event_bus=bus)
        if response is not None:
            sys.stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    asyncio.run(run_stdio_server())
