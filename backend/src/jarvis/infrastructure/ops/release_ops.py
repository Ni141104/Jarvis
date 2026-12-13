"""Deterministic runtime diagnostics, secret redaction, and gated Git/LiveKit release ops.

Shared by:
- `jarvis.ops_mcp_server`: gives Antigravity CLI redacted log inspection, LiveKit status,
  git diff inspection, and `prepare_release` (tests + commit + queue approval; NEVER pushes).
- `jarvis.mac_relay_worker`: executes `execute_git_push_and_deploy` deterministically ONLY
  after Nikhil explicitly confirms the release via Kairos voice or HUD.
"""

from __future__ import annotations

import asyncio
import os
import re
import shutil
import sys
from pathlib import Path
from typing import Any

from jarvis.domain.value_objects.vault import VaultBoundaryViolationError, VaultScope

_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"sb_secret_[A-Za-z0-9_\-]+"), "[REDACTED_SUPABASE_SECRET]"),
    (re.compile(r"sb_publishable_[A-Za-z0-9_\-]+"), "[REDACTED_SUPABASE_KEY]"),
    (re.compile(r"\bsk-[A-Za-z0-9_\-]{12,}\b"), "[REDACTED_API_KEY]"),
    (re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\b"), "[REDACTED_JWT]"),
    (re.compile(r"(Bearer\s+)[A-Za-z0-9_\-\.]{12,}", re.IGNORECASE), r"\1[REDACTED_TOKEN]"),
    (
        re.compile(
            r"((?:API_KEY|SECRET_KEY|API_SECRET|SERVICE_ROLE_KEY|ACCESS_TOKEN|REFRESH_TOKEN|PASSWORD|DATABASE_URL)\s*=\s*)([^\s\"']+)",
            re.IGNORECASE,
        ),
        r"\1[REDACTED]",
    ),
)

_SECRET_FILENAMES = {
    ".env",
    ".env.local",
    ".env.production",
    ".env.development",
    "credentials.json",
    "token.json",
    "id_rsa",
    "id_ed25519",
}

_SECRET_EXTENSIONS = (".pem", ".key", ".p12", ".pfx", ".keystore")


def redact_secrets(text: str) -> str:
    """Scrub API keys, tokens, JWTs, and env secrets before returning output to an LLM."""
    cleaned = text or ""
    for pattern, replacement in _SECRET_PATTERNS:
        cleaned = pattern.sub(replacement, cleaned)
    return cleaned


def is_secret_path(rel_path: str) -> bool:
    """Return True if a relative repo path looks like a secret, key, or dotenv file."""
    normalized = rel_path.strip().replace("\\", "/")
    if not normalized:
        return False
    name = Path(normalized).name.lower()
    if name in (".env.example", ".env.sample", ".env.template"):
        return False
    if name in _SECRET_FILENAMES or name.startswith(".env."):
        return True
    if name.endswith(_SECRET_EXTENSIONS):
        return True
    return False


def _resolve_binary(name: str) -> str | None:
    found = shutil.which(name)
    if found:
        return found
    for candidate in (
        f"/opt/homebrew/bin/{name}",
        f"/usr/local/bin/{name}",
        str(Path.home() / ".local" / "bin" / name),
    ):
        if Path(candidate).is_file() and os.access(candidate, os.X_OK):
            return candidate
    return None


async def _run_cmd(
    cmd: list[str],
    *,
    cwd: Path,
    timeout_seconds: float = 60.0,
) -> tuple[int, str, str]:
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        cwd=str(cwd),
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout_seconds)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        return (124, "", f"Command timed out after {timeout_seconds:.0f}s: {' '.join(cmd)}")

    return (
        int(proc.returncode or 0),
        stdout_b.decode("utf-8", errors="ignore").strip(),
        stderr_b.decode("utf-8", errors="ignore").strip(),
    )


def tail_mac_relay_logs(
    *,
    log_dir: Path | None = None,
    stream: str = "both",
    lines: int = 80,
    search: str = "",
) -> dict[str, Any]:
    """Read bounded, secret-redacted tails of MacBook Relay stdout/stderr logs."""
    base_dir = log_dir or (Path.home() / "Library" / "Logs")
    clamped_lines = max(1, min(int(lines), 250))
    stream_norm = (stream or "both").strip().lower()
    search_norm = (search or "").strip().lower()

    targets: list[tuple[str, Path]] = []
    if stream_norm in ("both", "stdout", "out"):
        targets.append(("stdout", base_dir / "kairos-mac-relay.log"))
    if stream_norm in ("both", "stderr", "err"):
        targets.append(("stderr", base_dir / "kairos-mac-relay.err.log"))
    if not targets:
        targets = [
            ("stdout", base_dir / "kairos-mac-relay.log"),
            ("stderr", base_dir / "kairos-mac-relay.err.log"),
        ]

    result: dict[str, Any] = {"log_dir": str(base_dir), "streams": {}}
    for label, path in targets:
        if not path.is_file():
            result["streams"][label] = {"exists": False, "path": str(path), "lines": []}
            continue
        try:
            raw_lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
            if search_norm:
                raw_lines = [ln for ln in raw_lines if search_norm in ln.lower()]
            tail = [redact_secrets(ln) for ln in raw_lines[-clamped_lines:]]
            result["streams"][label] = {
                "exists": True,
                "path": str(path),
                "total_matching_lines": len(raw_lines),
                "returned_lines": len(tail),
                "content": "\n".join(tail),
            }
        except Exception as exc:
            result["streams"][label] = {"exists": True, "path": str(path), "error": str(exc)}
    return result


async def get_livekit_status(
    *,
    backend_dir: Path,
    include_logs: bool = False,
    log_lines: int = 40,
) -> dict[str, Any]:
    """Fetch LiveKit Cloud agent status (and optional bounded logs) via `lk` CLI."""
    lk_bin = _resolve_binary("lk")
    if not lk_bin:
        return {
            "ok": False,
            "error": "LiveKit CLI (`lk`) was not found in PATH or /opt/homebrew/bin.",
        }

    rc, out, err = await _run_cmd([lk_bin, "agent", "status"], cwd=backend_dir, timeout_seconds=20.0)
    payload: dict[str, Any] = {
        "ok": rc == 0,
        "exit_code": rc,
        "status": redact_secrets(out or err),
    }

    if include_logs:
        clamped = max(1, min(int(log_lines), 120))
        l_rc, l_out, l_err = await _run_cmd(
            [lk_bin, "agent", "logs"], cwd=backend_dir, timeout_seconds=12.0
        )
        raw_log = l_out or l_err
        trimmed = "\n".join(raw_log.splitlines()[-clamped:]) if raw_log else ""
        payload["logs_exit_code"] = l_rc
        payload["logs"] = redact_secrets(trimmed)
    return payload


async def git_status_and_diff(
    *,
    repo_path: Path,
    include_diff: bool = True,
    max_chars: int = 6000,
) -> dict[str, Any]:
    """Inspect current git branch, HEAD commit, ahead/behind status, and truncated diff."""
    git_bin = _resolve_binary("git") or "git"
    _, branch, _ = await _run_cmd([git_bin, "rev-parse", "--abbrev-ref", "HEAD"], cwd=repo_path)
    _, short_sha, _ = await _run_cmd([git_bin, "rev-parse", "--short", "HEAD"], cwd=repo_path)
    _, status_out, _ = await _run_cmd([git_bin, "status", "--porcelain"], cwd=repo_path)

    ahead = 0
    behind = 0
    rc_ab, ab_out, _ = await _run_cmd(
        [git_bin, "rev-list", "--left-right", "--count", f"origin/{branch}...HEAD"],
        cwd=repo_path,
    )
    if rc_ab == 0 and ab_out:
        parts = ab_out.split()
        if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
            behind, ahead = int(parts[0]), int(parts[1])

    result: dict[str, Any] = {
        "branch": branch or "main",
        "head_sha": short_sha,
        "ahead_of_origin": ahead,
        "behind_origin": behind,
        "status_porcelain": status_out,
        "clean": not bool(status_out.strip()),
    }

    if include_diff:
        _, stat_out, _ = await _run_cmd([git_bin, "diff", "--stat"], cwd=repo_path)
        _, diff_out, _ = await _run_cmd([git_bin, "diff"], cwd=repo_path)
        clamped_chars = max(500, min(int(max_chars), 15000))
        result["diff_stat"] = redact_secrets(stat_out)
        result["diff"] = redact_secrets(diff_out[:clamped_chars])
        if len(diff_out) > clamped_chars:
            result["diff_truncated"] = True
    return result


def _parse_porcelain_paths(porcelain_output: str) -> list[str]:
    paths: list[str] = []
    for raw_line in (porcelain_output or "").splitlines():
        if len(raw_line) < 4:
            continue
        path_part = raw_line[3:].strip()
        if " -> " in path_part:
            path_part = path_part.split(" -> ", 1)[1].strip()
        paths.append(path_part.strip('"'))
    return paths


async def prepare_release(
    *,
    repo_path: Path,
    commit_message: str,
    run_tests: bool = True,
    deploy_livekit: bool = False,
    vault: VaultScope = VaultScope.PERSONAL,
) -> dict[str, Any]:
    """Run pytest, verify zero secrets, create a local commit, and return a pending release envelope.

    NEVER runs `git push` or `lk agent deploy`. Pushing is executed deterministically by
    `mac_relay_worker.py` only after Nikhil confirms via Kairos.
    """
    if vault == VaultScope.COMPANY:
        raise VaultBoundaryViolationError("Company vault cannot prepare releases in personal Jarvis repo.")

    msg = (commit_message or "").strip()
    if not msg:
        return {"ok": False, "error": "commit_message is required."}

    git_bin = _resolve_binary("git") or "git"
    _, branch, _ = await _run_cmd([git_bin, "rev-parse", "--abbrev-ref", "HEAD"], cwd=repo_path)
    branch = branch or "main"
    _, porcelain, _ = await _run_cmd([git_bin, "status", "--porcelain"], cwd=repo_path)
    changed_paths = _parse_porcelain_paths(porcelain)

    blocked = [p for p in changed_paths if is_secret_path(p)]
    if blocked:
        return {
            "ok": False,
            "error": f"Refused to stage secret/env files: {', '.join(blocked)}",
            "blocked_files": blocked,
        }

    tests_output = ""
    if run_tests:
        backend_dir = repo_path / "backend"
        venv_pytest = backend_dir / ".venv" / "bin" / "pytest"
        pytest_cmd = [str(venv_pytest), "-q"] if venv_pytest.is_file() else [sys.executable, "-m", "pytest", "-q"]
        t_rc, t_out, t_err = await _run_cmd(pytest_cmd, cwd=backend_dir, timeout_seconds=180.0)
        tests_output = redact_secrets((t_out + "\n" + t_err).strip())
        if t_rc != 0:
            return {
                "ok": False,
                "error": "pytest failed; release aborted before committing.",
                "tests_passed": False,
                "test_output": tests_output[-1500:],
            }

    committed_new = False
    if changed_paths:
        add_rc, _, add_err = await _run_cmd([git_bin, "add", "-A"], cwd=repo_path)
        if add_rc != 0:
            return {"ok": False, "error": f"git add failed: {add_err}"}

        _, staged_out, _ = await _run_cmd([git_bin, "diff", "--cached", "--name-only"], cwd=repo_path)
        staged_files = [ln.strip() for ln in staged_out.splitlines() if ln.strip()]
        staged_blocked = [p for p in staged_files if is_secret_path(p)]
        if staged_blocked:
            await _run_cmd([git_bin, "reset"], cwd=repo_path)
            return {
                "ok": False,
                "error": f"Unstaged blocked secret files: {', '.join(staged_blocked)}",
                "blocked_files": staged_blocked,
            }

        c_rc, c_out, c_err = await _run_cmd([git_bin, "commit", "-m", msg], cwd=repo_path)
        if c_rc != 0:
            return {"ok": False, "error": f"git commit failed: {c_err or c_out}"}
        committed_new = True
    else:
        rc_ab, ab_out, _ = await _run_cmd(
            [git_bin, "rev-list", "--count", f"origin/{branch}..HEAD"], cwd=repo_path
        )
        ahead_count = int(ab_out) if rc_ab == 0 and ab_out.isdigit() else 0
        if ahead_count <= 0:
            return {
                "ok": False,
                "error": "Working tree is clean and there are no unpushed commits ahead of origin.",
            }

    _, short_sha, _ = await _run_cmd([git_bin, "rev-parse", "--short", "HEAD"], cwd=repo_path)
    _, full_sha, _ = await _run_cmd([git_bin, "rev-parse", "HEAD"], cwd=repo_path)
    _, subject, _ = await _run_cmd([git_bin, "log", "-1", "--pretty=%s"], cwd=repo_path)

    pending_release = {
        "type": "pending_release",
        "branch": branch,
        "commit_sha": short_sha,
        "full_sha": full_sha,
        "commit_message": subject or msg,
        "deploy_livekit": bool(deploy_livekit),
        "tests_passed": bool(run_tests),
    }

    return {
        "ok": True,
        "committed_new": committed_new,
        "branch": branch,
        "commit_sha": short_sha,
        "full_sha": full_sha,
        "commit_message": subject or msg,
        "files_changed": changed_paths,
        "tests_passed": bool(run_tests),
        "test_summary": tests_output.splitlines()[-1] if tests_output else "skipped",
        "deploy_livekit": bool(deploy_livekit),
        "pending_release": pending_release,
    }


async def execute_git_push_and_deploy(
    *,
    repo_path: Path,
    commit_sha: str = "",
    branch: str = "main",
    deploy_livekit: bool = False,
    vault: VaultScope = VaultScope.PERSONAL,
) -> dict[str, Any]:
    """Deterministically push verified local commit(s) to origin and optionally deploy LiveKit."""
    if vault == VaultScope.COMPANY:
        raise VaultBoundaryViolationError("Company vault cannot push or deploy personal Jarvis repo.")

    git_bin = _resolve_binary("git") or "git"
    _, current_branch, _ = await _run_cmd([git_bin, "rev-parse", "--abbrev-ref", "HEAD"], cwd=repo_path)
    target_branch = (branch or current_branch or "main").strip()
    if current_branch and current_branch != target_branch:
        return {
            "ok": False,
            "pushed": False,
            "livekit_deployed": False,
            "spoken_summary": f"Push blocked because the repo is on branch {current_branch}, not {target_branch}.",
            "details": f"Expected branch '{target_branch}', found '{current_branch}'.",
        }

    _, full_sha, _ = await _run_cmd([git_bin, "rev-parse", "HEAD"], cwd=repo_path)
    _, short_sha, _ = await _run_cmd([git_bin, "rev-parse", "--short", "HEAD"], cwd=repo_path)
    expected_sha = (commit_sha or "").strip()
    if expected_sha and not full_sha.startswith(expected_sha):
        return {
            "ok": False,
            "pushed": False,
            "livekit_deployed": False,
            "spoken_summary": (
                f"Push blocked because HEAD is {short_sha}, which does not match approved commit {expected_sha}."
            ),
            "details": f"HEAD={full_sha}, expected_prefix={expected_sha}",
        }

    # Final secret guard across all files in unpushed commits
    rc_files, diff_files_out, _ = await _run_cmd(
        [git_bin, "diff", "--name-only", f"origin/{target_branch}..HEAD"], cwd=repo_path
    )
    if rc_files == 0 and diff_files_out:
        unpushed_files = [ln.strip() for ln in diff_files_out.splitlines() if ln.strip()]
        blocked = [p for p in unpushed_files if is_secret_path(p)]
        if blocked:
            return {
                "ok": False,
                "pushed": False,
                "livekit_deployed": False,
                "spoken_summary": "Push blocked because a secret or environment file was detected in the commit.",
                "details": f"Blocked files in unpushed commits: {', '.join(blocked)}",
            }

    p_rc, p_out, p_err = await _run_cmd(
        [git_bin, "push", "origin", target_branch], cwd=repo_path, timeout_seconds=90.0
    )
    push_detail = redact_secrets((p_out + "\n" + p_err).strip())
    if p_rc != 0:
        return {
            "ok": False,
            "pushed": False,
            "livekit_deployed": False,
            "branch": target_branch,
            "commit_sha": short_sha,
            "spoken_summary": f"Git push to {target_branch} failed: {push_detail[:180]}",
            "details": push_detail,
        }

    livekit_deployed = False
    livekit_detail = ""
    if deploy_livekit:
        lk_bin = _resolve_binary("lk")
        if not lk_bin:
            return {
                "ok": False,
                "pushed": True,
                "livekit_deployed": False,
                "branch": target_branch,
                "commit_sha": short_sha,
                "spoken_summary": (
                    f"Pushed commit {short_sha} to {target_branch}, so Render is deploying, "
                    "but the LiveKit CLI was not found to deploy the voice agent."
                ),
                "details": push_detail,
            }
        lk_rc, lk_out, lk_err = await _run_cmd(
            [lk_bin, "agent", "deploy"], cwd=repo_path / "backend", timeout_seconds=300.0
        )
        livekit_detail = redact_secrets((lk_out + "\n" + lk_err).strip())
        if lk_rc != 0:
            return {
                "ok": False,
                "pushed": True,
                "livekit_deployed": False,
                "branch": target_branch,
                "commit_sha": short_sha,
                "spoken_summary": (
                    f"Pushed commit {short_sha} to {target_branch}, but LiveKit agent deploy failed."
                ),
                "details": f"GIT PUSH:\n{push_detail}\n\nLIVEKIT DEPLOY:\n{livekit_detail}",
            }
        livekit_deployed = True

    if livekit_deployed:
        summary = (
            f"Pushed commit {short_sha} to {target_branch} and deployed the LiveKit voice agent. "
            "Render is auto-deploying the web app now."
        )
    else:
        summary = (
            f"Pushed commit {short_sha} to {target_branch}. Render is auto-deploying your changes now."
        )

    return {
        "ok": True,
        "pushed": True,
        "livekit_deployed": livekit_deployed,
        "branch": target_branch,
        "commit_sha": short_sha,
        "spoken_summary": summary,
        "details": f"GIT PUSH:\n{push_detail}" + (f"\n\nLIVEKIT DEPLOY:\n{livekit_detail}" if livekit_detail else ""),
    }
