import httpx
import pytest

from jarvis.domain.value_objects.vault import VaultBoundaryViolationError, VaultScope
from jarvis.infrastructure.config import Settings
from jarvis.infrastructure.mcp.google_workspace_mcp import (
    GoogleOAuthTokenManager,
    build_workspace_mcp_specs,
    truncate_mcp_text,
)
from jarvis.infrastructure.search.gemini_search_gateway import GeminiGoogleSearchGateway


def test_workspace_mcp_disabled_returns_empty() -> None:
    settings = Settings(google_workspace_mcp_transport="disabled")
    assert build_workspace_mcp_specs(settings) == []


def test_workspace_mcp_http_parses_urls_and_allowlist() -> None:
    settings = Settings(
        google_workspace_mcp_transport="http",
        google_workspace_mcp_urls=(
            "https://gmailmcp.googleapis.com/mcp/v1, "
            "https://calendarmcp.googleapis.com/mcp/v1"
        ),
        google_workspace_mcp_allowed_tools="search_messages, list_events",
    )
    specs = build_workspace_mcp_specs(settings, vault=VaultScope.PERSONAL)
    assert len(specs) == 2
    assert specs[0].id == "gws-gmailmcp"
    assert specs[0].url == "https://gmailmcp.googleapis.com/mcp/v1"
    assert specs[0].allowed_tools == ["search_messages", "list_events"]
    assert specs[1].id == "gws-calendarmcp"


def test_workspace_mcp_stdio_parses_command_and_args() -> None:
    settings = Settings(
        google_workspace_mcp_transport="stdio",
        google_workspace_mcp_command="uvx",
        google_workspace_mcp_args="workspace-mcp --read-only",
    )
    specs = build_workspace_mcp_specs(settings, vault=VaultScope.PERSONAL)
    assert len(specs) == 1
    assert specs[0].id == "gws-stdio"
    assert specs[0].command == "uvx"
    assert specs[0].args == ["workspace-mcp", "--read-only"]


def test_workspace_mcp_blocks_company_vault_in_personal_agent() -> None:
    settings = Settings(
        google_workspace_mcp_transport="http",
        google_workspace_mcp_urls="https://gmailmcp.googleapis.com/mcp/v1",
    )
    with pytest.raises(VaultBoundaryViolationError):
        build_workspace_mcp_specs(settings, vault=VaultScope.COMPANY)


def test_truncate_mcp_text_preserves_short_and_clips_long() -> None:
    assert truncate_mcp_text("short", max_chars=20) == "short"
    clipped = truncate_mcp_text("a" * 50, max_chars=10)
    assert clipped.startswith("a" * 10)
    assert "[truncated for voice summary]" in clipped


async def test_google_oauth_token_manager_refreshes_token() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://oauth2.googleapis.com/token"
        return httpx.Response(200, json={"access_token": "fresh-token-123", "expires_in": 3600})

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as client:
        manager = GoogleOAuthTokenManager(
            client_id="cid",
            client_secret="csec",
            refresh_token="rtok",
            http_client=client,
        )
        token = await manager.get_access_token()
        assert token == "fresh-token-123"


async def test_gemini_google_search_gateway_parses_grounded_answer() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert "generateContent" in str(request.url)
        assert request.headers.get("x-goog-api-key") == "test-key"
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [{"text": "Mumbai weather is 29 degrees and mostly clear."}]
                        },
                        "groundingMetadata": {
                            "groundingChunks": [
                                {
                                    "web": {
                                        "title": "IMD Weather",
                                        "uri": "https://mausam.imd.gov.in/",
                                    }
                                }
                            ]
                        },
                    }
                ]
            },
        )

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as client:
        gateway = GeminiGoogleSearchGateway(api_key='"test-key"', http_client=client)
        result = await gateway.search("Mumbai weather today", vault=VaultScope.PERSONAL)
        assert "29 degrees" in result.answer
        assert len(result.sources) == 1
        assert result.sources[0].title == "IMD Weather"
        assert "IMD Weather" in result.to_spoken_summary()


async def test_gemini_google_search_gateway_falls_back_from_deprecated_model() -> None:
    seen_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        if "gemini-2.5-flash" in str(request.url):
            return httpx.Response(404, json={"error": {"message": "Model no longer available"}})
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {"content": {"parts": [{"text": "Fallback model succeeded: 28 degrees."}]}}
                ]
            },
        )

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as client:
        gateway = GeminiGoogleSearchGateway(
            api_key="test-key", model="gemini-2.5-flash", http_client=client
        )
        result = await gateway.search("Mumbai weather", vault=VaultScope.PERSONAL)
        assert "Fallback model succeeded" in result.answer
        assert any("gemini-3.5-flash-lite" in url for url in seen_urls)


async def test_gemini_google_search_gateway_returns_clean_error_on_auth_failure() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"error": {"message": "API key not valid"}})

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as client:
        gateway = GeminiGoogleSearchGateway(api_key="bad-key", http_client=client)
        result = await gateway.search("Mumbai weather")
        assert "rejected the Gemini API key" in result.answer


async def test_gemini_google_search_gateway_handles_missing_key_and_company_vault() -> None:
    gateway = GeminiGoogleSearchGateway(api_key="")
    res = await gateway.search("latest python release")
    assert "GOOGLE_API_KEY" in res.answer

    with pytest.raises(VaultBoundaryViolationError):
        await gateway.search("internal company issue", vault=VaultScope.COMPANY)
