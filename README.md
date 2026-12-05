# Project JARVIS — Clean Architecture Backend & Voice Agent

Implements the first vertical slice of Project JARVIS following `AGENTS.md` and `project_jarvis_global_engineering_standards.md`:
- **Clean Architecture Backend (`backend/src/jarvis/`)**:
  - `domain/` — Pure Python `DailyBriefing`, `VaultScope`, and gateway/repository `Protocol`s.
  - `application/` — `DeliverBriefingUseCase` (vault-isolated to `personal`).
  - `infrastructure/` — `JsonBriefingStore`, `TelegramNotificationGateway`, `NtfyNotificationGateway`.
  - `presentation/` — FastAPI v1 API (`/api/v1/health`, `/api/v1/briefings`, `/api/v1/briefings/latest`, `/api/v1/voice/token`).
- **Continuous Voice Agent (`backend/src/jarvis/voice_agent.py`)**: LiveKit Agents 1.x with `read_morning_newspaper` and `save_quick_note` tools.
- **24/7 Self-Hosted Cloud (`deploy/docker-compose.yml`)**: Runs `livekit-server` + `jarvis-api` + `jarvis-voice` with **no session limits**, even when your MacBook is off.

## 1. Run Locally on Your MacBook

```bash
chmod +x scripts/*.sh
./scripts/setup_mac.sh
```

Edit `backend/.env` with your **Telegram** (`TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`) or **ntfy** (`NTFY_TOPIC`) details, plus your LiveKit credentials (either LiveKit Cloud or local self-hosted Docker).

- **Talk hands-free on Mac**: `./scripts/run_voice_mac.sh`
- **Start FastAPI backend**: `./scripts/run_api.sh`

## 2. Run 24/7 for Your Nothing Phone (3a) Lite (Even When MacBook Is Off)

Deploy `deploy/` on any always-on Linux VPS (e.g., Oracle Cloud Always Free, Hetzner, or Railway):

```bash
cd deploy
docker compose up -d --build
```

- **Morning Newspaper**: Any `POST /api/v1/briefings` call saves the edition and pushes it to **Telegram** / **ntfy** on your Nothing Phone (3a) Lite.
- **Voice from Anywhere**: Connect your phone to your self-hosted LiveKit server or open the LiveKit Agents Playground with your server URL and token from `POST /api/v1/voice/token`.
