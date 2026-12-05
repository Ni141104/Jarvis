---
name: jarvis-data-persistence
description: >-
  Enforces database, ORM, migration, and vector storage standards for Project JARVIS
  using Supabase PostgreSQL, SQLAlchemy 2.0 async, Alembic, and Qdrant. Use when
  defining ORM models, repositories, database sessions, Alembic migrations, or
  Qdrant vector collections and retrieval queries.
compatibility: Python 3.12+, SQLAlchemy 2.0, asyncpg, Alembic, Supabase PostgreSQL, Qdrant
---

# JARVIS Data Persistence & Vector Storage Standard

## 1. Vault Isolation in PostgreSQL & Qdrant
Never store Personal, Career, and Company records in shared tables or shared vector collections.
- **PostgreSQL Schemas**: Isolate tables into three dedicated schemas inside Supabase PostgreSQL:
  - `personal` (calendar snapshots, learning goals, diet logs, personal notes, Mac action logs)
  - `career` (LinkedIn job alerts, company research, salary evidence, application status)
  - `company` (Jira snapshots, company email summaries, meeting metadata)
- **Qdrant Collections**: Use strictly separate collections per vault (`personal_memory`, `career_intel`, `company_rag_cache`). Do **not** rely solely on payload filtering to separate `company` data from `personal` or `career` data.

## 2. Supabase PostgreSQL & SQLAlchemy 2.0 Async
- **Connection Routing**:
  - Use Supabase **Transaction Pooler (port `6543`)** for the FastAPI runtime. Because PgBouncer/Supavisor in transaction mode reassigns backend connections per transaction, disable prepared statement caching in `asyncpg` (`connect_args={"statement_cache_size": 0}`) and set `pool_pre_ping=False` to avoid `prepared statement already exists` and `idle in transaction` errors.
  - Use the **Direct Connection (port `5432`)** exclusively for Alembic migrations and DDL operations.
- **SQLAlchemy 2.0 Style Only**:
  - Use `DeclarativeBase`, `Mapped[...]`, and `mapped_column(...)` exclusively. Do not use legacy 1.x `Column()` or `session.query()`.
  - Use `async_sessionmaker(expire_on_commit=False)` and explicit `select()` statements.
  - Always define a deterministic `MetaData(naming_convention=...)` on `Base` (`ix`, `uq`, `ck`, `fk`, `pk`) so Alembic generates predictable constraint names.
- **Repository Pattern**:
  - ORM models live in `infrastructure/persistence/models/` and must **never** leak into `domain/` or `presentation/`.
  - Map ORM rows to pure domain entities inside repository implementations (`infrastructure/persistence/repositories/`).
  - Manage transaction boundaries (`async with uow:`) at the Use Case / Unit of Work level, not inside individual repository methods.

## 3. Alembic Migration Rules
- Configure `alembic/env.py` for async execution (`async_engine_from_config`) with `include_schemas=True` and a filter allowing only `personal`, `career`, and `company` schemas (ignore Supabase internal schemas like `auth`, `storage`, `realtime`).
- Use chronological filenames in `alembic.ini`: `file_template = %%(year)d%%(month).2d%%(day).2d_%%(rev)s_%%(slug)s`.
- **Never trust `--autogenerate` blindly**:
  - Review every generated migration for destructive drops (e.g., column renames generated as drop + add).
  - Never add a `NOT NULL` column without a default or a 3-step expand/backfill/contract migration.
  - Keep schema migrations separate from heavy data backfills.
  - Implement explicit `downgrade()` functions (or raise `NotImplementedError` intentionally if irreversible).

## 4. Qdrant Vector Database Standards
- Use `AsyncQdrantClient` wrapped behind a `VectorStoreGateway` interface in `domain/gateways/`.
- **Payload Schema**: Every point payload must include:
  - `vault` (`"personal" | "career" | "company"`)
  - `source_url` or `source_id` (required for evidence-backed research and RAG citations)
  - `created_at` (ISO-8601 UTC timestamp)
  - `confidence` or `verified` metadata where applicable
- **Indexing & Retrieval**:
  - Create payload indexes (`create_payload_index`) on frequently filtered fields (`vault`, `entity_type`, `created_at`, `company_name`).
  - Always enforce a minimum `score_threshold` on similarity searches so low-confidence matches are surfaced as uncertain rather than hallucinated.
  - Store `company` embeddings only when authorized by company policy, and attach TTL/retention metadata for meeting transcripts.