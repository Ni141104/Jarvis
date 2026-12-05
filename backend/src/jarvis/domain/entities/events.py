from dataclasses import dataclass, field
from datetime import datetime, timezone
from uuid import uuid4

from jarvis.domain.value_objects.vault import VaultBoundaryViolationError, VaultScope


@dataclass(frozen=True)
class KairosEvent:
    """Immutable event published across the Kairos Pub/Sub topic bus."""

    topic: str
    source: str
    spoken_summary: str
    full_body: str = ""
    correlation_id: str | None = None
    vault: VaultScope = VaultScope.PERSONAL
    id: str = field(default_factory=lambda: str(uuid4()))
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def __post_init__(self) -> None:
        if self.vault == VaultScope.COMPANY:
            raise VaultBoundaryViolationError(
                "Company vault events cannot be published to the personal Kairos event bus."
            )
        if not self.topic.strip():
            raise ValueError("KairosEvent.topic must not be empty.")
        if not self.spoken_summary.strip():
            raise ValueError("KairosEvent.spoken_summary must not be empty.")
