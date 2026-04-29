# Enterprise RAG Platform (FastAPI + React)

## Features Implemented
- Multi-format ingestion: PDF, DOC/DOCX, PPT/PPTX, images (OCR), CSV, JSON, XML, URLs
- RAG pipeline: recursive + semantic chunking, embeddings, Qdrant vector search, BM25 hybrid retrieval, token-budget context optimization
- Source attribution: citations returned on every chat response
- Auth: email/password JWT + refresh tokens + Google ID token login endpoint
- RBAC: admin/manager/analyst/viewer/guest role hierarchy + document-level role visibility + role-protected routes
- Conversational UX: thread/session model with persistent history in PostgreSQL
- Observability: structured logs, query latency/token/cost telemetry
- Caching: Redis response cache for repeated thread queries
- Storage: MinIO for raw documents
- Async ingestion queue: Redis + RQ worker with task status polling
- Schema versioning: Alembic initialized with initial migration

## Architecture
- Backend: `app/` (FastAPI)
- Frontend: `ui/index.html` + `ui/app.js` (single-module React client served by FastAPI)
- Infra: `docker-compose.yml` (Postgres, Qdrant, MinIO, Redis)

## Run
1. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
2. Start infra:
   ```bash
   docker compose up -d
   ```
3. Ensure `.env` has at least:
   ```env
   DATABASE_URL=postgresql+asyncpg://rag:rag@localhost:5432/ragdb
   QDRANT_URL=http://localhost:6333
   REDIS_URL=redis://localhost:6379/0
   MINIO_ENDPOINT=localhost:9000
   MINIO_ACCESS_KEY=minioadmin
   MINIO_SECRET_KEY=minioadmin
   MINIO_BUCKET=rag-docs
   JWT_SECRET_KEY=<strong-random-secret>
   GOOGLE_CLIENT_ID=<your-client-id>
   GOOGLE_CLIENT_SECRET=<your-client-secret>
   DATABRICKS_TOKEN=<token>
   DATABRICKS_URL=<serving-endpoints-base-url>
   DATABRICKS_MODEL=<endpoint-name>
   ```
4. Start backend:
   ```bash
   uvicorn app.main:app --reload --port 8000
   ```
5. Start ingestion worker:
   ```bash
   rq worker ingest --url redis://localhost:6379/0 --path .
   ```
6. Run migrations (new DBs):
   ```bash
   alembic upgrade head
   ```
7. Open UI:
   - `http://localhost:8000`

## Key Endpoints
- Auth: `/api/v1/auth/*`
- Ingest: `/api/v1/ingest/*`
  - sync upload: `POST /api/v1/ingest/upload`
  - async upload: `POST /api/v1/ingest/upload-async`
  - task status: `GET /api/v1/ingest/tasks/{task_id}`
- Chat: `/api/v1/chat/*`
- Admin: `/api/v1/admin/*`

## Notes
- Thread persistence mirrors ChatGPT style: each conversation has a stable thread ID, messages are stored in DB, and loaded back as context.
- Chat input uses a plus-button upload in the composer and polls async ingestion task status.
