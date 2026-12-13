const appState = {
  config: null,
  room: null,
  isConnecting: false,
  ws: null,
  hbTimer: null,
  wakeLock: null,
  audioCtx: null,
  analyser: null,
  analyserData: null,
  missions: [],
  selectedMissionId: null,
  inspectedHistoryId: null,
  viewAllLanes: false,
  missionSeq: 0,
  modalTarget: null,
  activeBlueprint: null,
  selectedDecisionId: null,
  selectedArchNodeId: null,
  activeArchTab: "flow",
};

const byId = (id) => document.getElementById(id);

/* CUSTOM TOOL EMBLEMS (INLINE SVG) */
const EMBLEMS = {
  voice: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M5.6 5.6l2.1 2.1M16.3 16.3l2.1 2.1M18.4 5.6l-2.1 2.1M7.7 16.3l-2.1 2.1"/></svg>`,
  orchestrator: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="5" cy="12" r="2.5"/><circle cx="19" cy="6" r="2.5"/><circle cx="19" cy="18" r="2.5"/><path d="M7.5 11.2 16.6 7M7.5 12.8 16.6 17"/></svg>`,
  antigravity: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3 4.5 19.5h3.2l1.6-3.8h5.4l1.6 3.8h3.2L12 3Z"/><path d="M10.4 12.6 12 8.7l1.6 3.9h-3.2Z"/><ellipse cx="12" cy="14" rx="9.5" ry="3.4" transform="rotate(-14 12 14)" stroke-dasharray="3 3"/></svg>`,
  workspace: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3.5" y="3.5" width="7" height="7" rx="2"/><rect x="13.5" y="3.5" width="7" height="7" rx="2"/><rect x="3.5" y="13.5" width="7" height="7" rx="2"/><rect x="13.5" y="13.5" width="7" height="7" rx="2"/></svg>`,
  vault: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3 5 6v6c0 4.5 3 7.7 7 9 4-1.3 7-4.5 7-9V6l-7-3Z"/><path d="m9.5 12.2 1.8 1.8 3.6-3.8"/></svg>`,
  supabase: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M13 2 4.5 13.5H12L11 22l8.5-11.5H12L13 2Z"/></svg>`,
  phone: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="7" y="2.5" width="10" height="19" rx="2.5"/><path d="M10.5 18h3"/><path d="M4 9.5a5 5 0 0 0 0 5M20 9.5a5 5 0 0 1 0 5"/></svg>`,
  architect: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><polygon points="12 2 21 7 21 17 12 22 3 17 3 7 12 2"/><polyline points="3.3 7 12 12 20.7 7"/><line x1="12" y1="22" x2="12" y2="12"/></svg>`,
};

/* S-CURVED ROAD CHECKPOINT COORDINATES (VIEWBOX 0 0 360 360) */
const ROAD_POINTS = [
  { x: 24, y: 12, align: "right" },
  { x: 76, y: 31, align: "left" },
  { x: 26, y: 52, align: "right" },
  { x: 74, y: 72, align: "left" },
  { x: 30, y: 90, align: "right" },
];

const ROAD_SVG_PATH =
  "M 86 43 C 225 43, 274 70, 274 112 C 274 156, 94 148, 94 187 C 94 228, 266 220, 266 259 C 266 296, 155 304, 108 324";

function pulseHaptic(pattern) {
  if (navigator.vibrate) {
    try {
      navigator.vibrate(pattern);
    } catch {}
  }
}

function nowTime() {
  return new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

function appendEvent(source, text) {
  const list = byId("eventList");
  const card = document.createElement("div");
  card.className = "event-item";

  const meta = document.createElement("div");
  meta.className = "event-meta";
  const srcSpan = document.createElement("span");
  srcSpan.textContent = source;
  const timeSpan = document.createElement("span");
  timeSpan.textContent = nowTime();
  meta.append(srcSpan, timeSpan);

  const body = document.createElement("div");
  body.className = "event-text";
  body.textContent = text;

  card.append(meta, body);
  list.prepend(card);
  while (list.children.length > 24) {
    list.removeChild(list.lastChild);
  }
}

/* MISSION & CHECKPOINT ENGINE */
function inferEngineMeta(route, instruction) {
  const lower = (instruction || "").toLowerCase();
  if (route === "workspace_mcp" || /\b(gmail|email|calendar|meeting|drive|docs|sheets|tasks)\b/.test(lower)) {
    return {
      key: "workspace",
      title: "WORKSPACE MCP",
      engine: "Google Workspace MCP",
      subtitle: "Gmail / Calendar / Drive",
    };
  }
  if (route === "local_vault" || /\b(newspaper|briefing|quick note)\b/.test(lower)) {
    return {
      key: "vault",
      title: "PERSONAL VAULT",
      engine: "Local Vault Store",
      subtitle: "Briefing / Notes",
    };
  }
  return {
    key: "antigravity",
    title: "ANTIGRAVITY CLI",
    engine: "agy -p (accept-edits)",
    subtitle: "MacBook Edge Relay",
  };
}

function createMission({ instruction, route = "gemini_desktop", origin = "HUD INPUT", correlationId = null }) {
  appState.missionSeq += 1;
  const id = `M-${String(appState.missionSeq).padStart(2, "0")}`;
  const eng = inferEngineMeta(route, instruction);
  const startedAt = Date.now();

  const mission = {
    id,
    correlationId,
    instruction,
    route,
    origin,
    status: "running",
    startedAt,
    checkpoints: [
      {
        index: 0,
        code: "CHECKPOINT 01",
        title: origin === "VOICE CORE" ? "VOICE CORE" : "HUD INPUT",
        emblem: "voice",
        engine: origin === "VOICE CORE" ? "LiveKit Cloud · ap-south" : "Nothing Intelligence HUD",
        subtitle: "Command captured",
        status: "done",
        durationSec: 0.2,
        prompt: instruction,
        trace: [
          `[${nowTime()}] Captured instruction via ${origin}.`,
          "Verified vault boundary: PERSONAL.",
        ],
        output: "",
      },
      {
        index: 1,
        code: "CHECKPOINT 02",
        title: "ORCHESTRATOR",
        emblem: "orchestrator",
        engine: "OrchestrateCommandUseCase",
        subtitle: `Routing -> ${eng.title}`,
        status: "active",
        durationSec: 0.0,
        prompt: instruction,
        trace: [
          `[${nowTime()}] Evaluating deterministic route & safety gate.`,
          `Target engine candidate: ${eng.engine}.`,
        ],
        output: "",
        requiresConfirmation: false,
      },
      {
        index: 2,
        code: "CHECKPOINT 03",
        title: eng.title,
        emblem: eng.key,
        engine: eng.engine,
        subtitle: eng.subtitle,
        status: "pending",
        durationSec: 0.0,
        prompt: instruction,
        trace: [
          `Awaiting handoff to ${eng.engine}.`,
        ],
        output: "",
      },
      {
        index: 3,
        code: "CHECKPOINT 04",
        title: "SUPABASE RTDB",
        emblem: "supabase",
        engine: "public.kairos_events",
        subtitle: "Realtime event bus",
        status: "pending",
        durationSec: 0.0,
        prompt: `Topic bridge: mac_tasks -> responses (vault=personal)`,
        trace: [
          "Listening on wss://.../realtime/v1/websocket.",
        ],
        output: "",
      },
      {
        index: 4,
        code: "CHECKPOINT 05",
        title: "NOTHING PHONE",
        emblem: "phone",
        engine: "Spoken + HUD Delivery",
        subtitle: "Awaiting summary",
        status: "pending",
        durationSec: 0.0,
        prompt: instruction,
        trace: [
          "Ready to announce spoken summary via LiveKit / HUD.",
        ],
        output: "",
      },
    ],
  };

  appState.missions.unshift(mission);
  if (appState.missions.length > 20) {
    appState.missions.pop();
  }
  appState.selectedMissionId = mission.id;
  appState.inspectedHistoryId = null;
  updateActiveCounter();
  renderPipeline();
  pulseHaptic(15);
  return mission;
}

function updateCheckpoint(mission, idx, patch) {
  if (!mission || !mission.checkpoints[idx]) return;
  const cp = mission.checkpoints[idx];
  if (patch.traceLine) {
    cp.trace.push(`[${nowTime()}] ${patch.traceLine}`);
    delete patch.traceLine;
  }
  Object.assign(cp, patch);
  updateActiveCounter();
  renderPipeline();
  if (
    appState.modalTarget &&
    appState.modalTarget.missionId === mission.id &&
    appState.modalTarget.stepIdx === idx
  ) {
    openCheckpointModal(mission.id, idx, { silent: true });
  }
}

function updateActiveCounter() {
  const active = appState.missions.filter((m) => m.status === "running" || m.status === "gate").length;
  byId("activeCount").textContent = `${active} ACTIVE`;
}

function renderMissionTabs(ongoing) {
  const container = byId("missionTabs");
  container.replaceChildren();

  if (appState.inspectedHistoryId || ongoing.length <= 1) {
    return;
  }

  ongoing.forEach((mission) => {
    const tab = document.createElement("button");
    tab.type = "button";
    tab.className = `mission-tab${mission.id === appState.selectedMissionId && !appState.viewAllLanes ? " selected" : ""}`;
    tab.setAttribute("role", "tab");

    const dot = document.createElement("span");
    dot.className = `tab-dot ${mission.status}`;

    const label = document.createElement("span");
    label.className = "tab-label";
    label.textContent = `${mission.id} · ${mission.instruction}`;

    tab.append(dot, label);
    tab.addEventListener("click", () => {
      appState.viewAllLanes = false;
      appState.selectedMissionId = mission.id;
      renderPipeline();
      pulseHaptic(10);
    });
    container.appendChild(tab);
  });
}

function buildMissionRoadCard(mission) {
  const card = document.createElement("div");
  card.className = "mission-road-card";

  const head = document.createElement("div");
  head.className = "road-header";

  const title = document.createElement("div");
  title.className = "road-title";
  const idSpan = document.createElement("span");
  idSpan.className = "road-id";
  idSpan.textContent = mission.id;
  title.append(idSpan, document.createTextNode(mission.instruction));

  const meta = document.createElement("span");
  meta.className = "road-meta";
  meta.textContent = mission.status.toUpperCase();

  head.append(title, meta);
  card.appendChild(head);

  const canvasWrap = document.createElement("div");
  canvasWrap.className = "road-canvas-wrap";

  const flowClass =
    mission.status === "done"
      ? "road-flow done"
      : mission.status === "gate"
        ? "road-flow amber"
        : "road-flow";

  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 360 360");
  svg.setAttribute("preserveAspectRatio", "none");
  svg.setAttribute("class", "road-svg");
  svg.innerHTML = `
    <path class="road-base" d="${ROAD_SVG_PATH}" />
    <path class="road-edge" d="${ROAD_SVG_PATH}" />
    <path class="${flowClass}" d="${ROAD_SVG_PATH}" />
  `;
  canvasWrap.appendChild(svg);

  mission.checkpoints.forEach((cp, idx) => {
    const pt = ROAD_POINTS[idx];
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = `checkpoint-node ${cp.status} align-${pt.align}`;
    btn.style.left = `${pt.x}%`;
    btn.style.top = `${pt.y}%`;
    btn.setAttribute("aria-label", `${cp.title} - ${cp.status}`);

    const beacon = document.createElement("div");
    beacon.className = "cp-beacon";
    beacon.innerHTML = EMBLEMS[cp.emblem] || EMBLEMS.voice;

    const info = document.createElement("div");
    info.className = "cp-info";

    const name = document.createElement("span");
    name.className = "cp-name";
    name.textContent = cp.title;

    const sub = document.createElement("span");
    sub.className = "cp-sub";
    const dur = cp.durationSec > 0 ? ` · ${cp.durationSec.toFixed(1)}s` : "";
    sub.textContent = `${cp.subtitle}${dur}`;

    info.append(name, sub);
    btn.append(beacon, info);
    btn.addEventListener("click", () => openCheckpointModal(mission.id, idx));
    canvasWrap.appendChild(btn);
  });

  card.appendChild(canvasWrap);
  return card;
}

function renderCompletedHistory(completed) {
  const list = byId("historyList");
  const countEl = byId("historyCount");
  if (!list || !countEl) return;

  countEl.textContent = `${completed.length} DONE`;
  list.replaceChildren();

  if (completed.length === 0) {
    const empty = document.createElement("div");
    empty.className = "history-empty";
    empty.textContent = "Completed tasks will move here automatically with full flow telemetry.";
    list.appendChild(empty);
    return;
  }

  completed.forEach((mission) => {
    const item = document.createElement("div");
    item.className = `history-item${appState.inspectedHistoryId === mission.id ? " inspecting" : ""}`;

    const engineCp = mission.checkpoints[2] || {};
    const finalCp = mission.checkpoints[4] || {};
    const totalSec = mission.checkpoints.reduce((acc, c) => acc + (Number(c.durationSec) || 0), 0);
    const summaryText = finalCp.output || engineCp.output || "Completed cleanly.";

    const top = document.createElement("div");
    top.className = "history-top";

    const meta = document.createElement("div");
    meta.className = "history-meta";

    const idSpan = document.createElement("span");
    idSpan.className = "history-id";
    idSpan.textContent = mission.id;

    const statusSpan = document.createElement("span");
    statusSpan.className = `history-status${mission.status === "error" ? " error" : ""}`;
    statusSpan.textContent = mission.status.toUpperCase();

    const durSpan = document.createElement("span");
    durSpan.textContent = `${Math.max(0.2, totalSec).toFixed(1)}s`;

    meta.append(idSpan, statusSpan, durSpan);
    top.append(meta);

    const title = document.createElement("div");
    title.className = "history-title";
    title.textContent = mission.instruction;

    const summary = document.createElement("div");
    summary.className = "history-summary";
    summary.textContent = summaryText.length > 120 ? `${summaryText.slice(0, 120)}...` : summaryText;

    const footer = document.createElement("div");
    footer.className = "history-footer";

    const engSpan = document.createElement("span");
    engSpan.className = "history-engine";
    engSpan.textContent = engineCp.title || "KAIROS";

    const viewBtn = document.createElement("button");
    viewBtn.type = "button";
    viewBtn.className = "view-flow-btn";
    viewBtn.textContent = appState.inspectedHistoryId === mission.id ? "VIEWING FLOW" : "VIEW FLOW";
    viewBtn.addEventListener("click", () => {
      appState.inspectedHistoryId = mission.id;
      renderPipeline();
      pulseHaptic(12);
      const panel = byId("pipelinePanel");
      if (panel) panel.scrollIntoView({ behavior: "smooth", block: "start" });
    });

    footer.append(engSpan, viewBtn);
    item.append(top, title, summary, footer);
    list.appendChild(item);
  });
}

function renderPipeline() {
  const ongoing = appState.missions.filter((m) => m.status === "running" || m.status === "gate");
  const completed = appState.missions.filter((m) => m.status === "done" || m.status === "error");

  const inspected = appState.inspectedHistoryId
    ? appState.missions.find((m) => m.id === appState.inspectedHistoryId)
    : null;
  if (!inspected) {
    appState.inspectedHistoryId = null;
  }

  const titleEl = byId("highwayTitle");
  const bannerEl = byId("historyBanner");
  const backBtn = byId("backToLiveBtn");
  const viewModeBtn = byId("viewModeBtn");

  if (inspected) {
    if (titleEl) titleEl.textContent = "FLOW REPLAY";
    if (bannerEl) {
      bannerEl.textContent = `INSPECTING COMPLETED · ${inspected.id} — Tap any checkpoint to view prompt & trace`;
      bannerEl.classList.remove("hidden");
    }
    if (backBtn) backBtn.classList.remove("hidden");
    if (viewModeBtn) viewModeBtn.classList.add("hidden");
  } else {
    if (titleEl) titleEl.textContent = "ONGOING EXECUTION";
    if (bannerEl) bannerEl.classList.add("hidden");
    if (backBtn) backBtn.classList.add("hidden");
    if (viewModeBtn) {
      viewModeBtn.classList.toggle("hidden", ongoing.length <= 1);
      viewModeBtn.classList.toggle("active", appState.viewAllLanes);
      viewModeBtn.textContent = appState.viewAllLanes ? "SINGLE LANE" : `ALL LANES (${ongoing.length})`;
    }
  }

  renderMissionTabs(ongoing);
  renderCompletedHistory(completed);

  const viewport = byId("pipelineViewport");
  viewport.replaceChildren();

  if (inspected) {
    viewport.appendChild(buildMissionRoadCard(inspected));
    return;
  }

  if (ongoing.length === 0) {
    const empty = document.createElement("div");
    empty.className = "empty-road";
    empty.textContent = completed.length
      ? "No ongoing tasks right now. Speak to Kairos for a new flow, or tap VIEW FLOW on any completed task below."
      : "No ongoing tasks yet. Tap the Arc Reactor to speak or dispatch an instruction to watch live checkpoints.";
    viewport.appendChild(empty);
    return;
  }

  const selectedOngoing = ongoing.find((m) => m.id === appState.selectedMissionId) || ongoing[0];
  appState.selectedMissionId = selectedOngoing.id;

  const toRender = appState.viewAllLanes ? ongoing : [selectedOngoing];
  toRender.forEach((mission) => {
    viewport.appendChild(buildMissionRoadCard(mission));
  });
}

/* HOLOGRAM CHECKPOINT PROJECTION MODAL */
function openCheckpointModal(missionId, stepIdx, opts = {}) {
  const mission = appState.missions.find((m) => m.id === missionId);
  if (!mission) return;
  const cp = mission.checkpoints[stepIdx];
  if (!cp) return;

  appState.modalTarget = { missionId, stepIdx };

  byId("modalEmblem").innerHTML = EMBLEMS[cp.emblem] || EMBLEMS.voice;
  byId("modalMissionId").textContent = mission.id;
  byId("modalStepNum").textContent = cp.code;
  byId("modalTitle").textContent = cp.title;

  const statusBadge = byId("modalStatus");
  statusBadge.textContent = cp.status.toUpperCase();
  statusBadge.className = `status-badge ${cp.status}`;

  byId("modalDuration").textContent = cp.durationSec > 0 ? `${cp.durationSec.toFixed(1)}s` : "LIVE";
  byId("modalEngine").textContent = cp.engine;
  byId("modalPrompt").textContent = cp.prompt || mission.instruction;

  const traceList = byId("modalTrace");
  traceList.replaceChildren();
  cp.trace.forEach((line) => {
    const li = document.createElement("li");
    li.textContent = line;
    traceList.appendChild(li);
  });

  const outBlock = byId("modalOutputBlock");
  if (cp.output) {
    outBlock.classList.remove("hidden");
    byId("modalOutput").textContent = cp.output;
  } else {
    outBlock.classList.add("hidden");
  }

  const approveBtn = byId("modalApproveBtn");
  if (cp.requiresConfirmation && cp.status === "gate") {
    approveBtn.classList.remove("hidden");
    approveBtn.onclick = async () => {
      closeCheckpointModal();
      await dispatchInstruction(mission.instruction, { confirmed: true, existingMission: mission });
    };
  } else {
    approveBtn.classList.add("hidden");
  }

  const replayBtn = byId("modalReplayBtn");
  if (cp.output && "speechSynthesis" in window) {
    replayBtn.classList.remove("hidden");
    replayBtn.onclick = () => {
      window.speechSynthesis.cancel();
      const utter = new SpeechSynthesisUtterance(cp.output);
      utter.rate = 1.04;
      window.speechSynthesis.speak(utter);
    };
  } else {
    replayBtn.classList.add("hidden");
  }

  const modal = byId("holoModal");
  modal.classList.add("open");
  modal.setAttribute("aria-hidden", "false");
  if (!opts.silent) pulseHaptic(15);
}

function closeCheckpointModal() {
  const modal = byId("holoModal");
  modal.classList.remove("open");
  modal.setAttribute("aria-hidden", "true");
  appState.modalTarget = null;
}

/* VOICE-REACTIVE ARC REACTOR CANVAS */
function attachAudioAnalyser(mediaStreamTrack) {
  try {
    const AudioContextCtor = window.AudioContext || window.webkitAudioContext;
    if (!AudioContextCtor) return;
    if (!appState.audioCtx) {
      appState.audioCtx = new AudioContextCtor();
    }
    if (appState.audioCtx.state === "suspended") {
      appState.audioCtx.resume().catch(() => {});
    }
    const stream = new MediaStream([mediaStreamTrack]);
    const src = appState.audioCtx.createMediaStreamSource(stream);
    const analyser = appState.audioCtx.createAnalyser();
    analyser.fftSize = 64;
    src.connect(analyser);
    appState.analyser = analyser;
    appState.analyserData = new Uint8Array(analyser.frequencyBinCount);
  } catch {
    // fallback to synthetic pulse
  }
}

function startReactorLoop() {
  const canvas = byId("reactorCanvas");
  const ctx = canvas.getContext("2d");
  let tick = 0;

  function draw() {
    tick += 0.018;
    const w = canvas.width;
    const h = canvas.height;
    const cx = w / 2;
    const cy = h / 2;

    ctx.clearRect(0, 0, w, h);

    const isLive = Boolean(appState.room);
    const isConnecting = appState.isConnecting;
    const hasRunning = appState.missions.some((m) => m.status === "running");

    let energy = 0.12 + 0.06 * Math.sin(tick * 2.2);
    if (appState.analyser && appState.analyserData && isLive) {
      appState.analyser.getByteFrequencyData(appState.analyserData);
      let sum = 0;
      for (let i = 0; i < appState.analyserData.length; i += 1) {
        sum += appState.analyserData[i];
      }
      energy = Math.min(1, sum / (appState.analyserData.length * 145));
    } else if (isLive || hasRunning) {
      energy = 0.25 + 0.14 * Math.sin(tick * 4.5);
    }

    const primaryColor = isConnecting
      ? "rgba(255, 176, 32,"
      : hasRunning && !isLive
        ? "rgba(0, 255, 156,"
        : "rgba(0, 240, 255,";

    // Outer rotating segmented HUD ring
    ctx.save();
    ctx.translate(cx, cy);
    ctx.rotate(tick * (isLive ? 0.9 : 0.35));
    ctx.strokeStyle = `${primaryColor} 0.45)`;
    ctx.lineWidth = 2;
    for (let i = 0; i < 6; i += 1) {
      const start = (i * Math.PI) / 3 + 0.12;
      const end = start + Math.PI / 3 - 0.28;
      ctx.beginPath();
      ctx.arc(0, 0, 142, start, end);
      ctx.stroke();
    }
    ctx.restore();

    // Counter-rotating dashed telemetry ring
    ctx.save();
    ctx.translate(cx, cy);
    ctx.rotate(-tick * (isLive ? 1.3 : 0.5));
    ctx.setLineDash([4, 9]);
    ctx.strokeStyle = `${primaryColor} 0.32)`;
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.arc(0, 0, 124, 0, Math.PI * 2);
    ctx.stroke();
    ctx.restore();

    // Radial frequency ticks
    const bars = 36;
    for (let i = 0; i < bars; i += 1) {
      const angle = (i / bars) * Math.PI * 2 + tick * 0.2;
      let amp = energy * (0.5 + 0.5 * Math.sin(tick * 6 + i * 0.7));
      if (appState.analyserData && isLive) {
        amp = (appState.analyserData[i % appState.analyserData.length] || 0) / 255;
      }
      const r1 = 96;
      const r2 = r1 + 6 + amp * 24;
      const x1 = cx + Math.cos(angle) * r1;
      const y1 = cy + Math.sin(angle) * r1;
      const x2 = cx + Math.cos(angle) * r2;
      const y2 = cy + Math.sin(angle) * r2;

      ctx.strokeStyle = `${primaryColor} ${0.28 + amp * 0.65})`;
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.moveTo(x1, y1);
      ctx.lineTo(x2, y2);
      ctx.stroke();
    }

    requestAnimationFrame(draw);
  }

  requestAnimationFrame(draw);
}

/* CLIENT CONFIG & SUPABASE REALTIME */
async function loadClientConfig() {
  try {
    const res = await fetch("/api/v1/client-config");
    const cfg = await res.json();
    appState.config = cfg;
    byId("cloudDot").classList.add("online");
    byId("statusLine").textContent = cfg.has_livekit
      ? "Hologram link online · Voice & Highway ready"
      : "Hologram link online · Text & Mac Relay ready";
    if (cfg.has_supabase_realtime) {
      connectRealtime(cfg);
    }
  } catch {
    byId("statusLine").textContent = "Unable to reach Cloud Kairos backend.";
  }
}

function handleHudDataEvent(msg) {
  if (!msg || typeof msg !== "object" || !msg.type) return;

  if (msg.type === "blueprint_created" && msg.blueprint) {
    receiveBlueprint(msg.blueprint);
    return;
  }

  if (msg.type === "task_dispatched" || msg.type === "task_routed" || msg.type === "task_gate") {
    const instruction = String(msg.instruction || msg.prompt || "Voice task").trim();
    const route = String(msg.route || "gemini_desktop");
    const prompt = String(msg.prompt || instruction).trim();
    const eng = inferEngineMeta(route, instruction);

    let mission = appState.missions.find(
      (m) =>
        (m.status === "running" || m.status === "gate") &&
        (m.instruction.toLowerCase() === instruction.toLowerCase() ||
          (m.checkpoints[2] && m.checkpoints[2].prompt.toLowerCase() === prompt.toLowerCase()))
    );
    if (!mission) {
      mission = createMission({
        instruction,
        route,
        origin: "VOICE CORE",
        correlationId: msg.correlation_id || null,
      });
    }

    if (msg.type === "task_gate") {
      mission.status = "gate";
      updateCheckpoint(mission, 1, {
        status: "gate",
        durationSec: 0.2,
        subtitle: "Confirmation required",
        requiresConfirmation: true,
        prompt,
        traceLine: msg.detail || "Safety gate triggered — say yes or tap Approve.",
      });
      appendEvent("SAFETY GATE", instruction);
      return;
    }

    updateCheckpoint(mission, 1, {
      status: "done",
      durationSec: 0.2,
      subtitle: `Routed -> ${eng.title}`,
      prompt,
      traceLine: `Orchestrator routed voice command -> ${eng.engine}.`,
    });

    if (route === "gemini_desktop") {
      updateCheckpoint(mission, 2, {
        status: "active",
        subtitle: "Running on MacBook...",
        prompt,
        traceLine: msg.detail || "Dispatched to Antigravity CLI (agy).",
      });
      updateCheckpoint(mission, 3, {
        status: "active",
        subtitle: "Awaiting MCP reply",
        traceLine: "Listening for publish_kairos_notification on Supabase RTDB.",
      });
    } else {
      mission.status = "done";
      updateCheckpoint(mission, 2, {
        status: "done",
        durationSec: 0.5,
        subtitle: "Executed via Voice",
        prompt,
        traceLine: msg.detail || `Handled directly by ${eng.engine}.`,
      });
      updateCheckpoint(mission, 3, { status: "done", durationSec: 0.1, subtitle: "Synced" });
      updateCheckpoint(mission, 4, { status: "done", durationSec: 0.1, subtitle: "Spoken on Phone" });
    }
    appendEvent("VOICE TASK", instruction);
    return;
  }

  if (msg.type === "task_completed" && msg.spoken_summary) {
    const summary = String(msg.spoken_summary);
    const full = String(msg.full_body || summary);
    const mission =
      appState.missions.find((m) => msg.correlation_id && m.correlationId === msg.correlation_id) ||
      appState.missions.find((m) => m.status === "running");

    if (mission) {
      const elapsed = Math.max(0.4, (Date.now() - mission.startedAt) / 1000);
      mission.status = "done";
      updateCheckpoint(mission, 1, { status: "done", durationSec: 0.2 });
      updateCheckpoint(mission, 2, {
        status: "done",
        durationSec: elapsed,
        subtitle: "Completed via MCP",
        traceLine: `Completed in ${elapsed.toFixed(1)}s (source=${msg.source || "antigravity_cli"}).`,
        output: full,
      });
      updateCheckpoint(mission, 3, {
        status: "done",
        durationSec: 0.1,
        subtitle: "Published -> responses",
        traceLine: "Relayed over LiveKit DataChannel + Supabase RTDB.",
      });
      updateCheckpoint(mission, 4, {
        status: "done",
        durationSec: 0.1,
        subtitle: "Spoken on Phone",
        traceLine: "Kairos announced result on Nothing Phone.",
        output: summary,
      });
      pulseHaptic([18, 45, 18]);
    }
    appendEvent(String(msg.source || "KAIROS").toUpperCase(), summary);
  }
}

function handleRealtimeRecord(cfg, record) {
  if (record.topic === cfg.mac_status_topic) {
    appendEvent("MAC RELAY", record.spoken_summary || "MacBook Edge Worker online.");
    return;
  }

  if (record.topic === cfg.mac_tasks_topic) {
    let prompt = record.spoken_summary || "Background Mac task";
    try {
      const parsed = JSON.parse(record.full_body || "{}");
      if (parsed.prompt) prompt = parsed.prompt;
    } catch {}

    // Match existing mission or spawn a new voice-initiated road
    let mission = appState.missions.find(
      (m) => m.status === "running" && m.instruction.toLowerCase() === prompt.toLowerCase()
    );
    if (!mission) {
      mission = createMission({
        instruction: prompt,
        route: "gemini_desktop",
        origin: "VOICE CORE",
        correlationId: record.id || record.correlation_id || null,
      });
    } else if (record.id) {
      mission.correlationId = record.id;
    }

    updateCheckpoint(mission, 1, {
      status: "done",
      durationSec: 0.3,
      subtitle: "Routed -> Antigravity",
      traceLine: "Dispatched to Supabase topic 'mac_tasks'.",
    });
    updateCheckpoint(mission, 2, {
      status: "active",
      subtitle: "Running agy -p...",
      prompt,
      traceLine: "Mac Edge Worker picked up task and launched Antigravity CLI (accept-edits).",
    });
    updateCheckpoint(mission, 3, {
      status: "active",
      subtitle: "Awaiting MCP event",
      traceLine: `Event ${String(record.id || "").slice(0, 8)} queued on mac_tasks.`,
    });
    appendEvent("MAC TASK", prompt);
    return;
  }

  if (record.topic === cfg.responses_topic && record.spoken_summary) {
    appendEvent(record.source || "KAIROS", record.spoken_summary);

    const mission =
      appState.missions.find((m) => record.correlation_id && m.correlationId === record.correlation_id) ||
      appState.missions.find((m) => m.status === "running");

    if (mission) {
      const elapsed = Math.max(0.4, (Date.now() - mission.startedAt) / 1000);
      mission.status = "done";
      updateCheckpoint(mission, 1, { status: "done", durationSec: 0.3 });
      updateCheckpoint(mission, 2, {
        status: "done",
        durationSec: elapsed,
        subtitle: "Completed via MCP",
        traceLine: `Antigravity CLI finished in ${elapsed.toFixed(1)}s and called publish_kairos_notification.`,
        output: record.full_body || record.spoken_summary,
      });
      updateCheckpoint(mission, 3, {
        status: "done",
        durationSec: 0.2,
        subtitle: "Published -> responses",
        traceLine: `Received INSERT on public.kairos_events (source=${record.source || "antigravity_cli"}).`,
      });
      updateCheckpoint(mission, 4, {
        status: "done",
        durationSec: 0.1,
        subtitle: "Delivered to Phone",
        traceLine: "Spoken summary pushed to Nothing Phone HUD & LiveKit voice.",
        output: record.spoken_summary,
      });
      pulseHaptic([18, 45, 18]);
    }
  }
}

function connectRealtime(cfg) {
  const parsed = new URL(cfg.supabase_url);
  const wsProto = parsed.protocol === "https:" ? "wss:" : "ws:";
  const wsUrl = `${wsProto}//${parsed.host}/realtime/v1/websocket?apikey=${encodeURIComponent(cfg.supabase_publishable_key)}&vsn=1.0.0`;
  const ws = new WebSocket(wsUrl);
  appState.ws = ws;

  ws.onopen = () => {
    byId("wsStatus").textContent = "WS: LIVE";
    ws.send(JSON.stringify({
      topic: `realtime:public:${cfg.supabase_realtime_table}`,
      event: "phx_join",
      payload: {
        config: {
          broadcast: { self: false },
          presence: { key: "" },
          postgres_changes: [
            { event: "INSERT", schema: "public", table: cfg.supabase_realtime_table, filter: "vault=eq.personal" }
          ]
        },
        access_token: cfg.supabase_publishable_key
      },
      ref: "1"
    }));
    clearInterval(appState.hbTimer);
    appState.hbTimer = setInterval(() => {
      if (ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify({ topic: "phoenix", event: "heartbeat", payload: {}, ref: String(Date.now()) }));
      }
    }, 25000);
  };

  ws.onmessage = (evt) => {
    try {
      const frame = JSON.parse(evt.data);
      if (frame.event !== "postgres_changes") return;
      const record = frame.payload && frame.payload.data && frame.payload.data.record;
      if (!record) return;
      handleRealtimeRecord(cfg, record);
    } catch {
      // ignore malformed frames
    }
  };

  ws.onclose = () => {
    byId("wsStatus").textContent = "WS: RETRY";
    clearInterval(appState.hbTimer);
    setTimeout(() => connectRealtime(cfg), 4000);
  };
}

/* LIVEKIT VOICE SESSION (WITH DOUBLE-TAP LOCK) */
async function releaseWakeLock() {
  if (appState.wakeLock) {
    try { await appState.wakeLock.release(); } catch {}
    appState.wakeLock = null;
  }
}

async function acquireWakeLock() {
  if (navigator.wakeLock && typeof navigator.wakeLock.request === "function") {
    try { appState.wakeLock = await navigator.wakeLock.request("screen"); } catch {}
  }
}

async function toggleVoiceSession() {
  const orb = byId("voiceOrb");
  if (appState.isConnecting) return;

  if (appState.room) {
    await appState.room.disconnect();
    appState.room = null;
    appState.analyser = null;
    byId("audioContainer").replaceChildren();
    await releaseWakeLock();
    orb.classList.remove("live", "connecting");
    byId("orbLabel").textContent = "KAIROS";
    byId("orbSub").textContent = "TAP TO TALK";
    byId("statusLine").textContent = "Voice link closed.";
    return;
  }

  if (!window.LivekitClient) {
    byId("statusLine").textContent = "LiveKit SDK unavailable in offline mode.";
    return;
  }

  appState.isConnecting = true;
  orb.classList.add("connecting");
  byId("orbLabel").textContent = "LINKING";
  byId("orbSub").textContent = "AP-SOUTH";

  try {
    byId("statusLine").textContent = "Opening LiveKit Cloud voice channel...";
    const uniqueRoom = `jarvis-personal-${Date.now()}`;
    const res = await fetch("/api/v1/voice/token", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ room_name: uniqueRoom, participant_name: "nothing-phone" }),
    });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();

    byId("audioContainer").replaceChildren();
    const room = new window.LivekitClient.Room();
    room.on(window.LivekitClient.RoomEvent.TrackSubscribed, (track) => {
      if (track.kind === window.LivekitClient.Track.Kind.Audio) {
        const audioEl = track.attach();
        audioEl.autoplay = true;
        audioEl.playsInline = true;
        byId("audioContainer").appendChild(audioEl);
        audioEl.play().catch(() => {});
        if (track.mediaStreamTrack) {
          attachAudioAnalyser(track.mediaStreamTrack);
        }
      }
    });
    room.on(window.LivekitClient.RoomEvent.DataReceived, (payload, _participant, _kind, topic) => {
      if (topic && topic !== "kairos-hud") return;
      try {
        const raw = new TextDecoder().decode(payload);
        const msg = JSON.parse(raw);
        handleHudDataEvent(msg);
      } catch {
        // ignore non-HUD binary packets
      }
    });
    room.on(window.LivekitClient.RoomEvent.Disconnected, () => {
      appState.room = null;
      appState.analyser = null;
      byId("audioContainer").replaceChildren();
      releaseWakeLock();
      orb.classList.remove("live", "connecting");
      byId("orbLabel").textContent = "KAIROS";
      byId("orbSub").textContent = "TAP TO TALK";
    });

    await room.connect(data.livekit_url, data.token);
    if (typeof room.startAudio === "function") {
      await room.startAudio();
    }
    await room.localParticipant.setMicrophoneEnabled(true, {
      echoCancellation: true,
      noiseSuppression: true,
      autoGainControl: true,
    });
    await acquireWakeLock();
    appState.room = room;
    orb.classList.remove("connecting");
    orb.classList.add("live");
    byId("orbLabel").textContent = "LIVE";
    byId("orbSub").textContent = "TAP TO END";
    byId("statusLine").textContent = "Voice link active · Listening on Nothing Intelligence";
    pulseHaptic(20);
  } catch (err) {
    orb.classList.remove("connecting", "live");
    byId("orbLabel").textContent = "KAIROS";
    byId("orbSub").textContent = "TAP TO TALK";
    byId("statusLine").textContent = `Voice error: ${err.message}`;
  } finally {
    appState.isConnecting = false;
  }
}

/* TEXT / CHIP INSTRUCTION DISPATCH */
async function dispatchInstruction(instruction, opts = {}) {
  const text = instruction.trim();
  if (!text) return;

  const mission = opts.existingMission || createMission({ instruction: text, origin: "HUD INPUT" });
  appendEvent("YOU", text);
  byId("statusLine").textContent = `${mission.id} routing via Kairos Orchestrator...`;

  try {
    const res = await fetch("/api/v1/tasks/dispatch", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ instruction: text, confirmed: Boolean(opts.confirmed) }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);

    const eng = inferEngineMeta(data.route, text);
    mission.route = data.route;
    mission.checkpoints[2].title = eng.title;
    mission.checkpoints[2].emblem = eng.key;
    mission.checkpoints[2].engine = eng.engine;

    if (data.requires_confirmation) {
      mission.status = "gate";
      updateCheckpoint(mission, 1, {
        status: "gate",
        durationSec: 0.2,
        subtitle: "Confirmation required",
        requiresConfirmation: true,
        traceLine: "Safety gate triggered (sensitive/destructive action). Tap Approve to continue.",
        output: data.message,
      });
      appendEvent("SAFETY GATE", data.message);
      byId("statusLine").textContent = `${mission.id} awaiting confirmation.`;
      openCheckpointModal(mission.id, 1);
      return;
    }

    updateCheckpoint(mission, 1, {
      status: "done",
      durationSec: 0.2,
      subtitle: `Routed -> ${eng.title}`,
      requiresConfirmation: false,
      traceLine: `Orchestrator selected route='${data.route}'.`,
    });

    if (data.route === "gemini_desktop") {
      updateCheckpoint(mission, 2, {
        status: "active",
        subtitle: "Running on MacBook...",
        traceLine: data.message,
      });
      updateCheckpoint(mission, 3, {
        status: "active",
        subtitle: "Awaiting MCP reply",
        traceLine: "Waiting for Antigravity CLI to call publish_kairos_notification.",
      });
    } else {
      mission.status = "done";
      updateCheckpoint(mission, 2, {
        status: "done",
        durationSec: 0.5,
        subtitle: "Handled directly",
        traceLine: data.message,
        output: data.message,
      });
      updateCheckpoint(mission, 3, {
        status: "done",
        durationSec: 0.1,
        subtitle: "Synced",
      });
      updateCheckpoint(mission, 4, {
        status: "done",
        durationSec: 0.1,
        subtitle: "Ready on Phone",
        output: data.message,
      });
    }

    appendEvent(String(data.target || "KAIROS").toUpperCase(), data.message);
    byId("statusLine").textContent = `${mission.id} dispatched -> ${data.route}`;
  } catch (err) {
    mission.status = "error";
    updateCheckpoint(mission, 1, {
      status: "error",
      subtitle: "Dispatch failed",
      traceLine: err.message,
    });
    appendEvent("ERROR", err.message);
    byId("statusLine").textContent = `${mission.id} dispatch failed.`;
  }
}

/* HOLOGRAPHIC ARCHITECT STUDIO */
function receiveBlueprint(bp) {
  if (!bp || typeof bp !== "object") return;
  appState.activeBlueprint = bp;
  const decisions = Array.isArray(bp.decisions) ? bp.decisions : [];
  const rec = decisions.find((d) => d.recommended) || decisions[0];
  appState.selectedDecisionId = rec ? rec.id : null;
  const nodes = Array.isArray(bp.nodes) ? bp.nodes : [];
  appState.selectedArchNodeId = nodes[0] ? nodes[0].id : null;
  appState.activeArchTab = "flow";

  const dock = byId("blueprintDock");
  if (dock) {
    byId("blueprintDockId").textContent = `ARCHITECT STUDIO · ${bp.blueprint_id || "BP-01"}`;
    byId("blueprintDockTitle").textContent = bp.title || "System Blueprint";
    dock.classList.remove("hidden");
  }

  appendEvent("ARCHITECT", `${bp.blueprint_id || "BP"}: ${bp.title || "Blueprint projected"}`);
  byId("statusLine").textContent = `Blueprint ${bp.blueprint_id || ""} projected in Architect Studio`;
  openArchitectModal();
  pulseHaptic([14, 35, 14]);
}

function setArchitectTab(tabName) {
  appState.activeArchTab = tabName;
  document.querySelectorAll(".arch-tab").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.archTab === tabName);
  });
  byId("archPaneFlow").classList.toggle("active", tabName === "flow");
  byId("archPaneDecisions").classList.toggle("active", tabName === "decisions");
  byId("archPaneBuild").classList.toggle("active", tabName === "build");
}

function renderArchNodeInspector(bp) {
  const box = byId("archNodeInspector");
  if (!box) return;
  box.replaceChildren();
  const nodes = Array.isArray(bp.nodes) ? bp.nodes : [];
  const node = nodes.find((n) => n.id === appState.selectedArchNodeId) || nodes[0];
  if (!node) {
    const lbl = document.createElement("div");
    lbl.className = "block-label";
    lbl.textContent = "NO COMPONENTS IN BLUEPRINT";
    box.appendChild(lbl);
    return;
  }

  const lbl = document.createElement("div");
  lbl.className = "block-label";
  lbl.textContent = `LAYER: ${String(node.layer || "service").toUpperCase()}${node.role ? ` · ${node.role}` : ""}`;

  const title = document.createElement("div");
  title.className = "arch-inspector-title";
  title.textContent = node.label;

  const detail = document.createElement("div");
  detail.className = "arch-inspector-detail";
  detail.textContent = node.detail || node.role || "Core system component.";

  box.append(lbl, title, detail);
}

function renderArchitectFlow(bp) {
  const stage = byId("archFlowStage");
  if (!stage) return;
  stage.replaceChildren();

  const nodes = Array.isArray(bp.nodes) ? bp.nodes : [];
  const edges = Array.isArray(bp.edges) ? bp.edges : [];
  if (nodes.length === 0) {
    const empty = document.createElement("div");
    empty.className = "empty-road";
    empty.textContent = "No flow nodes provided.";
    stage.appendChild(empty);
    return;
  }

  const cols = nodes.length <= 2 ? 1 : 2;
  const rows = Math.ceil(nodes.length / cols);
  const vbW = 460;
  const nodeW = cols === 1 ? 260 : 186;
  const nodeH = 62;
  const rowGap = 36;
  const padY = 20;
  const vbH = padY * 2 + rows * nodeH + Math.max(0, rows - 1) * rowGap;

  const pos = new Map();
  nodes.forEach((n, idx) => {
    const row = Math.floor(idx / cols);
    const col = idx % cols;
    const x = cols === 1 ? (vbW - nodeW) / 2 : col === 0 ? 22 : vbW - nodeW - 22;
    const y = padY + row * (nodeH + rowGap);
    pos.set(n.id, { x, y, cx: x + nodeW / 2, cy: y + nodeH / 2 });
  });

  const svgNS = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(svgNS, "svg");
  svg.setAttribute("viewBox", `0 0 ${vbW} ${vbH}`);
  svg.setAttribute("class", "arch-flow-svg");

  edges.forEach((edge) => {
    const s = pos.get(edge.source);
    const t = pos.get(edge.target);
    if (!s || !t) return;
    const path = document.createElementNS(svgNS, "path");
    const mx = (s.cx + t.cx) / 2;
    const my = (s.cy + t.cy) / 2;
    const d = `M ${s.cx} ${s.cy} Q ${mx} ${s.cy}, ${t.cx} ${t.cy}`;
    path.setAttribute("d", d);
    path.setAttribute("class", "arch-edge-path");
    svg.appendChild(path);

    if (edge.label) {
      const txt = document.createElementNS(svgNS, "text");
      txt.setAttribute("x", String(mx));
      txt.setAttribute("y", String(my - 4));
      txt.setAttribute("class", "arch-edge-label");
      txt.textContent = edge.label.slice(0, 24);
      svg.appendChild(txt);
    }
  });

  nodes.forEach((node) => {
    const p = pos.get(node.id);
    if (!p) return;
    const g = document.createElementNS(svgNS, "g");
    g.setAttribute(
      "class",
      `arch-node-group layer-${node.layer || "service"}${appState.selectedArchNodeId === node.id ? " selected" : ""}`
    );

    const rect = document.createElementNS(svgNS, "rect");
    rect.setAttribute("x", String(p.x));
    rect.setAttribute("y", String(p.y));
    rect.setAttribute("width", String(nodeW));
    rect.setAttribute("height", String(nodeH));
    rect.setAttribute("rx", "12");
    rect.setAttribute("class", "arch-node-rect");
    g.appendChild(rect);

    const layerTxt = document.createElementNS(svgNS, "text");
    layerTxt.setAttribute("x", String(p.x + 12));
    layerTxt.setAttribute("y", String(p.y + 17));
    layerTxt.setAttribute("class", "arch-node-layer");
    layerTxt.textContent = String(node.layer || "service").toUpperCase();
    g.appendChild(layerTxt);

    const titleTxt = document.createElementNS(svgNS, "text");
    titleTxt.setAttribute("x", String(p.x + 12));
    titleTxt.setAttribute("y", String(p.y + 36));
    titleTxt.setAttribute("class", "arch-node-title");
    titleTxt.textContent = node.label.length > 22 ? `${node.label.slice(0, 21)}…` : node.label;
    g.appendChild(titleTxt);

    if (node.role) {
      const roleTxt = document.createElementNS(svgNS, "text");
      roleTxt.setAttribute("x", String(p.x + 12));
      roleTxt.setAttribute("y", String(p.y + 52));
      roleTxt.setAttribute("class", "arch-node-role");
      roleTxt.textContent = node.role.length > 26 ? `${node.role.slice(0, 25)}…` : node.role;
      g.appendChild(roleTxt);
    }

    g.addEventListener("click", () => {
      appState.selectedArchNodeId = node.id;
      renderArchitectFlow(bp);
      renderArchNodeInspector(bp);
      pulseHaptic(10);
    });
    svg.appendChild(g);
  });

  stage.appendChild(svg);
  renderArchNodeInspector(bp);
}

function renderArchitectDecisions(bp) {
  const list = byId("archDecisionsList");
  if (!list) return;
  list.replaceChildren();
  const decisions = Array.isArray(bp.decisions) ? bp.decisions : [];
  if (decisions.length === 0) {
    const empty = document.createElement("div");
    empty.className = "empty-road";
    empty.textContent = "Single recommended design — no competing ADR trade-offs needed.";
    list.appendChild(empty);
    return;
  }

  decisions.forEach((opt) => {
    const isSelected = appState.selectedDecisionId === opt.id;
    const card = document.createElement("div");
    card.className = `adr-card${isSelected ? " selected" : ""}`;

    const top = document.createElement("div");
    top.className = "adr-top";
    const title = document.createElement("div");
    title.className = "adr-title";
    title.textContent = opt.title;

    const badges = document.createElement("div");
    badges.className = "adr-badges";
    if (opt.recommended) {
      const rec = document.createElement("span");
      rec.className = "adr-pill rec";
      rec.textContent = "RECOMMENDED";
      badges.appendChild(rec);
    }
    if (opt.effort) {
      const eff = document.createElement("span");
      eff.className = "adr-pill";
      eff.textContent = opt.effort;
      badges.appendChild(eff);
    }
    if (opt.cost) {
      const cost = document.createElement("span");
      cost.className = "adr-pill";
      cost.textContent = opt.cost;
      badges.appendChild(cost);
    }
    top.append(title, badges);

    const cols = document.createElement("div");
    cols.className = "adr-cols";

    const prosBox = document.createElement("div");
    prosBox.className = "adr-list-box";
    const prosLbl = document.createElement("div");
    prosLbl.className = "adr-list-label pros";
    prosLbl.textContent = "PROS";
    const prosUl = document.createElement("ul");
    prosUl.className = "adr-list";
    (opt.pros || []).forEach((p) => {
      const li = document.createElement("li");
      li.textContent = p;
      prosUl.appendChild(li);
    });
    prosBox.append(prosLbl, prosUl);

    const consBox = document.createElement("div");
    consBox.className = "adr-list-box";
    const consLbl = document.createElement("div");
    consLbl.className = "adr-list-label cons";
    consLbl.textContent = "CONS";
    const consUl = document.createElement("ul");
    consUl.className = "adr-list";
    (opt.cons || []).forEach((c) => {
      const li = document.createElement("li");
      li.textContent = c;
      consUl.appendChild(li);
    });
    consBox.append(consLbl, consUl);
    cols.append(prosBox, consBox);

    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "adr-select-btn";
    btn.textContent = isSelected ? "SELECTED FOR BUILD" : "SELECT OPTION";
    btn.addEventListener("click", () => {
      appState.selectedDecisionId = opt.id;
      renderArchitectDecisions(bp);
      renderArchitectBuild(bp);
      pulseHaptic(12);
    });

    card.append(top, cols, btn);
    list.appendChild(card);
  });
}

function renderArchitectBuild(bp) {
  const note = byId("archSelectedOptionNote");
  const list = byId("archPhasesList");
  if (!list) return;
  list.replaceChildren();

  const decisions = Array.isArray(bp.decisions) ? bp.decisions : [];
  const chosen = decisions.find((d) => d.id === appState.selectedDecisionId) || decisions[0];
  if (note) {
    note.textContent = chosen
      ? `BUILD TARGET: ${chosen.title} (${chosen.cost || "$0"} · ${chosen.effort || "Medium"})`
      : `BUILD TARGET: ${bp.title}`;
  }

  const phases = Array.isArray(bp.phases) ? bp.phases : [];
  if (phases.length === 0) {
    const empty = document.createElement("div");
    empty.className = "empty-road";
    empty.textContent = "Ready to dispatch directly to Antigravity CLI.";
    list.appendChild(empty);
    return;
  }

  phases.forEach((ph) => {
    const card = document.createElement("div");
    card.className = "phase-card";

    const head = document.createElement("div");
    head.className = "phase-head";
    const step = document.createElement("span");
    step.className = "phase-step";
    step.textContent = `PHASE ${String(ph.step || 1).padStart(2, "0")}`;
    const title = document.createElement("span");
    title.className = "phase-title";
    title.textContent = ph.title;
    head.append(step, title);

    const ul = document.createElement("ul");
    ul.className = "phase-tasks";
    (ph.tasks || []).forEach((t) => {
      const li = document.createElement("li");
      li.textContent = t;
      ul.appendChild(li);
    });

    card.append(head, ul);

    if (Array.isArray(ph.files) && ph.files.length > 0) {
      const filesWrap = document.createElement("div");
      filesWrap.className = "phase-files";
      ph.files.forEach((f) => {
        const tag = document.createElement("span");
        tag.className = "phase-file-tag";
        tag.textContent = f;
        filesWrap.appendChild(tag);
      });
      card.appendChild(filesWrap);
    }

    list.appendChild(card);
  });
}

function openArchitectModal() {
  const bp = appState.activeBlueprint;
  if (!bp) return;
  byId("archEmblem").innerHTML = EMBLEMS.architect;
  byId("archId").textContent = bp.blueprint_id || "BP-01";
  byId("archTitle").textContent = bp.title || "SYSTEM BLUEPRINT";
  byId("archSummary").textContent = bp.summary || "";
  renderArchitectFlow(bp);
  renderArchitectDecisions(bp);
  renderArchitectBuild(bp);
  setArchitectTab(appState.activeArchTab || "flow");

  const modal = byId("architectModal");
  modal.classList.add("open");
  modal.setAttribute("aria-hidden", "false");
}

function closeArchitectModal() {
  const modal = byId("architectModal");
  if (!modal) return;
  modal.classList.remove("open");
  modal.setAttribute("aria-hidden", "true");
}

async function triggerBlueprintBuild() {
  const bp = appState.activeBlueprint;
  if (!bp) return;
  const decisions = Array.isArray(bp.decisions) ? bp.decisions : [];
  const chosen = decisions.find((d) => d.id === appState.selectedDecisionId) || decisions[0];
  const basePrompt = bp.implementation_prompt || `Implement ${bp.title} in the Jarvis repository.`;
  const chosenClause = chosen ? ` Use architectural option: '${chosen.title}'.` : "";
  const fullInstruction = `${basePrompt}${chosenClause}`;

  closeArchitectModal();
  await dispatchInstruction(fullInstruction);
}

/* EVENT BINDINGS */
byId("voiceOrb").addEventListener("click", toggleVoiceSession);

byId("backToLiveBtn").addEventListener("click", () => {
  appState.inspectedHistoryId = null;
  renderPipeline();
  pulseHaptic(10);
});

byId("viewModeBtn").addEventListener("click", () => {
  appState.viewAllLanes = !appState.viewAllLanes;
  renderPipeline();
});

byId("commandForm").addEventListener("submit", (e) => {
  e.preventDefault();
  const input = byId("commandInput");
  const val = input.value;
  input.value = "";
  dispatchInstruction(val);
});

document.querySelectorAll(".chip").forEach((chip) => {
  chip.addEventListener("click", () => dispatchInstruction(chip.dataset.cmd || ""));
});

byId("modalCloseBtn").addEventListener("click", closeCheckpointModal);
byId("modalDismissBtn").addEventListener("click", closeCheckpointModal);
byId("holoBackdrop").addEventListener("click", closeCheckpointModal);

byId("openBlueprintBtn").addEventListener("click", openArchitectModal);
byId("archCloseBtn").addEventListener("click", closeArchitectModal);
byId("archDismissBtn").addEventListener("click", closeArchitectModal);
byId("archBackdrop").addEventListener("click", closeArchitectModal);
byId("archBuildBtn").addEventListener("click", triggerBlueprintBuild);
byId("archSpeakBtn").addEventListener("click", () => {
  const bp = appState.activeBlueprint;
  if (!bp || !("speechSynthesis" in window)) return;
  window.speechSynthesis.cancel();
  const utter = new SpeechSynthesisUtterance(`${bp.title}. ${bp.summary}`);
  utter.rate = 1.04;
  window.speechSynthesis.speak(utter);
});
document.querySelectorAll(".arch-tab").forEach((tabBtn) => {
  tabBtn.addEventListener("click", () => {
    setArchitectTab(tabBtn.dataset.archTab || "flow");
    pulseHaptic(8);
  });
});

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    closeCheckpointModal();
    closeArchitectModal();
  }
});

startReactorLoop();
renderPipeline();
loadClientConfig();
