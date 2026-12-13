"""Supabase Realtime Event Bus (PostgREST publish + Phoenix WebSocket subscriber).

Zero extra SDK dependencies: uses `httpx` to insert rows into `public.kairos_events`
and `websockets` to subscribe to Supabase Realtime `postgres_changes` INSERT events
with periodic heartbeats, exponential-backoff reconnect, and event_id deduplication.
"""

from __future__ import annotations

import asyncio
import json
import logging
import ssl
from collections.abc import AsyncIterator
from urllib.parse import urlparse

import certifi
import httpx
import websockets

from jarvis.domain.entities.events import KairosEvent
from jarvis.domain.value_objects.vault import VaultBoundaryViolationError, VaultScope

logger = logging.getLogger(__name__)


class SupabaseRealtimeEventBus:
    """Pub/Sub event bus backed by Supabase PostgREST + Realtime WebSockets."""

    def __init__(
        self,
        *,
        supabase_url: str,
        api_key: str,
        table: str = "kairos_events",
        schema: str = "public",
        timeout_seconds: float = 15.0,
        heartbeat_seconds: float = 25.0,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._supabase_url = supabase_url.strip().rstrip("/")
        self._api_key = api_key.strip().strip('"').strip("'")
        self._table = table.strip() or "kairos_events"
        self._schema = schema.strip() or "public"
        self._timeout_seconds = timeout_seconds
        self._heartbeat_seconds = heartbeat_seconds
        self._http_client = http_client

    @property
    def is_configured(self) -> bool:
        return bool(self._supabase_url and self._api_key)

    def _rest_endpoint(self) -> str:
        return f"{self._supabase_url}/rest/v1/{self._table}"

    def _realtime_ws_url(self) -> str:
        parsed = urlparse(self._supabase_url)
        ws_scheme = "wss" if parsed.scheme == "https" else "ws"
        host = parsed.netloc or parsed.path
        return f"{ws_scheme}://{host}/realtime/v1/websocket?apikey={self._api_key}&vsn=1.0.0"

    def _headers(self) -> dict[str, str]:
        return {
            "apikey": self._api_key,
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
            "Prefer": "return=representation",
        }

    async def publish(self, event: KairosEvent) -> KairosEvent:
        if event.vault == VaultScope.COMPANY:
            raise VaultBoundaryViolationError(
                "Company vault events cannot be published to personal Supabase Realtime."
            )
        if not self.is_configured:
            raise RuntimeError(
                "Supabase Realtime is not configured. Set SUPABASE_URL and SUPABASE_SECRET_KEY in backend/.env."
            )

        payload = {
            "id": event.id,
            "correlation_id": event.correlation_id,
            "vault": event.vault.value,
            "topic": event.topic,
            "source": event.source,
            "spoken_summary": event.spoken_summary,
            "full_body": event.full_body,
            "created_at": event.created_at,
        }

        if self._http_client is not None:
            response = await self._http_client.post(
                self._rest_endpoint(), headers=self._headers(), json=payload
            )
        else:
            timeout = httpx.Timeout(connect=5.0, read=self._timeout_seconds, write=5.0, pool=5.0)
            async with httpx.AsyncClient(timeout=timeout) as client:
                response = await client.post(
                    self._rest_endpoint(), headers=self._headers(), json=payload
                )

        response.raise_for_status()
        data = response.json()
        row = data[0] if isinstance(data, list) and data else payload
        return KairosEvent(
            id=str(row.get("id", event.id)),
            correlation_id=row.get("correlation_id"),
            vault=VaultScope(row.get("vault", event.vault.value)),
            topic=str(row.get("topic", event.topic)),
            source=str(row.get("source", event.source)),
            spoken_summary=str(row.get("spoken_summary", event.spoken_summary)),
            full_body=str(row.get("full_body") or ""),
            created_at=str(row.get("created_at", event.created_at)),
        )

    async def list_recent_events(
        self,
        *,
        topic: str = "",
        limit: int = 15,
        vault: VaultScope = VaultScope.PERSONAL,
    ) -> list[KairosEvent]:
        """Fetch recent personal-vault events from Supabase PostgREST ordered newest-first."""
        if vault == VaultScope.COMPANY:
            raise VaultBoundaryViolationError(
                "Company vault events cannot be queried from personal Supabase Realtime."
            )
        if not self.is_configured:
            raise RuntimeError(
                "Supabase Realtime is not configured. Set SUPABASE_URL and SUPABASE_SECRET_KEY in backend/.env."
            )

        clamped_limit = max(1, min(int(limit), 50))
        params: dict[str, str] = {
            "vault": f"eq.{vault.value}",
            "order": "created_at.desc",
            "limit": str(clamped_limit),
        }
        cleaned_topic = topic.strip()
        if cleaned_topic:
            params["topic"] = f"eq.{cleaned_topic}"

        if self._http_client is not None:
            response = await self._http_client.get(
                self._rest_endpoint(), headers=self._headers(), params=params
            )
        else:
            timeout = httpx.Timeout(connect=5.0, read=self._timeout_seconds, write=5.0, pool=5.0)
            async with httpx.AsyncClient(timeout=timeout) as client:
                response = await client.get(
                    self._rest_endpoint(), headers=self._headers(), params=params
                )

        response.raise_for_status()
        rows = response.json()
        if not isinstance(rows, list):
            return []

        events: list[KairosEvent] = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            events.append(
                KairosEvent(
                    id=str(row.get("id", "")),
                    correlation_id=row.get("correlation_id"),
                    vault=VaultScope(row.get("vault", vault.value)),
                    topic=str(row.get("topic", "")),
                    source=str(row.get("source", "unknown")),
                    spoken_summary=str(row.get("spoken_summary", "")),
                    full_body=str(row.get("full_body") or ""),
                    created_at=str(row.get("created_at", "")),
                )
            )
        return events

    async def check_health(
        self,
        *,
        vault: VaultScope = VaultScope.PERSONAL,
    ) -> dict[str, object]:
        """Check Supabase PostgREST connectivity and fetch latest Mac Relay heartbeat."""
        if vault == VaultScope.COMPANY:
            raise VaultBoundaryViolationError(
                "Company vault cannot check personal Supabase health."
            )
        if not self.is_configured:
            return {
                "configured": False,
                "ok": False,
                "table": self._table,
                "error": "Supabase URL or API key is not configured.",
            }

        loop = asyncio.get_running_loop()
        started = loop.time()
        try:
            heartbeats = await self.list_recent_events(
                topic="mac_status", limit=1, vault=vault
            )
            elapsed_ms = round((loop.time() - started) * 1000.0, 1)
            latest_hb = heartbeats[0] if heartbeats else None
            return {
                "configured": True,
                "ok": True,
                "table": self._table,
                "latency_ms": elapsed_ms,
                "latest_mac_status": (
                    {
                        "created_at": latest_hb.created_at,
                        "source": latest_hb.source,
                        "spoken_summary": latest_hb.spoken_summary,
                    }
                    if latest_hb
                    else None
                ),
            }
        except Exception as exc:
            elapsed_ms = round((loop.time() - started) * 1000.0, 1)
            return {
                "configured": True,
                "ok": False,
                "table": self._table,
                "latency_ms": elapsed_ms,
                "error": str(exc),
            }

    @staticmethod
    def build_join_payload(
        *,
        schema: str,
        table: str,
        vault: VaultScope,
        api_key: str,
        ref: str = "1",
    ) -> dict:
        return {
            "topic": f"realtime:{schema}:{table}",
            "event": "phx_join",
            "payload": {
                "config": {
                    "broadcast": {"self": False},
                    "presence": {"key": ""},
                    "postgres_changes": [
                        {
                            "event": "INSERT",
                            "schema": schema,
                            "table": table,
                            "filter": f"vault=eq.{vault.value}",
                        }
                    ],
                },
                "access_token": api_key,
            },
            "ref": ref,
        }

    @staticmethod
    def parse_realtime_frame(
        raw_frame: str,
        *,
        expected_topic: str,
        expected_vault: VaultScope = VaultScope.PERSONAL,
    ) -> KairosEvent | None:
        """Parse a Supabase Realtime Phoenix frame into a KairosEvent if it matches topic & vault."""
        try:
            frame = json.loads(raw_frame)
        except json.JSONDecodeError:
            return None

        if frame.get("event") != "postgres_changes":
            return None

        data = (frame.get("payload") or {}).get("data") or {}
        if data.get("type") != "INSERT":
            return None

        record = data.get("record") or {}
        if not record:
            return None

        record_vault = str(record.get("vault", ""))
        record_topic = str(record.get("topic", ""))
        spoken = str(record.get("spoken_summary", "")).strip()
        if record_vault != expected_vault.value or record_topic != expected_topic or not spoken:
            return None

        return KairosEvent(
            id=str(record.get("id", "")),
            correlation_id=record.get("correlation_id"),
            vault=VaultScope(record_vault),
            topic=record_topic,
            source=str(record.get("source", "unknown")),
            spoken_summary=spoken,
            full_body=str(record.get("full_body") or ""),
            created_at=str(record.get("created_at", "")),
        )

    async def subscribe(
        self,
        topic: str,
        *,
        vault: VaultScope = VaultScope.PERSONAL,
    ) -> AsyncIterator[KairosEvent]:
        if vault == VaultScope.COMPANY:
            raise VaultBoundaryViolationError(
                "Company vault topics cannot be subscribed to on the personal Supabase Realtime bus."
            )
        if not self.is_configured:
            return

        seen_ids: set[str] = set()
        backoff = 1.0
        ws_url = self._realtime_ws_url()
        ssl_context = (
            ssl.create_default_context(cafile=certifi.where())
            if ws_url.startswith("wss://")
            else None
        )

        while True:
            heartbeat_task: asyncio.Task[None] | None = None
            try:
                async with websockets.connect(
                    ws_url,
                    ssl=ssl_context,
                    ping_interval=20,
                    ping_timeout=20,
                ) as ws:
                    backoff = 1.0
                    join_msg = self.build_join_payload(
                        schema=self._schema,
                        table=self._table,
                        vault=vault,
                        api_key=self._api_key,
                    )
                    await ws.send(json.dumps(join_msg))

                    async def _heartbeat() -> None:
                        ref_num = 2
                        while True:
                            await asyncio.sleep(self._heartbeat_seconds)
                            hb = {
                                "topic": "phoenix",
                                "event": "heartbeat",
                                "payload": {},
                                "ref": str(ref_num),
                            }
                            ref_num += 1
                            await ws.send(json.dumps(hb))

                    heartbeat_task = asyncio.create_task(_heartbeat())

                    async for raw in ws:
                        if not isinstance(raw, str):
                            continue
                        event = self.parse_realtime_frame(
                            raw, expected_topic=topic, expected_vault=vault
                        )
                        if event is None:
                            continue
                        if event.id and event.id in seen_ids:
                            continue
                        if event.id:
                            seen_ids.add(event.id)
                            if len(seen_ids) > 500:
                                seen_ids.clear()
                        yield event
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning(
                    "Supabase Realtime WebSocket disconnected (%s); reconnecting in %.1fs...",
                    exc,
                    backoff,
                )
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2.0, 30.0)
            finally:
                if heartbeat_task and not heartbeat_task.done():
                    heartbeat_task.cancel()
                    await asyncio.gather(heartbeat_task, return_exceptions=True)
