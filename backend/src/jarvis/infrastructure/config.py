from functools import lru_cache
from pathlib import Path
import sys
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", ".env.local"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    livekit_url: str = ""
    livekit_api_key: str = ""
    livekit_api_secret: str = ""

    jarvis_stt_model: str = "deepgram/nova-3:multi"
    jarvis_llm_model: str = "openai/gpt-4.1-mini"
    jarvis_tts_model: str = "cartesia/sonic-3.6:4459a9a5-69d6-4680-b970-e13dc51845b6"
    jarvis_tts_speed: float = 0.88

    # Direct AI provider keys (optional; Gemini Desktop / Mac Relay avoids API rate limits)
    google_api_key: str = ""
    gemini_api_key: str = ""
    jarvis_google_search_model: str = "gemini-3.5-flash-lite"

    # Execution mode: auto (cloud on Linux, local_mac on macOS) | local_mac | cloud
    jarvis_execution_mode: Literal["auto", "local_mac", "cloud"] = "auto"

    # Google Workspace MCP integration (Personal vault by default)
    google_workspace_mcp_transport: Literal["disabled", "http", "stdio"] = "disabled"
    google_workspace_mcp_urls: str = ""
    google_workspace_oauth_access_token: str = ""
    google_workspace_oauth_client_id: str = ""
    google_workspace_oauth_client_secret: str = ""
    google_workspace_oauth_refresh_token: str = ""
    google_workspace_mcp_command: str = ""
    google_workspace_mcp_args: str = ""
    google_workspace_mcp_allowed_tools: str = ""
    google_workspace_mcp_max_result_chars: int = 3500
    google_workspace_mcp_timeout_seconds: float = 20.0

    # Local macOS Runner & Orchestrator settings
    # Runner: antigravity_cli (headless agy + direct MCP -> Supabase RTDB) | gemini_desktop (AppleScript)
    jarvis_mac_runner: Literal["antigravity_cli", "gemini_desktop"] = "antigravity_cli"
    antigravity_cli_bin: str = "agy"
    antigravity_cli_mode: str = "accept-edits"
    antigravity_cli_timeout_seconds: float = 300.0
    gemini_desktop_app_name: str = "Gemini"
    gemini_desktop_auto_submit: bool = True
    gemini_desktop_dry_run: bool = False
    jarvis_repo_path: Path = Path("/Users/nikhilprajapati/Desktop/Jarvis")

    # Supabase Realtime Event Bus & Postgres (Personal Vault)
    supabase_url: str = ""
    supabase_publishable_key: str = ""
    supabase_secret_key: str = ""
    supabase_service_role_key: str = ""
    supabase_realtime_table: str = "kairos_events"
    supabase_realtime_topic: str = "responses"
    supabase_mac_tasks_topic: str = "mac_tasks"
    supabase_mac_status_topic: str = "mac_status"
    database_url: str = ""

    telegram_bot_token: str = ""
    telegram_chat_id: str = ""

    ntfy_server_url: str = "https://ntfy.sh"
    ntfy_topic: str = ""

    jarvis_api_token: str = ""
    jarvis_data_dir: Path = Path("data")

    @property
    def effective_google_api_key(self) -> str:
        return self.google_api_key or self.gemini_api_key

    @property
    def effective_supabase_key(self) -> str:
        """Prefer server-side secret/service_role key; fall back to publishable key if set."""
        return (
            self.supabase_secret_key.strip()
            or self.supabase_service_role_key.strip()
            or self.supabase_publishable_key.strip()
        )

    @property
    def effective_is_cloud_mode(self) -> bool:
        if self.jarvis_execution_mode == "cloud":
            return True
        if self.jarvis_execution_mode == "local_mac":
            return False
        return sys.platform != "darwin"


@lru_cache
def get_settings() -> Settings:
    return Settings()
