# Project JARVIS — Global Engineering & Agent Standards (`AGENTS.md`)

## 1. Project Mission & Architecture Philosophy
Project JARVIS is a modular, privacy-conscious personal AI operating assistant coordinating three domains—**Career Manager**, **Personal Life Manager**, and **Company Work Manager**—across a **Nothing Phone (3a) Lite** (mobile) and a **macOS laptop** (local desktop agent).

### Non-Negotiable Architectural Principles
1. **Automation First, Autonomy Second**: Implement deterministic, linear, and scheduled workflows in **n8n** first. Introduce **LangGraph** only when a task requires multi-step planning, cyclic reflection, dynamic tool selection, or durable human-in-the-loop (HITL) pause/resume.
2. **Hybrid Cloud + Local Execution**: Cloud services (`FastAPI`, `n8n`, `Supabase`, `Qdrant`) handle scheduled workflows, research, and notifications when the Mac is asleep. The local macOS agent (`Tauri + React`) handles allowlisted desktop actions over an outbound-only authenticated connection.
3. **Clean Architecture & SOLID**: All backend code strictly follows `presentation -> application -> domain <- infrastructure`. Domain entities and use cases must have zero dependencies on FastAPI, SQLAlchemy, Qdrant, or LLM SDKs.
4. **Provider Agnosticism**: Wrap LLM providers (`Gemini`, `OpenAI`) and notification channels (`Telegram`, `Firebase`) behind domain `Protocol` interfaces so any vendor can be swapped without touching business logic.
5. **Incremental Delivery**: Build and test one vertical slice end-to-end before adding complexity.

---

## 2. Technology Stack

| Layer | Technology |
| :--- | :--- |
| **Backend** | Python 3.12+ + FastAPI |
| **Architecture** | Clean Architecture + SOLID |
| **Workflow Automation** | n8n |
| **Agent Framework** | LangGraph (only for stateful/complex workflows) |
| **Database** | Supabase PostgreSQL |
| **Vector Database** | Qdrant |
| **ORM & Migrations** | SQLAlchemy 2.0 (async) + Alembic |
| **Validation** | Pydantic v2 |
| **AI Providers** | Gemini (`google-genai`) + OpenAI (`openai`) |
| **Integrations** | Model Context Protocol (MCP / FastMCP) |
| **Desktop Agent** | Tauri v2 (Rust) + React |
| **Mobile App** | React Native (Android / Nothing Phone 3a Lite) |
| **Notifications** | Telegram Bot API (Phase 1) + Firebase Cloud Messaging (FCM) |
| **Deployment** | Docker + Docker Compose |

---

## 3. Monorepo Layout

```text
project-jarvis/
├── AGENTS.md                        # Global rules (this file)
├── .cursor/skills/                  # Modular Cursor Agent Skills
├── backend/                         # FastAPI + Clean Architecture (domain, application, infrastructure, presentation)
├── workflows/                       # Version-controlled n8n JSON exports (credentials stripped)
├── desktop-agent/                   # Tauri v2 + React local macOS agent
├── mobile/                          # React Native mobile client
└── deploy/                          # Dockerfiles, docker-compose.yml, reverse proxy configs
```

---

## 4. Strict Data Vault Isolation
Never mix database tables, vector collections, MCP servers, or memory namespaces across the three vaults:

1. **`personal` Vault**: Calendar, tasks, learning roadmap, diet/fitness logs, personal notes, and local Mac action logs.
2. **`career` Vault**: LinkedIn job alerts, company research, salary evidence, interview prep, and application tracking.
3. **`company` Vault**: Jira tickets, company Gmail summaries, internal RAG results, codebase references, and authorized meeting metadata.

**Enforcement Rules:**
- Every repository, vector store, and LLM gateway call must accept an explicit `VaultScope`.
- **Company Data Boundary**: Never send confidential company code, Jira data, emails, or meeting transcripts to consumer or unapproved AI endpoints. Never leak `company` data into `personal` or `career` vaults.

---

## 5. Security, Privacy & Human-in-the-Loop (HITL)
- **HITL Approval Gates**: Require explicit user confirmation (via Telegram inline buttons, mobile UI, or LangGraph `interrupt()`) before sending external messages, submitting job applications, deleting files, mutating company data, or running sensitive Mac commands.
- **No Public Local Ports**: Never expose the local macOS agent to the public internet. Use an authenticated outbound relay and a strict Rust command allowlist—never a generic shell-execution endpoint.
- **Zero Secrets in Code or Prompts**: Keep API keys, OAuth tokens, and DB credentials in environment variables, Docker secrets, or macOS Keychain. Never log secrets or inject them into LLM prompts.
- **Meeting Privacy**: Never implement silent or unauthorized meeting recording. Meeting intelligence requires explicit user activation, participant consent, and company policy approval.

---

## 6. Evidence, Cost & Platform Guardrails
- **No Fabricated Evidence**: Career research (salary ranges, work-life balance) and company RAG outputs must include source links/IDs, retrieval timestamps, and explicit `is_estimated` / `confidence` flags. State clearly when evidence is weak or missing.
- **API Billing Reality**: Never assume consumer Gemini or ChatGPT subscriptions include automated API credits. Filter and deduplicate deterministically (e.g., in n8n) before invoking paid LLMs.
- **No Brittle Scraping**: Do not automate LinkedIn or consumer AI websites via headless browser scraping. Use Gmail job-alert parsing and official APIs.
- **Hardware/OS Verification**: Do not assume Nothing Essential Space exposes a public API or MCP server on Nothing Phone (3a) Lite until verified on the device; default to standard Android Share Intents.

---

## 7. Modular Skill Routing
When working in a specific layer, follow the corresponding skill under `.cursor/skills/`:
- **Backend / API / SOLID / Pydantic v2** → `.cursor/skills/jarvis-clean-backend/SKILL.md`
- **Supabase / SQLAlchemy 2.0 / Alembic / Qdrant** → `.cursor/skills/jarvis-data-persistence/SKILL.md`
- **n8n / LangGraph / Gemini + OpenAI / MCP** → `.cursor/skills/jarvis-orchestration-agents/SKILL.md`
- **Tauri + React / React Native / Telegram + FCM** → `.cursor/skills/jarvis-clients-notifications/SKILL.md`
- **Docker / Compose / Healthchecks / Secrets** → `.cursor/skills/jarvis-docker-ops/SKILL.md`