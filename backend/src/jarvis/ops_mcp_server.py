"""Lightweight stdio MCP server for Kairos runtime observability & gated release prep.

Exposes 4 personal-vault ops tools to Antigravity CLI:
- `tail_mac_relay_logs`: Read secret-redacted tails of MacBook Relay stdout/stderr logs.
- `get_livekit_status`: Check LiveKit Cloud voice agent status and optional bounded logs.
- `git_status_and_diff`: Inspect repo branch, HEAD commit, ahead/behind counts, and diff.
- `prepare_release`: Run pytest, block secret files, commit locally, and publish a
  `pending_release` notification to Supabase Realtime for Nikhil's confirmation.
  (NEVER runs `git push` or `lk agent deploy`; those run deterministically in
  `mac_relay_worker.py` only after Nikhil confirms via Kairos.)

Register in `.antigravity/settings.json`:
  Command: /Users/nikhilprajapati/Desktop/Jarvis/backend/.venv/bin/python
  Args:    ["-m", "jarvis.ops_mcp_server"]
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
from jarvis.infrastructure.ops.release_ops import (
    get_livekit_status,
    git_status_and_diff,
    prepare_release,
    tail_mac_relay_logs,
)

_BACKEND_DIR = Path(__file__).resolve().parents[2]
load_dotenv(_BACKEND_DIR / ".env")
load_dotenv(_BACKEND_DIR / ".env.local")

SERVER_INFO = {"name": "kairos-ops", "version": "1.0.0"}
PROTOCOL_VERSION = "2024-11-05"

TOOLS_SCHEMA = [
    {
        "name": "tail_mac_relay_logs",
        "description": (
            "Read bounded, secret-redacted tails of the MacBook Edge Worker logs "
            "(~/Library/Logs/kairos-mac-relay.log and kairos-mac-relay.err.log) "
            "to diagnose background execution or Antigravity issues."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "stream": {
                    "type": "string",
                    "enum": ["both", "stdout", "stderr"],
                    "description": "Which log stream to read (default: both).",
                    "default": "both",
                },
                "lines": {
                    "type": "integer",
                    "description": "Number of trailing lines to return (1-250, default 80).",
                    "default": 80,
                },
                "search": {
                    "type": "string",
                    "description": "Optional case-insensitive substring filter.",
                    "default": "",
                },
            },
        },
    },
    {
        "name": "get_livekit_status",
        "description": (
            "Check LiveKit Cloud voice agent (`jarvis-voice`) deployment status via `lk agent status`, "
            "with optional bounded redacted logs."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "include_logs": {
                    "type": "boolean",
                    "description": "Also fetch recent LiveKit Cloud agent logs (default: false).",
                    "default": False,
                },
                "log_lines": {
                    "type": "integer",
                    "description": "Maximum log lines when include_logs=true (1-120, default 40).",
                    "default": 40,
                },
            },
        },
    },
    {
        "name": "git_status_and_diff",
        "description": (
            "Inspect the Jarvis Git repository branch, HEAD commit, ahead/behind counts, "
            "working tree status, and secret-redacted diff."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "include_diff": {
                    "type": "boolean",
                    "description": "Include git diff --stat and diff content (default: true).",
                    "default": True,
                },
                "max_chars": {
                    "type": "integer",
                    "description": "Max characters of diff to return (default: 6000).",
                    "default": 6000,
                },
            },
        },
    },
    {
        "name": "prepare_release",
        "description": (
            "Safely prepare a Jarvis release: runs pytest, blocks any .env/secret files, creates "
            "a local Git commit, and publishes a pending_release approval request to Kairos. "
            "NEVER pushes directly—Nikhil confirms by voice to trigger deterministic push/deploy."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "commit_message": {
                    "type": "string",
                    "description": "Clear commit message describing the feature or fix.",
                },
                "run_tests": {
                    "type": "boolean",
                    "description": "Run backend pytest suite before committing (default: true).",
                    "default": True,
                },
                "deploy_livekit": {
                    "type": "boolean",
                    "description": (
                        "Set true if voice_agent.py, config.py, or pyproject.toml changed so "
                        "LiveKit Cloud agent deploys after Nikhil approves."
                    ),
                    "default": False,
                },
            },
            "required": ["commit_message"],
        },
    },
]


def _tool_result(req_id: Any, text: str, *, is_error: bool = False) -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "result": {
            "content": [{"type": "text", "text": text}],
            "isError": is_error,
        },
    }


async def handle_ops_jsonrpc_request(
    request: dict[str, Any],
    *,
    repo_path: Path,
    event_bus: EventBusGateway | None = None,
    log_dir: Path | None = None,
    responses_topic: str = "responses",
) -> dict[str, Any] | None:
    """Handle a single MCP JSON-RPC 2.0 request for `kairos-ops`."""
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

        if tool_name == "tail_mac_relay_logs":
            payload = tail_mac_relay_logs(
                log_dir=log_dir,
                stream=str(arguments.get("stream", "both")),
                lines=int(arguments.get("lines", 80)),
                search=str(arguments.get("search", "")),
            )
            return _tool_result(req_id, json.dumps(payload, indent=2, ensure_ascii=False))

        if tool_name == "get_livekit_status":
            payload = await get_livekit_status(
                backend_dir=repo_path / "backend",
                include_logs=bool(arguments.get("include_logs", False)),
                log_lines=int(arguments.get("log_lines", 40)),
            )
            return _tool_result(
                req_id,
                json.dumps(payload, indent=2, ensure_ascii=False),
                is_error=not payload.get("ok", False),
            )

        if tool_name == "git_status_and_diff":
            payload = await git_status_and_diff(
                repo_path=repo_path,
                include_diff=bool(arguments.get("include_diff", True)),
                max_chars=int(arguments.get("max_chars", 6000)),
            )
            return _tool_result(req_id, json.dumps(payload, indent=2, ensure_ascii=False))

        if tool_name == "prepare_release":
            commit_message = str(arguments.get("commit_message", "")).strip()
            run_tests = bool(arguments.get("run_tests", True))
            deploy_livekit = bool(arguments.get("deploy_livekit", False))

            result = await prepare_release(
                repo_path=repo_path,
                commit_message=commit_message,
                run_tests=run_tests,
                deploy_livekit=deploy_livekit,
                vault=VaultScope.PERSONAL,
            )
            if not result.get("ok"):
                return _tool_result(
                    req_id,
                    json.dumps(result, indent=2, ensure_ascii=False),
                    is_error=True,
                )

            # Publish pending_release notification so Kairos can ask Nikhil for verbal approval
            if event_bus is not None and event_bus.is_configured:
                pending = result["pending_release"]
                deploy_note = " and deploy the LiveKit voice agent" if deploy_livekit else ""
                spoken = (
                    f"Tests passed and commit {pending['commit_sha']} is ready on {pending['branch']}: "
                    f"{pending['commit_message']}. Say push it whenever you want me to push to GitHub{deploy_note}."
                )
                try:
                    published = await event_bus.publish(
                        KairosEvent(
                            topic=responses_topic,
                            source="kairos_ops",
                            spoken_summary=spoken,
                            full_body=json.dumps(pending, ensure_ascii=False),
                            vault=VaultScope.PERSONAL,
                        )
                    )
                    result["approval_event_id"] = published.id
                except Exception as exc:
                    result["approval_event_warning"] = f"Could not publish pending_release event: {exc}"

            return _tool_result(req_id, json.dumps(result, indent=2, ensure_ascii=False))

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


async def run_ops_stdio_server() -> None:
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
        response = await handle_ops_jsonrpc_request(
            request,
            repo_path=settings.jarvis_repo_path,
            event_bus=bus,
            responses_topic=settings.supabase_realtime_topic,
        )
        if response is not None:
            sys.stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    asyncio.run(run_ops_stdio_server())
