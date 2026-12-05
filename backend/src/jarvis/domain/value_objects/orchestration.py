from dataclasses import dataclass
from enum import Enum

from jarvis.domain.value_objects.vault import VaultScope


class ExecutionRoute(str, Enum):
    """Target execution surface chosen by the Kairos orchestrator."""

    WORKSPACE_MCP = "workspace_mcp"
    GEMINI_DESKTOP = "gemini_desktop"
    GOOGLE_SEARCH = "google_search"
    LOCAL_VAULT = "local_vault"


@dataclass(frozen=True)
class OrchestrationDecision:
    """Deterministic routing decision produced before invoking any tool."""

    route: ExecutionRoute
    reason: str
    refined_prompt: str
    open_new_chat: bool = False
    requires_confirmation: bool = False
    vault: VaultScope = VaultScope.PERSONAL


@dataclass(frozen=True)
class DesktopDispatchResult:
    """Result returned after dispatching a prompt to Gemini Desktop."""

    dispatched: bool
    app_name: str
    auto_submitted: bool
    outbox_path: str
    message: str
