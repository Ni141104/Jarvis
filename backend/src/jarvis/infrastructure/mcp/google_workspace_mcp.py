"""Google Workspace MCP connector with strict VaultScope isolation.

Supports two MCP transport modes so the voice agent can act as a working hand
over Gmail, Calendar, Drive, Docs, and Tasks:
1. Streamable HTTP (`http`) — connects to Google's official remote Workspace MCP
   endpoints (e.g., https://gmailmcp.googleapis.com/mcp/v1) or a self-hosted
   HTTP MCP server using OAuth 2.0 Bearer tokens.
2. Local Stdio (`stdio`) — spawns a local MCP server (such as `uvx workspace-mcp`)
   over stdin/stdout.
"""

from __future__ import annotations

import json
import logging
import shlex
import time
from dataclasses import dataclass, field
from typing import Any, Literal

import httpx

from jarvis.domain.value_objects.vault import VaultBoundaryViolationError, VaultScope
from jarvis.infrastructure.config import Settings

logger = logging.getLogger(__name__)

GOOGLE_OAUTH_TOKEN_URL = "https://oauth2.googleapis.com/token"


@dataclass(frozen=True)
class WorkspaceMcpSpec:
    """Validated specification for a single Google Workspace MCP server."""

    id: str
    transport: Literal["http", "stdio"]
    vault: VaultScope
    url: str = ""
    command: str = ""
    args: list[str] = field(default_factory=list)
    allowed_tools: list[str] | None = None
    timeout_seconds: float = 20.0


class GoogleOAuthTokenManager:
    """Manages OAuth 2.0 Bearer tokens for remote Google Workspace MCP endpoints."""

    def __init__(
        self,
        *,
        access_token: str = "",
        client_id: str = "",
        client_secret: str = "",
        refresh_token: str = "",
        token_url: str = GOOGLE_OAUTH_TOKEN_URL,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._access_token = access_token.strip()
        self._client_id = client_id.strip()
        self._client_secret = client_secret.strip()
        self._refresh_token = refresh_token.strip()
        self._token_url = token_url
        self._http_client = http_client
        self._expires_at: float = 0.0

    @property
    def can_refresh(self) -> bool:
        return bool(self._client_id and self._client_secret and self._refresh_token)

    async def get_access_token(self) -> str:
        """Return a valid OAuth access token, refreshing it if needed."""
        now = time.monotonic()
        if self._access_token and (not self.can_refresh or now < self._expires_at - 60):
            return self._access_token

        if not self.can_refresh:
            return self._access_token

        payload = {
            "client_id": self._client_id,
            "client_secret": self._client_secret,
            "refresh_token": self._refresh_token,
            "grant_type": "refresh_token",
        }

        if self._http_client is not None:
            response = await self._http_client.post(self._token_url, data=payload)
        else:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.post(self._token_url, data=payload)

        response.raise_for_status()
        data = response.json()
        token = str(data.get("access_token", "")).strip()
        if not token:
            raise RuntimeError("Google OAuth token refresh response did not include access_token.")

        expires_in = float(data.get("expires_in", 3600))
        self._access_token = token
        self._expires_at = time.monotonic() + expires_in
        return self._access_token


def _parse_csv(raw: str) -> list[str]:
    return [item.strip() for item in raw.split(",") if item.strip()]


def _derive_server_id(url: str, index: int) -> str:
    cleaned = url.replace("https://", "").replace("http://", "").split("/")[0]
    prefix = cleaned.split(".")[0] if cleaned else f"server-{index}"
    safe = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in prefix)
    return f"gws-{safe or index}"


def truncate_mcp_text(text: str, *, max_chars: int = 3500) -> str:
    """Truncate large MCP payloads so spoken voice replies stay fast and focused."""
    if max_chars <= 0 or len(text) <= max_chars:
        return text
    return f"{text[:max_chars].rstrip()}\n...[truncated for voice summary]"


def build_workspace_mcp_specs(
    settings: Settings,
    *,
    vault: VaultScope = VaultScope.PERSONAL,
) -> list[WorkspaceMcpSpec]:
    """Build validated Google Workspace MCP server specs for the requested vault.

    Enforces strict vault isolation: `VaultScope.COMPANY` is blocked from personal
    voice sessions until an authorized company-isolated boundary is configured.
    """
    if vault == VaultScope.COMPANY:
        raise VaultBoundaryViolationError(
            "Company vault MCP servers cannot be loaded into the personal voice agent. "
            "Keep company Workspace/Cursor MCPs isolated on the company device."
        )

    transport = settings.google_workspace_mcp_transport
    if transport == "disabled":
        return []

    allowed_tools = _parse_csv(settings.google_workspace_mcp_allowed_tools) or None

    if transport == "http":
        urls = _parse_csv(settings.google_workspace_mcp_urls)
        return [
            WorkspaceMcpSpec(
                id=_derive_server_id(url, idx),
                transport="http",
                vault=vault,
                url=url,
                allowed_tools=allowed_tools,
                timeout_seconds=settings.google_workspace_mcp_timeout_seconds,
            )
            for idx, url in enumerate(urls, start=1)
        ]

    if transport == "stdio":
        command = settings.google_workspace_mcp_command.strip()
        if not command:
            return []
        args = shlex.split(settings.google_workspace_mcp_args) if settings.google_workspace_mcp_args else []
        return [
            WorkspaceMcpSpec(
                id="gws-stdio",
                transport="stdio",
                vault=vault,
                command=command,
                args=args,
                allowed_tools=allowed_tools,
                timeout_seconds=settings.google_workspace_mcp_timeout_seconds,
            )
        ]

    return []


async def build_livekit_mcp_toolsets(
    settings: Settings,
    *,
    vault: VaultScope = VaultScope.PERSONAL,
    token_manager: GoogleOAuthTokenManager | None = None,
) -> list[Any]:
    """Instantiate LiveKit `MCPToolset` objects for Google Workspace MCP servers.

    Uses LiveKit Agents 1.8+ `MCPToolset` (non-deprecated) with a voice-safe
    result truncator. Returns an empty list if disabled or if `livekit-agents[mcp]`
    is not yet installed.
    """
    specs = build_workspace_mcp_specs(settings, vault=vault)
    if not specs:
        return []

    try:
        from livekit.agents import mcp
    except ImportError:
        logger.warning(
            "Google Workspace MCP is enabled, but the optional 'mcp' package is not installed. "
            "Run: pip install 'livekit-agents[mcp]'"
        )
        return []

    manager = token_manager or GoogleOAuthTokenManager(
        access_token=settings.google_workspace_oauth_access_token,
        client_id=settings.google_workspace_oauth_client_id,
        client_secret=settings.google_workspace_oauth_client_secret,
        refresh_token=settings.google_workspace_oauth_refresh_token,
    )

    max_chars = settings.google_workspace_mcp_max_result_chars

    def _voice_result_resolver(ctx: Any) -> str:
        if len(ctx.result.content) == 1:
            raw = str(ctx.result.content[0].model_dump_json(by_alias=True))
        elif len(ctx.result.content) > 1:
            raw = json.dumps(
                [item.model_dump(by_alias=True) for item in ctx.result.content],
                ensure_ascii=False,
            )
        else:
            raw = "Tool returned no content."
        return truncate_mcp_text(raw, max_chars=max_chars)

    headers: dict[str, str] = {}
    if any(spec.transport == "http" for spec in specs):
        token = await manager.get_access_token()
        if token:
            headers["Authorization"] = f"Bearer {token}"

    toolsets: list[Any] = []
    for spec in specs:
        if spec.transport == "http":
            server = mcp.MCPServerHTTP(
                url=spec.url,
                transport_type="streamable_http",
                allowed_tools=spec.allowed_tools,
                headers=headers or None,
                client_session_timeout_seconds=spec.timeout_seconds,
                tool_result_resolver=_voice_result_resolver,
            )
        else:
            server = mcp.MCPServerStdio(
                command=spec.command,
                args=spec.args,
                client_session_timeout_seconds=spec.timeout_seconds,
                tool_result_resolver=_voice_result_resolver,
            )

        toolsets.append(mcp.MCPToolset(id=spec.id, mcp_server=server))

    return toolsets
