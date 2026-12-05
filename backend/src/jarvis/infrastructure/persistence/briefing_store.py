import json
from dataclasses import asdict
from pathlib import Path

from jarvis.domain.entities.briefing import BriefingItem, BriefingSection, DailyBriefing
from jarvis.domain.value_objects.vault import VaultScope


class JsonBriefingStore:
    """Vault-isolated file store for the latest personal morning briefing."""

    def __init__(self, data_dir: Path) -> None:
        self._personal_dir = data_dir / VaultScope.PERSONAL.value
        self._latest_path = self._personal_dir / "latest_briefing.json"

    async def save_latest(self, briefing: DailyBriefing) -> None:
        self._personal_dir.mkdir(parents=True, exist_ok=True)
        payload = asdict(briefing)
        payload["vault"] = briefing.vault.value
        self._latest_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    async def get_latest(self) -> DailyBriefing | None:
        if not self._latest_path.exists():
            return None
        raw = json.loads(self._latest_path.read_text(encoding="utf-8"))
        sections = tuple(
            BriefingSection(
                heading=sec["heading"],
                items=tuple(
                    BriefingItem(
                        title=item["title"],
                        summary=item["summary"],
                        url=item.get("url"),
                    )
                    for item in sec.get("items", [])
                ),
            )
            for sec in raw.get("sections", [])
        )
        return DailyBriefing(
            edition_date=raw["edition_date"],
            summary=raw["summary"],
            sections=sections,
            vault=VaultScope(raw.get("vault", VaultScope.PERSONAL.value)),
            created_at=raw.get("created_at", ""),
        )
