const appState = {
  config: null,
  room: null,
  isConnecting: false,
  ws: null,
  hbTimer: null,
  wakeLock: null,
};

const byId = (id) => document.getElementById(id);

function appendEvent(source, text) {
  const list = byId("eventList");
  const card = document.createElement("div");
  card.className = "event-item";

  const meta = document.createElement("div");
  meta.className = "event-meta";
  const srcSpan = document.createElement("span");
  srcSpan.textContent = source;
  const timeSpan = document.createElement("span");
  timeSpan.textContent = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  meta.append(srcSpan, timeSpan);

  const body = document.createElement("div");
  body.className = "event-text";
  body.textContent = text;

  card.append(meta, body);
  list.prepend(card);
}

async function loadClientConfig() {
  try {
    const res = await fetch("/api/v1/client-config");
    const cfg = await res.json();
    appState.config = cfg;
    byId("cloudDot").classList.add("online");
    byId("modePill").textContent = cfg.execution_mode.toUpperCase();
    byId("modePill").classList.add("active");
    byId("statusLine").textContent = cfg.has_livekit
      ? "Cloud Kairos online · Voice ready"
      : "Cloud Kairos online · Text & Mac Relay ready";
    if (cfg.has_supabase_realtime) {
      connectRealtime(cfg);
    }
  } catch {
    byId("statusLine").textContent = "Unable to reach Cloud Kairos backend.";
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
      if (record.topic === cfg.mac_status_topic) {
        byId("macPill").textContent = "MAC LIVE";
        byId("macPill").classList.add("active");
      }
      if (record.topic === cfg.responses_topic && record.spoken_summary) {
        appendEvent(record.source || "KAIROS", record.spoken_summary);
      }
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
  if (appState.isConnecting) {
    return;
  }
  if (appState.room) {
    await appState.room.disconnect();
    appState.room = null;
    byId("audioContainer").replaceChildren();
    await releaseWakeLock();
    orb.classList.remove("live");
    byId("orbLabel").textContent = "KAIROS";
    byId("orbSub").textContent = "TAP TO TALK";
    byId("statusLine").textContent = "Voice session ended.";
    return;
  }

  if (!window.LivekitClient) {
    byId("statusLine").textContent = "LiveKit client loading...";
    return;
  }

  appState.isConnecting = true;
  try {
    byId("statusLine").textContent = "Connecting to Kairos voice...";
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
      }
    });
    room.on(window.LivekitClient.RoomEvent.Disconnected, () => {
      appState.room = null;
      byId("audioContainer").replaceChildren();
      releaseWakeLock();
      orb.classList.remove("live");
      byId("orbLabel").textContent = "KAIROS";
      byId("orbSub").textContent = "TAP TO END";
    });

    await room.connect(data.livekit_url, data.token);
    if (typeof room.startAudio === "function") {
      await room.startAudio();
    }
    await room.localParticipant.setMicrophoneEnabled(true);
    await acquireWakeLock();
    appState.room = room;
    orb.classList.add("live");
    byId("orbLabel").textContent = "LIVE";
    byId("orbSub").textContent = "TAP TO END";
    byId("statusLine").textContent = "Listening on Nothing Intelligence...";
  } catch (err) {
    byId("statusLine").textContent = `Voice error: ${err.message}`;
  } finally {
    appState.isConnecting = false;
  }
}

async function dispatchInstruction(instruction) {
  const text = instruction.trim();
  if (!text) return;
  appendEvent("YOU", text);
  byId("statusLine").textContent = "Routing via Kairos Orchestrator...";
  try {
    const res = await fetch("/api/v1/tasks/dispatch", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ instruction: text }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
    appendEvent(String(data.target || "KAIROS").toUpperCase(), data.message);
    byId("statusLine").textContent = `Dispatched -> ${data.route}`;
  } catch (err) {
    appendEvent("ERROR", err.message);
    byId("statusLine").textContent = "Dispatch failed.";
  }
}

byId("voiceOrb").addEventListener("click", toggleVoiceSession);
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

loadClientConfig();
