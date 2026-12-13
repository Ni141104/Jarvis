"""Headless Google Antigravity CLI (`agy`) hand for direct MCP -> Supabase RTDB publishing.

Runs `agy -p "<prompt>" --mode=auto --output-format text` using cached personal
Google AI Pro credentials (no Gemini API key, no AppleScript, no gemini_reply.txt).
Antigravity loads `.antigravity/settings.json` and calls the `publish_kairos_notification`
MCP tool directly to push replies into Supabase Realtime (`public.kairos_events`).
"""

from __future__ import annotations

import asyncio
import shutil
from pathlib import Path

from jarvis.domain.value_objects.orchestration import DesktopDispatchResult
from jarvis.domain.value_objects.vault import VaultBoundaryViolationError, VaultScope


class AntigravityCliHand:
    """Executes Kairos tasks via headless Google Antigravity CLI (`agy`) + MCP."""

    def __init__(
        self,
        *,
        cli_bin: str = "agy",
        repo_path: Path = Path("/Users/nikhilprajapati/Desktop/Jarvis"),
        mode: str = "",
        realtime_topic: str = "responses",
        timeout_seconds: float = 180.0,
        dry_run: bool = False,
    ) -> None:
        self._cli_bin = cli_bin.strip() or "agy"
        self._repo_path = Path(repo_path)
        self._mode = mode.strip()
        self._realtime_topic = realtime_topic.strip() or "responses"
        self._timeout_seconds = timeout_seconds
        self._dry_run = dry_run

    def build_prompt(self, prompt: str, *, include_mcp_instruction: bool = True) -> str:
        cleaned = prompt.strip()
        if not include_mcp_instruction:
            return cleaned
        return (
            f"{cleaned}\n\n"
            "Available MCP tools in this workspace:\n"
            "- `kairos-supabase-notifier`: `query_recent_events`, `query_failed_events`, "
            "`check_supabase_health`, and `publish_kairos_notification`.\n"
            "- `kairos-ops`: `tail_mac_relay_logs`, `get_livekit_status`, `git_status_and_diff`, "
            "and `prepare_release`.\n"
            "Rules: Never read or commit `.env` or secret files. Never run raw `git push` directly—"
            "after editing code and verifying tests, call `prepare_release` (which runs pytest, "
            "commits safely, and asks Nikhil to confirm so Kairos pushes deterministically). "
            f"When finished (if you did not already call `prepare_release`), call "
            f'`publish_kairos_notification` with topic="{self._realtime_topic}", '
            f'source="antigravity_cli", and a concise 2-sentence `spoken_summary`.'
        )

    def build_command(self, full_prompt: str) -> list[str]:
        cmd = [self._cli_bin, "-p", full_prompt, "--output-format", "text"]
        if self._mode:
            cmd.extend(["--mode", self._mode])
        return cmd

    async def dispatch_prompt(
        self,
        prompt: str,
        *,
        new_chat: bool = False,
        auto_submit: bool = True,
        expect_reply_file: bool = True,
        vault: VaultScope = VaultScope.PERSONAL,
    ) -> DesktopDispatchResult:
        if vault == VaultScope.COMPANY:
            raise VaultBoundaryViolationError(
                "Company vault prompts cannot be executed by the personal Antigravity CLI hand."
            )

        full_prompt = self.build_prompt(prompt, include_mcp_instruction=expect_reply_file)
        cmd = self.build_command(full_prompt)

        if self._dry_run:
            return DesktopDispatchResult(
                dispatched=True,
                app_name="Antigravity CLI (agy)",
                auto_submitted=True,
                outbox_path=f"supabase:{self._realtime_topic}",
                message=f"[DRY RUN] Would run {' '.join(cmd[:3])}... in {self._repo_path}.",
            )

        resolved_bin = shutil.which(self._cli_bin)
        if not resolved_bin:
            return DesktopDispatchResult(
                dispatched=False,
                app_name="Antigravity CLI (agy)",
                auto_submitted=False,
                outbox_path=f"supabase:{self._realtime_topic}",
                message=(
                    f"Antigravity CLI ('{self._cli_bin}') is not installed or not in PATH. "
                    "Install Antigravity CLI, sign in once with `agy`, and ensure `~/.local/bin` is in PATH."
                ),
            )

        cmd[0] = resolved_bin
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            cwd=str(self._repo_path),
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout_bytes, stderr_bytes = await asyncio.wait_for(
                proc.communicate(),
                timeout=self._timeout_seconds,
            )
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            return DesktopDispatchResult(
                dispatched=False,
                app_name="Antigravity CLI (agy)",
                auto_submitted=False,
                outbox_path=f"supabase:{self._realtime_topic}",
                message=f"Antigravity CLI timed out after {self._timeout_seconds:.0f}s.",
            )

        stdout_text = stdout_bytes.decode("utf-8", errors="ignore").strip()
        stderr_text = stderr_bytes.decode("utf-8", errors="ignore").strip()

        if proc.returncode != 0:
            detail = stderr_text or stdout_text or f"exit code {proc.returncode}"
            return DesktopDispatchResult(
                dispatched=False,
                app_name="Antigravity CLI (agy)",
                auto_submitted=False,
                outbox_path=f"supabase:{self._realtime_topic}",
                message=f"Antigravity CLI failed: {detail[:300]}",
            )

        return DesktopDispatchResult(
            dispatched=True,
            app_name="Antigravity CLI (agy)",
            auto_submitted=True,
            outbox_path=f"supabase:{self._realtime_topic}",
            message=stdout_text or "Antigravity CLI completed and published via MCP.",
        )

    async def read_latest_reply(self, *, vault: VaultScope = VaultScope.PERSONAL) -> str | None:
        if vault == VaultScope.COMPANY:
            raise VaultBoundaryViolationError(
                "Company vault cannot read personal Antigravity CLI replies."
            )
        return None

    async def wait_for_reply(
        self,
        *,
        timeout_seconds: float = 180.0,
        vault: VaultScope = VaultScope.PERSONAL,
    ) -> str | None:
        if vault == VaultScope.COMPANY:
            raise VaultBoundaryViolationError(
                "Company vault cannot wait on personal Antigravity CLI replies."
            )
        return None
