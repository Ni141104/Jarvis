"""Cloud-to-Mac remote hand that dispatches Gemini Desktop tasks over Supabase Realtime.

When Kairos runs on a Linux cloud server, AppleScript is unavailable locally.
This adapter publishes structured task envelopes to `topic="mac_tasks"` in
Supabase Realtime; the outbound-only Mac Edge Worker (`jarvis.mac_relay_worker`)
receives them instantly and drives Gemini Desktop on the user's MacBook.
"""

from __future__ import annotations

import json

from jarvis.domain.entities.events import KairosEvent
from jarvis.domain.gateways.protocols import EventBusGateway
from jarvis.domain.value_objects.orchestration import DesktopDispatchResult
from jarvis.domain.value_objects.vault import VaultBoundaryViolationError, VaultScope


class RemoteMacDesktopHand:
    """Publishes Gemini Desktop tasks to Supabase Realtime for the Mac Edge Worker."""

    def __init__(
        self,
        *,
        event_bus: EventBusGateway,
        mac_tasks_topic: str = "mac_tasks",
        app_name: str = "Gemini",
    ) -> None:
        self._event_bus = event_bus
        self._mac_tasks_topic = mac_tasks_topic.strip() or "mac_tasks"
        self._app_name = app_name.strip() or "Gemini"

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
                "Company vault prompts cannot be relayed to the personal Mac Edge Worker."
            )

        if not self._event_bus.is_configured:
            return DesktopDispatchResult(
                dispatched=False,
                app_name=self._app_name,
                auto_submitted=False,
                outbox_path="",
                message=(
                    "Supabase Realtime is not configured on Cloud Kairos. Set SUPABASE_URL "
                    "and SUPABASE_SECRET_KEY to relay tasks to your MacBook."
                ),
            )

        payload = {
            "action": "gemini_desktop",
            "prompt": prompt.strip(),
            "new_chat": new_chat,
            "auto_submit": auto_submit,
            "expect_reply_file": expect_reply_file,
        }
        event = KairosEvent(
            topic=self._mac_tasks_topic,
            source="cloud_kairos",
            spoken_summary=f"Dispatching to MacBook {self._app_name}: {prompt.strip()[:120]}",
            full_body=json.dumps(payload, ensure_ascii=False),
            vault=vault,
        )
        published = await self._event_bus.publish(event)
        return DesktopDispatchResult(
            dispatched=True,
            app_name=f"{self._app_name} (Mac Relay)",
            auto_submitted=auto_submit,
            outbox_path=f"supabase:{self._mac_tasks_topic}:{published.id}",
            message=(
                f"Sent task to your MacBook Edge Worker over Supabase Realtime "
                f"(event {published.id[:8]})."
            ),
        )

    async def read_latest_reply(self, *, vault: VaultScope = VaultScope.PERSONAL) -> str | None:
        if vault == VaultScope.COMPANY:
            raise VaultBoundaryViolationError(
                "Company vault cannot read personal Mac Relay replies."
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
                "Company vault cannot subscribe to personal Mac Relay replies."
            )
        return None
