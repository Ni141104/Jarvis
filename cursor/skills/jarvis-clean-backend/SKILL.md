---
name: jarvis-clean-backend
description: >-
  Enforces Clean Architecture, SOLID principles, FastAPI routing, and Pydantic v2 validation
  for the Project JARVIS Python backend. Use when creating or modifying backend services,
  use cases, domain entities, API endpoints, dependency injection, or DTO schemas.
compatibility: Python 3.12+, FastAPI, Pydantic v2
---

# JARVIS Clean Architecture & Backend Standard

## Directory & Dependency Rule
Dependencies must point strictly inward (`presentation` -> `application` -> `domain` <- `infrastructure`).

```text
backend/src/jarvis/
├── domain/                  # Zero external framework imports (no FastAPI, SQLAlchemy, Pydantic)
│   ├── entities/            # Pure Python dataclasses / domain models
│   ├── value_objects/       # VaultId, ConfidenceScore, SalaryRange, MacCommand
│   ├── repositories/        # Abstract base classes (ABC / Protocol) for persistence
│   ├── gateways/            # Abstract interfaces for LLMs, MCP, Notifications, MacAgent
│   └── exceptions.py        # Domain-specific errors (VaultBoundaryViolationError, etc.)
├── application/             # Orchestrates domain objects via single-responsibility Use Cases
│   ├── dto/                 # Frozen dataclasses or Pydantic v2 input/output commands
│   └── use_cases/           # One class per action (e.g., EvaluateJobAlertUseCase)
├── infrastructure/          # Concrete adapters implementing domain interfaces
│   ├── persistence/         # SQLAlchemy 2.0 & Qdrant repository implementations
│   ├── ai/                  # Gemini, OpenAI, and LangGraph adapters
│   ├── mcp/                 # Model Context Protocol clients/servers
│   └── notifications/       # Telegram Bot & Firebase Cloud Messaging adapters
└── presentation/            # FastAPI routers, dependency wiring, HTTP/webhook translation
    ├── api/v1/              # Thin route handlers delegating immediately to Use Cases
    ├── schemas/             # Pydantic v2 Request/Response models
    └── dependencies.py      # FastAPI `Depends()` composition root