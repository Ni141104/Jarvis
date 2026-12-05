"""Lightweight stdio MCP server so Gemini Desktop (even new chats) can publish
directly to Kairos's Supabase Realtime database via a native tool call.

Register in Gemini Desktop MCP Settings:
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

SERVER_INFO = {"name": "kairos-supabase-notifier", "version": "1.0.0"}
PROTOCOL_VERSION = "2024-11-05"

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
    }
]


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
        if tool_name != "publish_kairos_notification":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32601, "message": f"Unknown tool: {tool_name}"},
            }

        summary = str(arguments.get("spoken_summary", "")).strip()
        topic = str(arguments.get("topic", "responses")).strip() or "responses"
        source = str(arguments.get("source", "gemini_desktop")).strip() or "gemini_desktop"
        full_body = str(arguments.get("full_body", ""))

        if not summary:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": "Error: spoken_summary is required."}],
                    "isError": True,
                },
            }

        try:
            event = KairosEvent(
                topic=topic,
                source=source,
                spoken_summary=summary,
                full_body=full_body,
                vault=VaultScope.PERSONAL,
            )
            published = await event_bus.publish(event)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [
                        {
                            "type": "text",
                            "text": (
                                f"Published event {published.id} to Supabase Realtime "
                                f"topic '{published.topic}'."
                            ),
                        }
                    ],
                    "isError": False,
                },
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": f"Failed to publish notification: {exc}"}],
                    "isError": True,
                },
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
