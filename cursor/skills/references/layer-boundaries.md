# Clean Architecture Layer Boundaries & Import Matrix

## 1. Allowed Import Matrix

| Layer | May Import From | Must NEVER Import From |
| :--- | :--- | :--- |
| **`domain/`** | Python standard library (`dataclasses`, `typing`, `enum`, `datetime`, `uuid`, `abc`) | `fastapi`, `pydantic`, `sqlalchemy`, `qdrant_client`, `langgraph`, `google.genai`, `openai`, `application/`, `infrastructure/`, `presentation/` |
| **`application/`** | `domain/`, Python standard library, `pydantic` (only if used for frozen Command/Result DTOs) | `fastapi`, `sqlalchemy`, `qdrant_client`, `infrastructure/`, `presentation/` |
| **`infrastructure/`** | `domain/`, `application/` (DTOs only), external SDKs (`sqlalchemy`, `qdrant_client`, `google.genai`, `openai`, `fastmcp`, `httpx`) | `fastapi` (except MCP ASGI mounting if isolated), `presentation/` |
| **`presentation/`** | `domain/`, `application/`, `infrastructure/` (strictly inside `dependencies.py` composition root), `fastapi`, `pydantic` | Direct ORM queries or vendor SDK calls inside route handlers |

## 2. Concrete Mapping Flow (Example: Job Intelligence Workflow)

1. **Webhook / Route (`presentation/api/v1/career.py`)**
   - Validates incoming `n8n` webhook signature and payload via a Pydantic v2 `JobAlertWebhookRequest`.
   - Converts it into an `EvaluateJobAlertCommand` DTO and calls `await use_case.execute(cmd)`.
2. **Use Case (`application/use_cases/evaluate_job_alert.py`)**
   - Accepts `JobRepository`, `VectorStoreGateway`, `LLMGateway`, and `NotificationGateway` protocols via `__init__`.
   - Enforces `VaultScope.CAREER` on every repository and gateway call.
   - Runs deterministic eligibility checks before invoking `LLMGateway`.
   - Commits via `UnitOfWork` and returns `JobEvaluationResultDTO`.
3. **Domain (`domain/entities/job_opportunity.py`)**
   - Holds `JobOpportunity`, `SalaryRange(min, max, currency, is_disclosed)`, and `SourceRef(url, retrieved_at)`.
   - Encapsulates invariant checks (e.g., rejecting fabricated salary ranges without `is_disclosed` or `sources`).
4. **Infrastructure (`infrastructure/persistence/repositories/pg_job_repo.py`)**
   - Translates `JobOpportunity` ↔ `CareerJobModel` (SQLAlchemy 2.0 `career` schema).
   - Never returns SQLAlchemy ORM instances to the Use Case.

## 3. Code Review Checklist
- [ ] Does `domain/` pass `ruff` / `import-linter` with zero third-party framework imports?
- [ ] Is every `UseCase` testable with pure in-memory fakes (no live Supabase, Qdrant, or LLM calls)?
- [ ] Are `personal`, `career`, and `company` vault boundaries enforced via typed `VaultScope` parameters?
- [ ] Are all external HTTP/DB/LLM calls wrapped in `async` adapters with explicit timeouts?