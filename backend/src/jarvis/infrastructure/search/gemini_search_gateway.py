"""Gemini API Google Search grounding gateway over HTTPX."""

from __future__ import annotations

import logging

import httpx

from jarvis.domain.gateways.protocols import WebSearchResult, WebSearchSource
from jarvis.domain.value_objects.vault import VaultBoundaryViolationError, VaultScope

logger = logging.getLogger(__name__)

GEMINI_GENERATE_CONTENT_URL = (
    "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
)

DEFAULT_SEARCH_MODEL = "gemini-3.5-flash-lite"
FALLBACK_SEARCH_MODELS = ("gemini-3.5-flash-lite", "gemini-3.8-flash")


class GeminiGoogleSearchGateway:
    """Runs live Google Search via Gemini API grounding (`tools: [{"google_search": {}}]`)."""

    def __init__(
        self,
        *,
        api_key: str,
        model: str = DEFAULT_SEARCH_MODEL,
        timeout_seconds: float = 20.0,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._api_key = api_key.strip().strip('"').strip("'")
        self._model = (model or DEFAULT_SEARCH_MODEL).strip() or DEFAULT_SEARCH_MODEL
        self._timeout_seconds = timeout_seconds
        self._http_client = http_client

    def _candidate_models(self) -> list[str]:
        ordered = [self._model]
        for fallback in FALLBACK_SEARCH_MODELS:
            if fallback not in ordered:
                ordered.append(fallback)
        return ordered

    async def _post_request(self, url: str, payload: dict) -> httpx.Response:
        headers = {
            "x-goog-api-key": self._api_key,
            "Content-Type": "application/json",
        }
        if self._http_client is not None:
            return await self._http_client.post(url, headers=headers, json=payload)
        async with httpx.AsyncClient(timeout=self._timeout_seconds) as client:
            return await client.post(url, headers=headers, json=payload)

    async def search(
        self,
        query: str,
        *,
        vault: VaultScope = VaultScope.PERSONAL,
    ) -> WebSearchResult:
        if vault == VaultScope.COMPANY:
            raise VaultBoundaryViolationError(
                "Company vault queries cannot be sent to a personal Gemini API search gateway."
            )

        cleaned_query = query.strip()
        if not cleaned_query:
            return WebSearchResult(query="", answer="Please provide a search query.")

        if not self._api_key:
            return WebSearchResult(
                query=cleaned_query,
                answer=(
                    "Google Search is not configured yet. Set GOOGLE_API_KEY (or GEMINI_API_KEY) "
                    "in backend/.env to enable live web search."
                ),
            )

        payload = {
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {
                            "text": (
                                "Answer concisely in 2-3 plain spoken sentences suitable for a voice "
                                "assistant, grounded in live Google Search results. Avoid markdown.\n\n"
                                f"Query: {cleaned_query}"
                            )
                        }
                    ],
                }
            ],
            "tools": [{"google_search": {}}],
        }

        last_status: int | None = None
        last_detail = ""

        for model_name in self._candidate_models():
            url = GEMINI_GENERATE_CONTENT_URL.format(model=model_name)
            try:
                response = await self._post_request(url, payload)
            except httpx.RequestError as exc:
                logger.warning("Gemini Google Search network error on %s: %s", model_name, exc)
                return WebSearchResult(
                    query=cleaned_query,
                    answer="I couldn't reach Google Search right now due to a network error.",
                )

            if response.status_code == 200:
                return self._parse_response(cleaned_query, response.json())

            last_status = response.status_code
            try:
                err_body = response.json()
                last_detail = str((err_body.get("error") or {}).get("message", "")).strip()
            except ValueError:
                last_detail = response.text[:200].strip()

            logger.warning(
                "Gemini Google Search HTTP %s on model %s: %s",
                last_status,
                model_name,
                last_detail,
            )

            # Retry next fallback model only if the requested model is unavailable/deprecated
            if last_status in (400, 404):
                continue
            break

        if last_status in (401, 403):
            return WebSearchResult(
                query=cleaned_query,
                answer=(
                    "Google rejected the Gemini API key. Check GOOGLE_API_KEY in backend/.env "
                    "and make sure the Generative Language API is enabled on your key."
                ),
            )
        if last_status == 429:
            return WebSearchResult(
                query=cleaned_query,
                answer="Google Search hit the free-tier rate limit. Wait a moment and try again.",
            )
        return WebSearchResult(
            query=cleaned_query,
            answer=(
                f"Google Search returned status {last_status or 'unknown'}"
                + (f": {last_detail}" if last_detail else ".")
            ),
        )

    @staticmethod
    def _parse_response(query: str, body: dict) -> WebSearchResult:
        candidates = body.get("candidates") or []
        if not candidates:
            return WebSearchResult(
                query=query,
                answer="I couldn't find any Google Search results for that query.",
            )

        first = candidates[0]
        parts = (first.get("content") or {}).get("parts") or []
        text_chunks = [part.get("text", "").strip() for part in parts if part.get("text")]
        answer = " ".join(chunk for chunk in text_chunks if chunk).strip()
        if not answer:
            answer = "I found search results, but couldn't summarize a clear answer."

        grounding = first.get("groundingMetadata") or {}
        chunks = grounding.get("groundingChunks") or []
        sources: list[WebSearchSource] = []
        seen_urls: set[str] = set()
        for chunk in chunks:
            web = chunk.get("web") or {}
            uri = str(web.get("uri", "")).strip()
            title = str(web.get("title", "")).strip() or uri
            if uri and uri not in seen_urls:
                seen_urls.add(uri)
                sources.append(WebSearchSource(title=title, url=uri))

        return WebSearchResult(query=query, answer=answer, sources=sources)
