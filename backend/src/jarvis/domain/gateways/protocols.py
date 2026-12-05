from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Protocol

from jarvis.domain.value_objects.orchestration import DesktopDispatchResult
from jarvis.domain.value_objects.vault import VaultScope

if TYPE_CHECKING:
    from jarvis.domain.entities.briefing import DailyBriefing
    from jarvis.domain.entities.events import KairosEvent


@dataclass(frozen=True)
class WebSearchSource:
    title: str
    url: str


@dataclass(frozen=True)
class WebSearchResult:
    query: str
    answer: str
    sources: list[WebSearchSource] = field(default_factory=list)

    def to_spoken_summary(self) -> str:
        if not self.sources:
            return self.answer
        top_titles = ", ".join(source.title for source in self.sources[:2] if source.title)
        if top_titles:
            return f"{self.answer} (Sources: {top_titles}.)"
        return self.answer


class NotificationGateway(Protocol):
    name: str

    async def send_message(self, title: str, body: str, url: str | None = None) -> bool:
        """Deliver a notification message to the target channel."""
        ...


class BriefingRepository(Protocol):
    async def save_latest(self, briefing: "DailyBriefing") -> None:
        ...

    async def get_latest(self) -> "DailyBriefing | None":
        ...


class WebSearchGateway(Protocol):
    async def search(self, query: str, *, vault: VaultScope = VaultScope.PERSONAL) -> WebSearchResult:
        """Run a grounded web search and return a concise answer with sources."""
        ...


class DesktopHandGateway(Protocol):
    async def dispatch_prompt(
        self,
        prompt: str,
        *,
        new_chat: bool = False,
        auto_submit: bool = True,
        expect_reply_file: bool = True,
        vault: VaultScope = VaultScope.PERSONAL,
    ) -> DesktopDispatchResult:
        """Dispatch a prompt to Gemini Desktop on macOS."""
        ...

    async def read_latest_reply(self, *, vault: VaultScope = VaultScope.PERSONAL) -> str | None:
        """Read the latest spoken summary written back by Gemini Desktop."""
        ...

    async def wait_for_reply(
        self,
        *,
        timeout_seconds: float = 180.0,
        vault: VaultScope = VaultScope.PERSONAL,
    ) -> str | None:
        """Wait via OS filesystem notifications (no polling) for Gemini Desktop to write a reply."""
        ...


class EventBusGateway(Protocol):
    @property
    def is_configured(self) -> bool:
        ...

    async def publish(self, event: "KairosEvent") -> "KairosEvent":
        """Publish an immutable event to its topic."""
        ...

    def subscribe(
        self,
        topic: str,
        *,
        vault: VaultScope = VaultScope.PERSONAL,
    ) -> AsyncIterator["KairosEvent"]:
        """Stream events arriving on a topic without polling."""
        ...
