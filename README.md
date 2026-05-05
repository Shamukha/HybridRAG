# Enterprise RAG Platform (FastAPI + Next.js)

A production-grade Retrieval-Augmented Generation platform with multi-format document ingestion, hybrid vector search, project workspaces, and streaming chat.

---

## Features

- **Multi-format ingestion** — PDF (with OCR fallback), DOCX, PPTX, CSV, JSON, XML, images, URLs
- **Hybrid RAG pipeline** — dense vector search (Milvus HNSW) + sparse BM25, cross-encoder reranking, token-budget context optimization
- **Projects & Threads** — project workspaces with custom AI instructions shared across all threads; per-thread conversation isolation; auto-generated project summaries
- **Streaming chat** — SSE-based streaming with inline citations and follow-up suggestions
- **URL ingestion** — paste any URL in chat; content is fetched, chunked, and cached per thread in Redis
- **Analytics pipeline** — dedicated CSV/Excel Q&A path using pandas + LLM
- **Auth** — email/password JWT + refresh tokens + Google OAuth (ID token & auth-code flows)
- **RBAC** — admin / manager / analyst / viewer / guest role hierarchy with document-level role visibility
- **Semantic cache** — per-thread response cache keyed on query similarity (threshold 0.92) to skip redundant LLM calls
- **Observability** — structured logs, per-query latency / token / cost telemetry in `query_logs` table
- **Storage** — MinIO for raw document blobs; Milvus for vector chunks

---

## Architecture

```
frontend/          Next.js app (chat UI, project manager, auth pages)
app/
  api/routes/      FastAPI route handlers (auth, chat, ingest, admin)
  services/        Business logic (RAG, orchestration, ingestion, summaries)
  rag/             Retrieval internals (vector store, reranker, cache, chunker)
  db/              SQLAlchemy models + Alembic migrations
  workers/         Celery tasks (async document processing)
  prompts/         Jinja2 prompt templates
docker-compose.yml PostgreSQL, Redis, MinIO, etcd, Milvus
```

---

## Data Model

```
User
 ├── Projects  (instructions, summary, threads[])
 │    └── Threads  (project_id FK, nullable)
 │         ├── Messages
 │         └── ThreadDocuments  ──→  Documents (chunks in Milvus)
 └── Threads  (standalone — project_id = NULL)
```

- A **Thread** with `project_id = NULL` is fully standalone and isolated.
- A **Thread** inside a Project inherits the project's `instructions` on every query but never shares message history with sibling threads.
- `Project.summary` is an LLM-generated prose overview of all threads — display only, never fed back to the LLM.

---

## Project & Thread Behaviour

### Custom AI Instructions
Set on a project via `PATCH /api/v1/chat/projects/{id}`. On every query, `_load_project_instructions()` (`rag_service.py:213`) fetches `Project.instructions` and injects it into the prompt template (`rag_prompt.j2`, `openqa_prompt.j2`, `analytics_prompt.j2`). Standalone threads receive no instructions.

### Conversation Memory
Each thread loads its last **12 messages** (`rag_service.py:311`) — scoped strictly to that thread. No cross-thread memory exists anywhere in the stack.

### Project Summary
After every query, `_refresh_summaries()` (`rag_service.py:93`) triggers `maybe_refresh_project_summary()` (`project_summary_service.py:17`). On first creation (summary is NULL), it pulls the 10 most recent threads × 5 messages each and generates a 2–4 sentence prose summary stored in `Project.summary`. Force-refresh any time via `POST /api/v1/chat/projects/{id}/summary/regenerate`.

---

## End-to-End Request Flow

### 1 — Authentication
| Endpoint | File | Line |
|---|---|---|
| `POST /api/v1/auth/signup` | `app/api/routes/auth.py` | 46 |
| `POST /api/v1/auth/login` | `app/api/routes/auth.py` | 55 |
| `POST /api/v1/auth/refresh` | `app/api/routes/auth.py` | 65 |
| `POST /api/v1/auth/logout` | `app/api/routes/auth.py` | 74 |
| `POST /api/v1/auth/google/id-token` | `app/api/routes/auth.py` | 80 |
| `POST /api/v1/auth/google/code` | `app/api/routes/auth.py` | 90 |
| `GET  /api/v1/auth/me` | `app/api/routes/auth.py` | 114 |

Login returns `access_token` + `refresh_token`. All subsequent requests carry `Authorization: Bearer <access_token>`.

### 2 — Project Setup
| Endpoint | File | Line |
|---|---|---|
| `POST   /api/v1/chat/projects` | `app/api/routes/chat.py` | 50 |
| `GET    /api/v1/chat/projects` | `app/api/routes/chat.py` | 68 |
| `GET    /api/v1/chat/projects/{id}` | `app/api/routes/chat.py` | 81 |
| `PATCH  /api/v1/chat/projects/{id}` | `app/api/routes/chat.py` | 89 |
| `DELETE /api/v1/chat/projects/{id}` | `app/api/routes/chat.py` | 106 |
| `GET    /api/v1/chat/projects/{id}/summary` | `app/api/routes/chat.py` | 116 |
| `POST   /api/v1/chat/projects/{id}/summary/regenerate` | `app/api/routes/chat.py` | 128 |

### 3 — Thread Management
| Endpoint | File | Line |
|---|---|---|
| `POST   /api/v1/chat/threads` | `app/api/routes/chat.py` | 144 |
| `GET    /api/v1/chat/threads` | `app/api/routes/chat.py` | 163 |
| `DELETE /api/v1/chat/threads/{id}` | `app/api/routes/chat.py` | 168 |
| `GET    /api/v1/chat/threads/{id}/messages` | `app/api/routes/chat.py` | 180 |
| `GET    /api/v1/chat/threads/{id}/summary` | `app/api/routes/chat.py` | 291 |
| `POST   /api/v1/chat/threads/{id}/summary/regenerate` | `app/api/routes/chat.py` | 303 |

Pass `"project_id"` in the create body to attach the thread to a project. Omit it for a standalone isolated thread.

### 4 — Document Ingestion
| Endpoint | File | Line |
|---|---|---|
| `POST /api/v1/ingest/upload` | `app/api/routes/ingest.py` | 29 |
| `GET  /api/v1/ingest/documents/{id}/status` | `app/api/routes/ingest.py` | 77 |
| `GET  /api/v1/ingest/documents` | `app/api/routes/ingest.py` | 85 |
| `PUT  /api/v1/ingest/documents/{id}/permissions` | `app/api/routes/ingest.py` | 93 |
| `DELETE /api/v1/ingest/documents/{id}` | `app/api/routes/ingest.py` | 107 |
| `GET  /api/v1/ingest/threads/{id}/documents` | `app/api/routes/ingest.py` | 120 |

Upload is `multipart/form-data` with `file` + optional `thread_id`. Processing runs in a FastAPI `BackgroundTask`: chunk → embed → insert into Milvus. Poll status until `"ready"` before querying.

### 5 — Chat (Streaming)
| Endpoint | File | Line |
|---|---|---|
| `POST /api/v1/chat/threads/{id}/message/stream` | `app/api/routes/chat.py` | 212 |
| `POST /api/v1/chat/threads/{id}/message` | `app/api/routes/chat.py` | 195 |
| `POST /api/v1/chat/messages/{id}/feedback` | `app/api/routes/chat.py` | 250 |

The streaming endpoint returns `text/event-stream`. Events in order:
```
data: [CITATIONS]:{...}     sources, emitted before first token
data: "token"               answer tokens (JSON-encoded to survive SSE newlines)
data: [SUGGESTIONS]:{...}   follow-up question suggestions
data: [DONE]                stream finished
```

#### Internal pipeline (triggered by the stream endpoint)

```
rag_service.py:308    Kick off query enhancement (HyPE/HyDE) in parallel
rag_service.py:311    Load last 12 messages — this thread only
rag_service.py:315    Wait for any newly uploaded doc to reach status=ready
rag_service.py:326    Wipe memory if new attachment (prevents stale-file contamination)
rag_service.py:331    Detect URL in question → fetch, chunk, cache in Redis (thread-scoped)
rag_service.py:352    Load Project.instructions (null for standalone threads)
rag_service.py:356    Classify intent: CASUAL / RAG / ANALYTICS
rag_service.py:370    Route to pipeline:
  orchestration_service.py:247   Semantic cache lookup (user_id:thread_id:query)
  orchestration_service.py:302   LangChain pipeline:
      _query_enhance_step  →  rewrite query + compute embedding
      _file_select_step    →  pick most relevant file from thread's docs
      _retrieve_step       →  Milvus hybrid search (doc IDs scoped to this thread)
      _rerank_step         →  cross-encoder reranking
      _optimize_step       →  trim to token budget
  orchestration_service.py:392   Render prompt with chunks + memory + instructions
  orchestration_service.py:396   stream_llm() → SSE tokens to client
rag_service.py:388    Save user + assistant messages to DB (thread-scoped)
rag_service.py:171    Log query metrics (latency, tokens, cost)
rag_service.py:181    Refresh thread summary + project summary (background)
```

---

## Setup & Run

### Prerequisites
- Docker & Docker Compose
- Python 3.11+
- Node.js 18+ (for frontend)

### 1 — Start infrastructure
```bash
docker compose up -d
# Starts: PostgreSQL 16, Redis 7, MinIO, etcd, Milvus 2.4
```

### 2 — Configure environment
```env
# Database
DATABASE_URL=postgresql+asyncpg://rag:rag@localhost:5432/ragdb

# Vector DB
MILVUS_HOST=localhost
MILVUS_PORT=19530

# Object storage
MINIO_ENDPOINT=localhost:9000
MINIO_ACCESS_KEY=minioadmin
MINIO_SECRET_KEY=minioadmin
MINIO_BUCKET=rag-docs

# Cache / queue
REDIS_URL=redis://localhost:6379/0
CELERY_BROKER_URL=redis://localhost:6379/1
CELERY_RESULT_BACKEND=redis://localhost:6379/2

# LLM (pick one or both; Databricks takes priority)
NVIDIA_API_KEY=<key>
NVIDIA_MODEL=meta/llama-3.1-8b-instruct
DATABRICKS_TOKEN=<token>
DATABRICKS_URL=<serving-endpoint-base-url>
DATABRICKS_MODEL=<endpoint-name>

# Embeddings & reranking (HuggingFace model names)
EMBEDDING_MODEL=sentence-transformers/all-MiniLM-L6-v2
RERANKER_MODEL=cross-encoder/ms-marco-MiniLM-L6-v2

# Auth
JWT_SECRET_KEY=<strong-random-secret>
GOOGLE_CLIENT_ID=<your-client-id>
GOOGLE_CLIENT_SECRET=<your-client-secret>
GOOGLE_REDIRECT_URI=http://localhost:3000/auth/callback

# Optional
ADMIN_BOOTSTRAP_EMAIL=admin@example.com
APP_DEBUG=false
```

### 3 — Run migrations
```bash
alembic upgrade head
```

### 4 — Start backend
```bash
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

### 5 — Start Celery worker (async document processing)
```bash
celery -A app.workers.tasks worker --loglevel=info
```

### 6 — Start frontend
```bash
cd frontend
npm install
npm run dev        # http://localhost:3000
```

---

## Key Configuration Knobs (`app/core/config.py`)

| Variable | Default | Purpose |
|---|---|---|
| `CHUNK_SIZE` | 512 | Tokens per document chunk |
| `CHUNK_OVERLAP` | 80 | Overlap between chunks |
| `RETRIEVAL_CANDIDATE_K` | 30 | Candidates fetched from Milvus before rerank |
| `RETRIEVAL_TOP_K` | 8 | Chunks passed to LLM after rerank |
| `CONTEXT_TOKEN_BUDGET` | 5000 | Max tokens of context in prompt |
| `SEMANTIC_CACHE_THRESHOLD` | 0.92 | Cosine similarity threshold for cache hit |
| `SEMANTIC_CACHE_TTL` | 3600 | Cache entry lifetime (seconds) |
| `MILVUS_HNSW_M` | 32 | HNSW graph connectivity |
| `MILVUS_SEARCH_EF` | 256 | HNSW search beam width |

---

## RBAC Roles

| Role | Permissions |
|---|---|
| `admin` | Full access, user management |
| `manager` | Upload docs, set permissions |
| `analyst` | Upload docs, chat |
| `viewer` | Chat only, read permitted docs |
| `guest` | Read-only, no upload |

---

## API Prefix

All endpoints are served under `/api/v1/`. Interactive docs available at `http://localhost:8000/docs`.
