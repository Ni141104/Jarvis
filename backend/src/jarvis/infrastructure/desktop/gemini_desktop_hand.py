"""macOS dispatch hand for Gemini Desktop.

Uses `pbcopy` + AppleScript (`osascript`) with cold-launch window-readiness waits
and bounded subprocess timeouts to bring Gemini Desktop to focus, paste a
voice-dispatched prompt reliably (even on first launch or new chat), and
optionally press Return. Uses OS-native filesystem notifications (macOS `kqueue`
VNODE events integrated directly into asyncio via `add_reader`, with
`watchfiles.awatch` on other platforms) plus pre-dispatch baseline tracking so
Kairos never misses a completion reply.
"""

from __future__ import annotations

import asyncio
import os
import select
import sys
from dataclasses import dataclass
from pathlib import Path

from jarvis.domain.value_objects.orchestration import DesktopDispatchResult
from jarvis.domain.value_objects.vault import VaultBoundaryViolationError, VaultScope


@dataclass(frozen=True)
class _OutboxSnapshot:
    exists: bool
    mtime_ns: int
    inode: int
    content: str


class MacOsGeminiDesktopHand:
    """Dispatches prompts to macOS Gemini Desktop and waits on OS file events for replies."""

    def __init__(
        self,
        *,
        app_name: str = "Gemini",
        data_dir: Path = Path("data"),
        dry_run: bool = False,
        subprocess_timeout_seconds: float = 20.0,
        use_realtime_bus: bool = False,
        realtime_topic: str = "responses",
        backend_dir: Path = Path("/Users/nikhilprajapati/Desktop/Jarvis/backend"),
    ) -> None:
        self._app_name = app_name.strip() or "Gemini"
        self._data_dir = Path(data_dir)
        self._dry_run = dry_run
        self._subprocess_timeout_seconds = subprocess_timeout_seconds
        self._use_realtime_bus = use_realtime_bus
        self._realtime_topic = realtime_topic.strip() or "responses"
        self._backend_dir = Path(backend_dir)
        self._dispatch_baselines: dict[VaultScope, _OutboxSnapshot] = {}

    def _outbox_path(self, vault: VaultScope) -> Path:
        return self._data_dir / vault.value / "gemini_reply.txt"

    @staticmethod
    def _read_file_sync(path: Path) -> str | None:
        if not path.exists():
            return None
        content = path.read_text(encoding="utf-8").strip()
        return content or None

    @classmethod
    def _snapshot_sync(cls, path: Path) -> _OutboxSnapshot:
        if not path.exists():
            return _OutboxSnapshot(exists=False, mtime_ns=0, inode=0, content="")
        stat = path.stat()
        content = cls._read_file_sync(path) or ""
        return _OutboxSnapshot(
            exists=True,
            mtime_ns=stat.st_mtime_ns,
            inode=stat.st_ino,
            content=content,
        )

    @staticmethod
    def _is_new_reply(current: _OutboxSnapshot, baseline: _OutboxSnapshot) -> bool:
        if not current.exists or not current.content:
            return False
        if not baseline.exists:
            return True
        return (
            current.mtime_ns != baseline.mtime_ns
            or current.inode != baseline.inode
            or current.content != baseline.content
        )

    def _build_dispatch_text(self, prompt: str, *, outbox_path: Path, expect_reply_file: bool) -> str:
        cleaned = prompt.strip()
        if not expect_reply_file:
            return cleaned
        if self._use_realtime_bus:
            return (
                f"{cleaned}\n\n"
                f"When finished, call the `publish_kairos_notification` MCP tool with "
                f'topic="{self._realtime_topic}", source="gemini_desktop", and a concise '
                f"2-sentence `spoken_summary` so Kairos speaks the result immediately."
            )
        return (
            f"{cleaned}\n\n"
            f"When finished, also write a concise 2-sentence spoken summary to: {outbox_path.resolve()}"
        )

    @staticmethod
    def _build_applescript(*, app_name: str, new_chat: bool, auto_submit: bool) -> str:
        """Build AppleScript that waits for cold-launch window readiness before pasting."""
        safe_app = app_name.replace('"', '\\"')
        lines = [
            f'set wasRunning to (application "{safe_app}" is running)',
            f'tell application "{safe_app}" to activate',
            'tell application "System Events"',
            "    repeat 32 times",
            f'        if exists process "{safe_app}" then',
            f'            tell process "{safe_app}"',
            "                set frontmost to true",
            "                if (count of windows) > 0 then exit repeat",
            "            end tell",
            "        end if",
            "        delay 0.25",
            "    end repeat",
            "    if not wasRunning then",
            "        delay 1.5",
            "    else",
            "        delay 0.5",
            "    end if",
        ]
        if new_chat:
            lines.extend(
                [
                    '    keystroke "n" using command down',
                    "    delay 0.8",
                ]
            )
        lines.extend(
            [
                '    keystroke "v" using command down',
                "    delay 0.35",
            ]
        )
        if auto_submit:
            lines.append("    key code 36")
        lines.append("end tell")
        return "\n".join(lines)

    async def _run_subprocess(
        self,
        *args: str,
        input_bytes: bytes | None = None,
    ) -> tuple[int, str]:
        proc = await asyncio.create_subprocess_exec(
            *args,
            stdin=asyncio.subprocess.PIPE if input_bytes is not None else None,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            _, err = await asyncio.wait_for(
                proc.communicate(input=input_bytes),
                timeout=self._subprocess_timeout_seconds,
            )
            return proc.returncode or 0, err.decode("utf-8", errors="ignore").strip()
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            return -1, f"Timed out after {self._subprocess_timeout_seconds:.1f}s"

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
                "Company vault prompts cannot be dispatched to personal Gemini Desktop."
            )

        outbox = self._outbox_path(vault)
        await asyncio.to_thread(outbox.parent.mkdir, parents=True, exist_ok=True)

        # Capture the pre-dispatch snapshot BEFORE sending so fast replies never race the watcher
        self._dispatch_baselines[vault] = await asyncio.to_thread(self._snapshot_sync, outbox)

        full_prompt = self._build_dispatch_text(
            prompt, outbox_path=outbox, expect_reply_file=expect_reply_file
        )

        if self._dry_run:
            return DesktopDispatchResult(
                dispatched=True,
                app_name=self._app_name,
                auto_submitted=auto_submit,
                outbox_path=str(outbox),
                message=f"[DRY RUN] Would dispatch prompt to {self._app_name} (auto_submit={auto_submit}).",
            )

        if sys.platform != "darwin":
            return DesktopDispatchResult(
                dispatched=False,
                app_name=self._app_name,
                auto_submitted=False,
                outbox_path=str(outbox),
                message="Gemini Desktop hand requires macOS; it cannot run on a Linux/cloud container.",
            )

        # 1. Copy full UTF-8 prompt to macOS clipboard via pbcopy (with bounded timeout)
        pb_rc, pb_err = await self._run_subprocess("pbcopy", input_bytes=full_prompt.encode("utf-8"))
        if pb_rc != 0:
            return DesktopDispatchResult(
                dispatched=False,
                app_name=self._app_name,
                auto_submitted=False,
                outbox_path=str(outbox),
                message=f"Failed to copy prompt to clipboard: {pb_err or 'pbcopy error'}",
            )

        # 2. Focus Gemini Desktop, wait for window readiness, paste, and optionally press Return
        script = self._build_applescript(
            app_name=self._app_name,
            new_chat=new_chat,
            auto_submit=auto_submit,
        )
        osa_rc, osa_err = await self._run_subprocess("osascript", "-e", script)
        if osa_rc != 0:
            return DesktopDispatchResult(
                dispatched=False,
                app_name=self._app_name,
                auto_submitted=False,
                outbox_path=str(outbox),
                message=(
                    f"Could not drive {self._app_name} via macOS Accessibility. "
                    f"Check System Settings > Privacy & Security > Accessibility. ({osa_err})"
                ),
            )

        action_note = "sent" if auto_submit else "pasted (waiting for you to press Enter)"
        return DesktopDispatchResult(
            dispatched=True,
            app_name=self._app_name,
            auto_submitted=auto_submit,
            outbox_path=str(outbox),
            message=f"Prompt {action_note} in {self._app_name}.",
        )

    async def read_latest_reply(self, *, vault: VaultScope = VaultScope.PERSONAL) -> str | None:
        if vault == VaultScope.COMPANY:
            raise VaultBoundaryViolationError(
                "Company vault cannot read from personal Gemini Desktop outbox."
            )
        return await asyncio.to_thread(self._read_file_sync, self._outbox_path(vault))

    async def _wait_with_kqueue(
        self,
        outbox: Path,
        *,
        baseline: _OutboxSnapshot,
        timeout_seconds: float,
    ) -> str | None:
        """Zero-polling, zero-thread macOS kqueue VNODE waiter integrated into asyncio."""
        # Check immediately in case Gemini Desktop finished before the watcher attached
        initial = await asyncio.to_thread(self._snapshot_sync, outbox)
        if self._is_new_reply(initial, baseline):
            return initial.content

        loop = asyncio.get_running_loop()
        kq = select.kqueue()
        open_flags = getattr(os, "O_EVTONLY", os.O_RDONLY)
        dir_fd = os.open(str(outbox.parent), open_flags)
        file_fd: int | None = None

        event_flags = select.KQ_EV_ADD | select.KQ_EV_ENABLE | select.KQ_EV_CLEAR
        vnode_fflags = (
            select.KQ_NOTE_WRITE
            | select.KQ_NOTE_EXTEND
            | select.KQ_NOTE_RENAME
            | select.KQ_NOTE_ATTRIB
            | select.KQ_NOTE_DELETE
        )

        def _register_file_fd() -> None:
            nonlocal file_fd
            if file_fd is not None:
                try:
                    os.close(file_fd)
                except OSError:
                    pass
                file_fd = None
            if outbox.exists():
                file_fd = os.open(str(outbox), open_flags)
                kq.control(
                    [
                        select.kevent(
                            file_fd,
                            filter=select.KQ_FILTER_VNODE,
                            flags=event_flags,
                            fflags=vnode_fflags,
                        )
                    ],
                    0,
                    0,
                )

        kq.control(
            [
                select.kevent(
                    dir_fd,
                    filter=select.KQ_FILTER_VNODE,
                    flags=event_flags,
                    fflags=vnode_fflags,
                )
            ],
            0,
            0,
        )
        _register_file_fd()

        wake_event = asyncio.Event()

        def _on_kq_ready() -> None:
            kq.control(None, 8, 0)
            wake_event.set()

        loop.add_reader(kq.fileno(), _on_kq_ready)
        deadline = loop.time() + timeout_seconds
        try:
            while True:
                remaining = deadline - loop.time()
                if remaining <= 0:
                    return None
                wake_event.clear()
                try:
                    await asyncio.wait_for(wake_event.wait(), timeout=remaining)
                except asyncio.TimeoutError:
                    return None

                # Brief settle so multi-chunk writes or atomic renames complete cleanly
                await asyncio.sleep(0.05)
                current = await asyncio.to_thread(self._snapshot_sync, outbox)
                if self._is_new_reply(current, baseline):
                    return current.content

                # Re-attach file_fd if the file was replaced via atomic rename
                if current.exists and (file_fd is None or current.inode != baseline.inode):
                    _register_file_fd()
        finally:
            loop.remove_reader(kq.fileno())
            kq.close()
            os.close(dir_fd)
            if file_fd is not None:
                try:
                    os.close(file_fd)
                except OSError:
                    pass

    async def wait_for_reply(
        self,
        *,
        timeout_seconds: float = 180.0,
        vault: VaultScope = VaultScope.PERSONAL,
    ) -> str | None:
        """Wait for Gemini Desktop to write a new reply using OS filesystem notifications."""
        if vault == VaultScope.COMPANY:
            raise VaultBoundaryViolationError(
                "Company vault cannot subscribe to personal Gemini Desktop notifications."
            )

        outbox = self._outbox_path(vault).resolve()
        await asyncio.to_thread(outbox.parent.mkdir, parents=True, exist_ok=True)
        baseline = self._dispatch_baselines.pop(vault, None)
        if baseline is None:
            baseline = await asyncio.to_thread(self._snapshot_sync, outbox)

        if hasattr(select, "kqueue"):
            return await self._wait_with_kqueue(
                outbox, baseline=baseline, timeout_seconds=timeout_seconds
            )

        initial = await asyncio.to_thread(self._snapshot_sync, outbox)
        if self._is_new_reply(initial, baseline):
            return initial.content

        from watchfiles import Change, awatch

        stop_event = asyncio.Event()

        def _matches_outbox(change: Change, changed_path: str) -> bool:
            if change == Change.deleted:
                return False
            return Path(changed_path).resolve() == outbox

        async def _await_change() -> str | None:
            async for changes in awatch(
                outbox.parent,
                watch_filter=_matches_outbox,
                stop_event=stop_event,
                debounce=150,
                step=50,
            ):
                if changes:
                    current = await asyncio.to_thread(self._snapshot_sync, outbox)
                    if self._is_new_reply(current, baseline):
                        stop_event.set()
                        return current.content
            return None

        try:
            return await asyncio.wait_for(_await_change(), timeout=timeout_seconds)
        except asyncio.TimeoutError:
            stop_event.set()
            return None
