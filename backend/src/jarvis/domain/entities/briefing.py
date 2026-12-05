from dataclasses import dataclass, field
from datetime import datetime, timezone

from jarvis.domain.value_objects.vault import VaultScope


@dataclass(frozen=True)
class BriefingItem:
    title: str
    summary: str
    url: str | None = None


@dataclass(frozen=True)
class BriefingSection:
    heading: str
    items: tuple[BriefingItem, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class DailyBriefing:
    edition_date: str
    summary: str
    sections: tuple[BriefingSection, ...] = field(default_factory=tuple)
    vault: VaultScope = VaultScope.PERSONAL
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_markdown(self) -> str:
        lines = [f"# JARVIS Morning Newspaper — {self.edition_date}", "", self.summary]
        for section in self.sections:
            lines.extend(["", f"## {section.heading}"])
            for item in section.items:
                if item.url:
                    lines.append(f"- **{item.title}** — {item.summary} ([Link]({item.url}))")
                else:
                    lines.append(f"- **{item.title}** — {item.summary}")
        return "\n".join(lines)

    def to_spoken_summary(self) -> str:
        parts = [f"Here is your morning briefing for {self.edition_date}. {self.summary}"]
        for section in self.sections:
            parts.append(f"In {section.heading}:")
            for item in section.items[:4]:
                parts.append(f"{item.title}. {item.summary}")
        return " ".join(parts)
