---
name: jarvis-clients-notifications
description: >-
  Enforces desktop agent, mobile client, and notification standards for Project
  JARVIS using Tauri v2 + React, React Native, Telegram Bot API, and Firebase
  Cloud Messaging (FCM). Use when building macOS local commands, Tauri
  capabilities, React Native screens/push handlers, or Telegram/FCM adapters.
compatibility: Tauri v2, Rust, React, TypeScript, React Native (New Architecture), FCM, Telegram Bot API
---

# JARVIS Clients & Notifications Standard

## 1. Local macOS Agent (`Tauri v2 + React`)
The macOS agent bridges cloud commands to local apps, Shortcuts, AppleScript, volume, and permitted files[cite: 1].
- **Outbound-Only Authenticated Relay**: Never expose local HTTP/WebSocket ports to the public internet[cite: 1]. Connect outbound from the Mac agent to the FastAPI backend over TLS with device-scoped tokens, and publish periodic heartbeat/online status so the mobile app knows when the Mac is asleep or offline[cite: 1].
- **Strict Action Allowlist**: Implement every macOS action as an explicit, strongly typed Rust `#[tauri::command]` (e.g., `open_app`, `set_volume`, `run_shortcut`). Never expose a generic shell-execution command (`sh -c`) to the cloud or frontend[cite: 1].
- **Tauri v2 Capability Security**:
  - Group permissions into minimal capability files inside `src-tauri/capabilities/` (e.g., `macos-core.json`, `shortcuts-bridge.json`) rather than one monolithic file.
  - Enable `removeUnusedCommands: true` and `freezePrototype: true` in `tauri.conf.json`, and keep `dangerousDisableAssetCspModification: false`.
  - Store runtime tokens and secrets in the macOS Keychain (OS keyring), never in `tauri.conf.json` or frontend `localStorage`.
- **Approval & Audit**: Require explicit HITL confirmation before destructive or sensitive local actions, and log every executed command with timestamp and caller identity[cite: 1].

## 2. Mobile Client (`React Native`)
Target **Nothing Phone (3a) Lite** (Android) with React Native New Architecture[cite: 1].
- **Thin Client Architecture**: Keep business logic, LLM calls, and vault enforcement on the FastAPI backend. Mobile holds only UI state, offline cache, and authenticated API/WebSocket clients.
- **FCM & Background Handling (`@react-native-firebase/messaging`)**:
  - Register `setBackgroundMessageHandler` at the top-level app entry file (`index.js`) *before* `AppRegistry.registerComponent`, never inside a React component.
  - Explicitly request `POST_NOTIFICATIONS` on Android API 33+ before expecting notification UI.
  - Sync the device registration token / Firebase Installation ID (FID) to the backend with a timestamp on startup and refresh; prune stale or `UNREGISTERED` tokens on the backend.
  - Never send sensitive personal or company payloads via FCM topics; use direct device targeting and keep sensitive details behind an authenticated fetch on tap.
- **Essential Space Guardrail**: Do not assume Essential Space exposes a public API or MCP server on Nothing Phone (3a) Lite[cite: 1]. Build quick-capture using standard Android Share Intents first, and isolate any future Essential Space integration behind a feature-flagged adapter[cite: 1].

## 3. Notifications (`Telegram + Firebase`)
Wrap both channels behind a `NotificationGateway` protocol in `domain/gateways/` so workflows stay channel-agnostic.
- **Telegram (Phase 1 Default)**:
  - Use Telegram for daily briefings, high-priority job shortlists, reminders, workflow failures, and remote commands—never as a permanent database[cite: 1].
  - Validate incoming webhooks using the `X-Telegram-Bot-Api-Secret-Token` header and enforce an explicit `ALLOWED_TELEGRAM_CHAT_IDS` allowlist so unauthorized users cannot trigger JARVIS commands.
  - Support inline keyboard callbacks (`Approve` / `Reject`) mapped to LangGraph `thread_id` / n8n resume webhooks for HITL gates.
- **Notification Hygiene**: Batch non-urgent updates into a morning briefing and end-of-day summary[cite: 1]. Only trigger immediate push/Telegram alerts for urgent events, schedule conflicts, or high-scoring job matches[cite: 1].