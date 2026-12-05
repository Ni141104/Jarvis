---
name: jarvis-orchestration-agents
description: >-
  Enforces workflow automation, stateful agent orchestration, LLM routing, and
  Model Context Protocol (MCP) standards for Project JARVIS using n8n, LangGraph,
  Gemini, OpenAI, and FastMCP. Use when building n8n webhook contracts, LangGraph
  state machines, HITL interrupts, LLM adapters, or MCP tools/clients.
compatibility: Python 3.12+, LangGraph, n8n, google-genai, openai, mcp / FastMCP
---

# JARVIS Orchestration, Agents & MCP Standard

## 1. n8n vs. LangGraph Boundary
- **Default to `n8n`** for deterministic, linear, or scheduled workflows: Gmail job-alert polling, deduplication, morning briefings, calendar checks, Telegram dispatch, and basic retries[cite: 1].
- **Use `LangGraph` only** when a workflow requires cyclic reflection, dynamic tool selection, multi-step planning, or durable human-in-the-loop (HITL) pause/resume[cite: 1].
- **n8n ↔ FastAPI Contract**:
  - Authenticate all webhooks with HMAC-SHA256 signatures or bearer tokens stored in environment secrets.
  - Include an `idempotency_key` (e.g., Gmail `message_id` or `event_id`) in every webhook payload so n8n retries never create duplicate records.
  - Export n8n workflows as version-controlled JSON under `workflows/` with credentials stripped.

## 2. LangGraph Stateful Agent Rules
- **Typed State & Pure Nodes**: Define graph state with `TypedDict` or Pydantic v2 and explicit reducers (e.g., `add_messages` only where accumulation is needed). Nodes must return partial state updates, never mutate state in place.
- **Durable Checkpointing**: Use `AsyncPostgresSaver` backed by Supabase PostgreSQL in production (`InMemorySaver` is strictly for unit tests). Always pass a deterministic `thread_id` and an explicit top-level `recursion_limit` in the runtime config.
- **Human-in-the-Loop (`interrupt()`) Discipline**:
  - Pause with `interrupt(payload)` before consequential actions (sending messages, submitting applications, mutating Jira/company data, or executing risky Mac commands)[cite: 1].
  - Keep `interrupt()` payloads strictly JSON-serializable.
  - **Never** wrap `interrupt()` in a broad `try/except Exception` block, and **never** conditionally skip or reorder `interrupt()` calls within a node.
  - **Idempotency**: Because a node re-executes from the top on `Command(resume=...)`, place non-idempotent side effects in a separate node *after* the interrupt gate.
- **Modular Subgraphs**: Compile domain specialists (Career Researcher, Learning Planner, Company Status) as isolated subgraphs rather than one monolithic graph.

## 3. Gemini + OpenAI Routing & Cost Control
- **Official SDKs**: Use the unified `google-genai` SDK for Gemini and the official `openai` async SDK for OpenAI. Wrap both behind a `LLMGateway` protocol in `domain/gateways/` so models remain replaceable[cite: 1].
- **Strict Vault-to-Provider Policy**:
  - Never route `company_vault` data (Jira, company Gmail, internal RAG, meeting audio/transcripts) to consumer or unapproved AI endpoints[cite: 1]. Enforce an explicit `allowed_providers` allowlist per `VaultScope`.
  - Never assume a consumer Gemini or ChatGPT subscription grants automated API quota; track token usage and enforce per-workflow budget caps[cite: 1].
- **Structured & Evidence-Backed Outputs**:
  - Use native structured outputs (Pydantic v2 schemas) for extraction and evaluation nodes.
  - Every research output (salary range, work-life balance, company RAG answer) must include `sources: list[SourceRef]`, `retrieved_at`, and `confidence` / `is_estimated` flags[cite: 1]. Never fabricate missing metrics[cite: 1].

## 4. Model Context Protocol (MCP) Standards
- **Transport**: Use `streamable-http` (`mount_path="/mcp"`) for network-accessible JARVIS MCP servers (built with `FastMCP`) and `stdio` only for local Cursor/desktop tool bridges.
- **Least-Privilege Tooling**:
  - Partition MCP servers by vault (`personal-mcp`, `career-mcp`, `company-mcp`) rather than exposing one super-server with access to all vaults.
  - Define explicit Pydantic input schemas and `outputSchema` on tools so clients receive typed responses.
- **Security**:
  - Hold all OAuth tokens and API keys in the host/server environment—never pass credentials through LLM context or tool arguments.
  - Apply the same HITL confirmation gate to MCP tool mutations as to direct API calls.
  - Do not hard-code Nothing Essential Space MCP calls until verified on the target device; isolate it behind an optional adapter interface[cite: 1].