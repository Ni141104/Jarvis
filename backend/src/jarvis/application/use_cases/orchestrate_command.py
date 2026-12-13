"""Deterministic command orchestrator for Kairos (JARVIS).

Follows AGENTS.md Principle #1 ("Automation First, Autonomy Second"):
routes spoken commands deterministically with zero extra LLM cost to:
- `GEMINI_DESKTOP` (existing chat): Code changes, self-upgrades to the Jarvis repo,
  running tests, creating new flows, deep synthesis, or explicit Gemini requests.
- `GEMINI_DESKTOP` (new chat): Any use case requiring live Google Web Search
  (avoids Gemini API free-tier search grounding rate limits while keeping coding
  threads clean).
- `WORKSPACE_MCP`: Personal Gmail, Calendar, Drive, Docs, Sheets, and Tasks
  operations handled via connected Google Workspace MCP tools.
- `LOCAL_VAULT`: Morning newspaper briefing or quick local notes.
"""

from __future__ import annotations

import re

from jarvis.domain.value_objects.orchestration import ExecutionRoute, OrchestrationDecision
from jarvis.domain.value_objects.vault import VaultBoundaryViolationError, VaultScope

_EXPLICIT_DESKTOP_PATTERNS = (
    r"\bgemini\s+desktop\b",
    r"\bopen\s+gemini\b",
    r"\bask\s+gemini\b",
    r"\buse\s+gemini\b",
    r"\bsend\s+to\s+gemini\b",
)

_CODING_AND_DEEP_WORK_PATTERNS = (
    r"\b(codebase|repo|repository|refactor|debug|pytest|unit\s+tests?|integration\s+tests?|test\s+suite|run\s+tests?)\b",
    r"\b(implement|build|create|add|upgrade|modify|edit|fix)\b.{0,40}\b(feature|flow|module|script|endpoint|agent|tool|file|jarvis|kairos|backend)\b",
    r"\b(git\s+(commit|push|branch|pr|pull\s+request)|deploy|docker|ci/cd)\b",
    r"\b(deep\s+research|analyze\s+all|compare\s+across|synthesize|write\s+a\s+full\s+report)\b",
)

_WORKSPACE_MCP_PATTERNS = (
    r"\b(gmail|email|emails|inbox|unread|mail)\b",
    r"\b(calendar|meeting|meetings|schedule|event|events|appointment|free\s+slot)\b",
    r"\b(google\s+drive|my\s+drive|google\s+docs?|google\s+sheets?|google\s+tasks?|to-?do\s+list)\b",
)

_LOCAL_VAULT_PATTERNS = (
    r"\b(morning\s+newspaper|daily\s+briefing|read\s+my\s+briefing)\b",
    r"\b(save\s+(a\s+)?(quick\s+)?note|take\s+a\s+note|note\s+this\s+down)\b",
)

_GOOGLE_WEB_SEARCH_PATTERNS = (
    r"\b(google\s+search|web\s+search|search\s+the\s+web|search\s+online|look\s+up)\b",
    r"\b(latest\s+news|current|today'?s|live|real-?time|weather|forecast|stock\s+price|score|exchange\s+rate|price\s+of)\b",
)

_DESTRUCTIVE_OR_EXTERNAL_PATTERNS = (
    r"\b(git\s+push|force\s+push|rm\s+-rf|delete\s+(all|files?|branch|repo|database)|drop\s+table|deploy\s+to\s+prod)\b",
)


def _matches_any(text: str, patterns: tuple[str, ...]) -> bool:
    return any(re.search(pattern, text, flags=re.IGNORECASE) for pattern in patterns)


class OrchestrateCommandUseCase:
    """Decides whether Kairos should use Gemini Desktop, Workspace MCP, or Local Vault."""

    def __init__(self, *, repo_path: str = "/Users/nikhilprajapati/Desktop/Jarvis") -> None:
        self._repo_path = repo_path

    def decide(
        self,
        instruction: str,
        *,
        vault: VaultScope = VaultScope.PERSONAL,
    ) -> OrchestrationDecision:
        if vault == VaultScope.COMPANY:
            raise VaultBoundaryViolationError(
                "Company vault instructions cannot be routed through the personal Kairos "
                "orchestrator. Keep company tasks isolated on the work laptop."
            )

        cleaned = instruction.strip()
        if not cleaned:
            return OrchestrationDecision(
                route=ExecutionRoute.LOCAL_VAULT,
                reason="Empty instruction received.",
                refined_prompt="",
                open_new_chat=False,
                requires_confirmation=False,
                vault=vault,
            )

        requires_confirmation = _matches_any(cleaned, _DESTRUCTIVE_OR_EXTERNAL_PATTERNS)

        # 1. Explicit Gemini Desktop request or codebase/self-upgrade/deep-work tasks (existing chat)
        if _matches_any(cleaned, _EXPLICIT_DESKTOP_PATTERNS) or _matches_any(
            cleaned, _CODING_AND_DEEP_WORK_PATTERNS
        ):
            refined = (
                f"Task dispatched by Kairos (working directory: {self._repo_path}):\n"
                f"{cleaned}\n\n"
                "Follow AGENTS.md and project_jarvis_global_engineering_standards.md. "
                "Use `kairos-ops` (`tail_mac_relay_logs`, `get_livekit_status`, `git_status_and_diff`) "
                "and `kairos-supabase-notifier` (`query_failed_events`, `query_recent_events`, "
                "`check_supabase_health`) when diagnosing issues. Never read or stage `.env` or secrets. "
                "For code changes, run pytest and call `prepare_release` to commit and request Nikhil's "
                "push confirmation—never run raw `git push` directly."
            )
            return OrchestrationDecision(
                route=ExecutionRoute.GEMINI_DESKTOP,
                reason="Requires codebase editing, testing, deep synthesis, or explicit Gemini Desktop execution.",
                refined_prompt=refined,
                open_new_chat=False,
                requires_confirmation=requires_confirmation,
                vault=vault,
            )

        # 2. Personal Google Workspace tasks via connected Google Workspace MCP tools
        if _matches_any(cleaned, _WORKSPACE_MCP_PATTERNS):
            return OrchestrationDecision(
                route=ExecutionRoute.WORKSPACE_MCP,
                reason="Personal Google Workspace task suited for connected Google Workspace MCP tools.",
                refined_prompt=cleaned,
                open_new_chat=False,
                requires_confirmation=requires_confirmation,
                vault=vault,
            )

        # 3. Local personal vault shortcuts (morning newspaper, quick notes)
        if _matches_any(cleaned, _LOCAL_VAULT_PATTERNS):
            return OrchestrationDecision(
                route=ExecutionRoute.LOCAL_VAULT,
                reason="Handled directly by local personal vault tools.",
                refined_prompt=cleaned,
                open_new_chat=False,
                requires_confirmation=False,
                vault=vault,
            )

        # 4. Any use case requiring live Google Web Search -> active connected Gemini Desktop chat
        # (keeps connected folder access so Mac Edge Worker auto-publishes replies to Supabase Realtime)
        if _matches_any(cleaned, _GOOGLE_WEB_SEARCH_PATTERNS):
            refined = (
                "Use live Google Web Search to answer this request accurately and concisely "
                "for voice playback:\n"
                f"{cleaned}"
            )
            return OrchestrationDecision(
                route=ExecutionRoute.GEMINI_DESKTOP,
                reason="Requires live Google Web Search in connected Gemini Desktop chat.",
                refined_prompt=refined,
                open_new_chat=False,
                requires_confirmation=False,
                vault=vault,
            )

        # 5. Long/complex reasoning or general queries -> active connected Gemini Desktop chat
        if len(cleaned.split()) >= 18:
            return OrchestrationDecision(
                route=ExecutionRoute.GEMINI_DESKTOP,
                reason="Long, multi-part instruction delegated to Gemini Desktop for deeper reasoning.",
                refined_prompt=cleaned,
                open_new_chat=False,
                requires_confirmation=requires_confirmation,
                vault=vault,
            )

        return OrchestrationDecision(
            route=ExecutionRoute.GEMINI_DESKTOP,
            reason="General web-grounded lookup routed to connected Gemini Desktop chat.",
            refined_prompt=(
                "Use live Google Web Search if needed to answer this concisely for voice playback:\n"
                f"{cleaned}"
            ),
            open_new_chat=False,
            requires_confirmation=False,
            vault=vault,
        )
