import json
import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field

ArchitectureLayer = Literal["client", "edge", "service", "data", "ai", "external"]

MAX_NODES = 6
MAX_EDGES = 8
MAX_DECISIONS = 3
MAX_PHASES = 4

_VALID_LAYERS = {"client", "edge", "service", "data", "ai", "external"}


class ArchitectureNode(BaseModel):
    id: str
    label: str
    role: str = ""
    layer: ArchitectureLayer = "service"
    detail: str = ""


class ArchitectureEdge(BaseModel):
    source: str
    target: str
    label: str = ""


class ArchitectureDecision(BaseModel):
    id: str
    title: str
    pros: list[str] = Field(default_factory=list)
    cons: list[str] = Field(default_factory=list)
    recommended: bool = False
    effort: str = "Medium"
    cost: str = "$0"


class BuildPhase(BaseModel):
    step: int
    title: str
    tasks: list[str] = Field(default_factory=list)
    files: list[str] = Field(default_factory=list)


class ArchitectureBlueprint(BaseModel):
    blueprint_id: str
    title: str
    summary: str
    nodes: list[ArchitectureNode] = Field(default_factory=list)
    edges: list[ArchitectureEdge] = Field(default_factory=list)
    decisions: list[ArchitectureDecision] = Field(default_factory=list)
    phases: list[BuildPhase] = Field(default_factory=list)
    implementation_prompt: str = ""


def _safe_parse_list(raw: Any) -> list[dict[str, Any]]:
    if isinstance(raw, list):
        return [item for item in raw if isinstance(item, dict)]
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return []
        try:
            parsed = json.loads(text)
            if isinstance(parsed, list):
                return [item for item in parsed if isinstance(item, dict)]
        except json.JSONDecodeError:
            return []
    return []


def _to_str_list(val: Any, *, limit: int = 4) -> list[str]:
    if isinstance(val, list):
        return [str(v).strip() for v in val if str(v).strip()][:limit]
    if isinstance(val, str) and val.strip():
        return [val.strip()]
    return []


def parse_and_normalize_blueprint(
    *,
    title: str,
    summary: str,
    nodes_raw: Any,
    edges_raw: Any,
    decisions_raw: Any,
    phases_raw: Any,
    implementation_prompt: str = "",
    blueprint_id: str = "",
) -> ArchitectureBlueprint:
    """Validate and strictly cap a blueprint payload so mobile rendering stays fast and lean."""
    bp_id = blueprint_id.strip() or f"BP-{uuid.uuid4().hex[:4].upper()}"
    clean_title = (title or "System Architecture").strip()[:80]
    clean_summary = (summary or "").strip()[:320]

    nodes: list[ArchitectureNode] = []
    seen_ids: set[str] = set()
    for idx, item in enumerate(_safe_parse_list(nodes_raw)[:MAX_NODES], start=1):
        node_id = str(item.get("id") or f"n{idx}").strip()
        if node_id in seen_ids:
            node_id = f"{node_id}_{idx}"
        seen_ids.add(node_id)
        raw_layer = str(item.get("layer") or "service").strip().lower()
        layer: ArchitectureLayer = raw_layer if raw_layer in _VALID_LAYERS else "service"  # type: ignore[assignment]
        nodes.append(
            ArchitectureNode(
                id=node_id,
                label=str(item.get("label") or f"Node {idx}").strip()[:42],
                role=str(item.get("role") or "").strip()[:60],
                layer=layer,
                detail=str(item.get("detail") or "").strip()[:240],
            )
        )

    edges: list[ArchitectureEdge] = []
    for item in _safe_parse_list(edges_raw)[:MAX_EDGES]:
        src = str(item.get("source") or "").strip()
        tgt = str(item.get("target") or "").strip()
        if src and tgt and (not seen_ids or (src in seen_ids and tgt in seen_ids)):
            edges.append(
                ArchitectureEdge(
                    source=src,
                    target=tgt,
                    label=str(item.get("label") or "").strip()[:36],
                )
            )

    decisions: list[ArchitectureDecision] = []
    for idx, item in enumerate(_safe_parse_list(decisions_raw)[:MAX_DECISIONS], start=1):
        decisions.append(
            ArchitectureDecision(
                id=str(item.get("id") or f"opt-{idx}").strip(),
                title=str(item.get("title") or f"Option {idx}").strip()[:64],
                pros=_to_str_list(item.get("pros"), limit=3),
                cons=_to_str_list(item.get("cons"), limit=3),
                recommended=bool(item.get("recommended", False)),
                effort=str(item.get("effort") or "Medium").strip()[:24],
                cost=str(item.get("cost") or "$0").strip()[:24],
            )
        )
    if decisions and not any(d.recommended for d in decisions):
        decisions[0].recommended = True

    phases: list[BuildPhase] = []
    for idx, item in enumerate(_safe_parse_list(phases_raw)[:MAX_PHASES], start=1):
        raw_step = item.get("step", idx)
        try:
            step_num = int(raw_step)
        except (TypeError, ValueError):
            step_num = idx
        phases.append(
            BuildPhase(
                step=step_num,
                title=str(item.get("title") or f"Phase {idx}").strip()[:64],
                tasks=_to_str_list(item.get("tasks"), limit=4),
                files=_to_str_list(item.get("files"), limit=4),
            )
        )

    prompt = implementation_prompt.strip()
    if not prompt:
        rec = next((d for d in decisions if d.recommended), None)
        rec_clause = f" using '{rec.title}'" if rec else ""
        phase_titles = ", ".join(p.title for p in phases)
        phase_clause = f" Follow phases: {phase_titles}." if phase_titles else ""
        prompt = (
            f"Implement '{clean_title}'{rec_clause} in the Jarvis repository. "
            f"Goal: {clean_summary}{phase_clause} "
            "Add unit tests and verify pytest passes."
        ).strip()

    return ArchitectureBlueprint(
        blueprint_id=bp_id,
        title=clean_title,
        summary=clean_summary,
        nodes=nodes,
        edges=edges,
        decisions=decisions,
        phases=phases,
        implementation_prompt=prompt,
    )
