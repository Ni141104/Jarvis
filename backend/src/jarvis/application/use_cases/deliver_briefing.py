from dataclasses import dataclass

from jarvis.domain.entities.briefing import DailyBriefing
from jarvis.domain.gateways.protocols import BriefingRepository, NotificationGateway
from jarvis.domain.value_objects.vault import VaultBoundaryViolationError, VaultScope


@dataclass(frozen=True)
class DeliveryResult:
    saved: bool
    channels_notified: list[str]
    channels_failed: list[str]


class DeliverBriefingUseCase:
    """Stores a daily briefing in the personal vault and dispatches it to phone channels."""

    def __init__(
        self,
        repository: BriefingRepository,
        gateways: list[NotificationGateway],
    ) -> None:
        self._repository = repository
        self._gateways = gateways

    async def execute(self, briefing: DailyBriefing) -> DeliveryResult:
        if briefing.vault != VaultScope.PERSONAL:
            raise VaultBoundaryViolationError(
                "Morning briefings may only be stored in the personal vault."
            )

        await self._repository.save_latest(briefing)

        notified: list[str] = []
        failed: list[str] = []
        title = f"JARVIS Morning Newspaper ({briefing.edition_date})"
        body = briefing.to_markdown()

        for gateway in self._gateways:
            ok = await gateway.send_message(title=title, body=body)
            if ok:
                notified.append(gateway.name)
            else:
                failed.append(gateway.name)

        return DeliveryResult(
            saved=True,
            channels_notified=notified,
            channels_failed=failed,
        )
