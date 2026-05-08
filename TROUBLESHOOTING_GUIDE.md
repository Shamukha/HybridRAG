# RAG Application Troubleshooting & Deployment Guide

## Quick Start: Diagnosing Issues

### 1. Check Database Schema
```bash
# Connect to PostgreSQL
docker exec postgres-1 psql -U postgres -d project

# Check if teams table exists and has manager_id
\d teams

# Should show:
# Column     | Type      | Modifiers
# -----------+-----------+-----------
# id         | character | primary key
# name       | character | not null
# description| text      |
# manager_id | integer   | not null  ← CRITICAL: Must exist
# created_at | timestamp | not null
```

**If manager_id is missing:**
```bash
# Option A: Re-create database from scratch (RECOMMENDED)
docker-compose down -v
docker-compose up -d postgres-1 redis-1 minio-1 milvus-standalone
python migrate.py

# Option B: Apply migration to existing database
docker exec postgres-1 psql -U postgres -d project
ALTER TABLE teams ADD COLUMN manager_id INTEGER NOT NULL DEFAULT 1;
ALTER TABLE teams ADD CONSTRAINT fk_manager_id FOREIGN KEY (manager_id) REFERENCES users(id);
```

---

### 2. Check Milvus Health

```bash
# Check if Milvus container is running
docker ps | grep milvus

# Check Milvus logs for errors
docker logs milvus-standalone -f

# Connect to Milvus and check collections
docker exec milvus-standalone bash -c "
python -c \"
from pymilvus import connections, utility
connections.connect(host='localhost', port=19530)
print('Milvus connection OK')
print('Collections:', utility.list_collections())
\"
"

# Check collection load state
docker exec milvus-standalone bash -c "
python -c \"
from pymilvus import connections, utility
connections.connect(host='localhost', port=19530)
for col in utility.list_collections():
    state = utility.load_state(col)
    print(f'{col}: {state}')
\"
"
```

**Expected output:**
```
Collections: ['rag_chunks_384']
rag_chunks_384: Loaded
```

**If collection is not loaded:**
```bash
# Release and reload
docker exec milvus-standalone bash -c "
python -c \"
from pymilvus import connections, Collection
connections.connect(host='localhost', port=19530)
col = Collection('rag_chunks_384')
col.release()
col.load()
print('Reloaded successfully')
\"
"
```

---

### 3. Check Redis Cache
```bash
# Connect to Redis
docker exec redis-1 redis-cli

# Check if cache is working
ping  # Should return PONG

# Check cache keys
keys "*"

# Check a specific key
get "cache_key_name"
```

---

### 4. Check MinIO Storage
```bash
# List buckets
docker exec minio-1 mc ls minio/

# List documents bucket
docker exec minio-1 mc ls minio/documents/

# Check if file exists
docker exec minio-1 mc ls minio/documents/docs/
```

---

### 5. Test End-to-End: Upload & Retrieve

```bash
# 1. Create a test user (or use existing user ID 5 from logs)
curl -X POST http://localhost:8000/api/v1/auth/register \
  -H "Content-Type: application/json" \
  -d '{
    "email": "test@example.com",
    "password": "testpass123",
    "full_name": "Test User"
  }'

# 2. Login
RESPONSE=$(curl -X POST http://localhost:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{
    "email": "test@example.com",
    "password": "testpass123"
  }')
TOKEN=$(echo $RESPONSE | jq -r '.access_token')
echo "Token: $TOKEN"

# 3. Create a thread
THREAD_RESPONSE=$(curl -X POST http://localhost:8000/api/v1/chat/threads \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"title": "Test Thread"}')
THREAD_ID=$(echo $THREAD_RESPONSE | jq -r '.id')
echo "Thread ID: $THREAD_ID"

# 4. Upload a test file
PDF_UPLOAD=$(curl -X POST http://localhost:8000/api/v1/ingest/upload \
  -H "Authorization: Bearer $TOKEN" \
  -F "file=@sample.pdf")
DOC_ID=$(echo $PDF_UPLOAD | jq -r '.document_id')
echo "Document ID: $DOC_ID"

# 5. Poll for ingestion completion
for i in {1..30}; do
  STATUS=$(curl -s -H "Authorization: Bearer $TOKEN" \
    http://localhost:8000/api/v1/ingest/documents/$DOC_ID/status \
    | jq -r '.status')
  echo "[$i] Document status: $STATUS"
  if [ "$STATUS" = "ready" ]; then
    echo "✓ Ingestion complete!"
    break
  fi
  sleep 2
done

# 6. Send a query
QUERY_RESPONSE=$(curl -X POST http://localhost:8000/api/v1/chat/threads/$THREAD_ID/message/stream \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"query": "what is this file about?"}')
echo "Response: $QUERY_RESPONSE"
```

---

## Detailed Logs Analysis

### Understanding Log Prefixes

#### Ingestion Logs
```
[INGEST:START]          # Ingestion task started
[INGEST:FETCH]          # File fetched from MinIO
[INGEST:PARSE]          # File parsed (PDF/DOCX/etc)
[INGEST:CHUNK]          # Text chunked
[INGEST:EMBED]          # Embeddings generated
[INGEST:MILVUS]         # Milvus operations
  [MILVUS:UPSERT]       # Vector insert
  [MILVUS:TIMEOUT]      # Timeout detected
  [MILVUS:ERROR]        # Exception during upsert
  [MILVUS:RETRY]        # Retry attempt
  [MILVUS:SUCCESS]      # Recovery succeeded
[INGEST:POSTGRES]       # Chunk metadata persisted
[INGEST:STATUS]         # Status updated (pending → processing → ready/failed)
[INGEST:DONE]           # Task completed
[INGEST:FAIL]           # Task failed with reason
```

#### Retrieval Logs
```
[RETRIEVAL:START]       # Retrieval initiated
[RETRIEVAL:CACHE_HIT]   # Result from cache (no DB lookup)
[RETRIEVAL:CACHE_MISS]  # Cache miss, proceeding with Milvus
[RETRIEVAL:DENSE]       # Dense vector search results
[RETRIEVAL:EMPTY]       # No results from Milvus
[RETRIEVAL:FUSED]       # BM25 + dense fusion complete
[RETRIEVAL:RESULT]      # Final reranked results
```

#### Milvus Logs
```
[MILVUS:PREWARM:START]     # Startup initialization
[MILVUS:PREWARM:SUCCESS]   # Collection loaded at startup
[MILVUS:PREWARM:FAILED]    # Startup load failed (non-critical)
[MILVUS:LOAD:START]        # Load attempt
[MILVUS:LOAD:SUCCESS]      # Load succeeded
[MILVUS:LOAD:RETRY]        # Retry recovery
[MILVUS:LOAD:FAILED]       # All retries exhausted
[MILVUS:DEGRADED]          # Circuit breaker activated
[MILVUS:SEARCH]            # Search executed
[MILVUS:SEARCH:ERROR]      # Search failed
[MILVUS:SEARCH:RECOVERED]  # Search retry succeeded
```

---

## Performance Tuning

### Milvus Performance
```python
# In app/core/config.py
milvus_hnsw_m = 16              # Increase for better recall (slower insert)
milvus_hnsw_ef_construction = 200  # Increase for better index quality
milvus_search_ef = 100          # Increase for better recall (slower search)
```

**Trade-offs:**
- Higher M/efConstruction = better vector search accuracy, slower indexing
- Higher search_ef = more thorough search, longer query time
- Lower = faster but less accurate

### Retrieval Performance
```python
# In app/core/config.py
retrieval_candidate_k = 10      # Top-K vectors before reranking
retrieval_top_k = 3             # Final chunks returned
```

**Strategy:**
- Increase candidate_k for better recall
- Decrease for faster retrieval
- BM25 reranking happens on candidate_k, not top_k

---

## Common Issues & Solutions

### Issue: "column teams.manager_id does not exist"

**Diagnosis:**
```bash
# Check if column exists
docker exec postgres-1 psql -U postgres -d project -c "\d teams"
```

**Solution:**
```bash
# Rerun migrations
python migrate.py

# Or manually add if missing
docker exec postgres-1 psql -U postgres -d project -c "
ALTER TABLE teams ADD COLUMN manager_id INTEGER;
UPDATE teams SET manager_id = 1 WHERE manager_id IS NULL;
ALTER TABLE teams ALTER COLUMN manager_id SET NOT NULL;
ALTER TABLE teams ADD FOREIGN KEY (manager_id) REFERENCES users(id);
"
```

---

### Issue: "collection rag_chunks_384 wait_for_loading_collection timeout: 60s"

**Diagnosis:**
```bash
# Check Milvus memory usage
docker stats milvus-standalone

# Check if collection exists
docker exec milvus-standalone bash -c "
python -c \"
from pymilvus import connections, utility
connections.connect(host='localhost', port=19530)
print(utility.list_collections())
\"
"

# Check load state
docker exec milvus-standalone bash -c "
python -c \"
from pymilvus import connections, utility
connections.connect(host='localhost', port=19530)
print(utility.load_state('rag_chunks_384'))
\"
"
```

**Solutions:**

1. **Restart Milvus:**
```bash
docker restart milvus-standalone
# Wait 30s, then restart API
docker restart api-1
```

2. **If still failing, recreate collection:**
```bash
docker exec milvus-standalone bash -c "
python -c \"
from pymilvus import connections, utility
connections.connect(host='localhost', port=19530)
if utility.has_collection('rag_chunks_384'):
    utility.drop_collection('rag_chunks_384')
\"
"

# Restart API — new collection will be created on next ingest
docker restart api-1
```

3. **Increase timeouts if you have a large collection:**
```python
# In app/rag/vector_store.py, _try_load()
col.load(timeout=180)  # 3 minutes instead of 90s
```

4. **Increase Milvus memory:**
```yaml
# docker-compose.yml, milvus-standalone section
environment:
  - COMMON_MEMORYLIMIT=32GB  # Increase if available
```

---

### Issue: "Document stuck in 'processing' state"

**Diagnosis:**
```bash
# Check document status in database
docker exec postgres-1 psql -U postgres -d project -c "
SELECT id, filename, status, metadata_json FROM documents ORDER BY id DESC LIMIT 5;
"

# Check Celery task logs
docker logs celery_worker-1 -f --tail 100
```

**Solution:**
```bash
# Check if Celery worker is running
docker ps | grep celery

# Restart worker if stuck
docker restart celery_worker-1

# Manually mark as failed if irrecoverable
docker exec postgres-1 psql -U postgres -d project -c "
UPDATE documents SET status = 'failed' WHERE id = 282;
"
```

---

### Issue: "Retrieval returns no results despite successful ingestion"

**Diagnosis:**
```bash
# 1. Check if chunks were persisted
docker exec postgres-1 psql -U postgres -d project -c "
SELECT COUNT(*) FROM document_chunks WHERE document_id = 282;
"

# 2. Check if vectors are in Milvus
docker exec milvus-standalone bash -c "
python -c \"
from pymilvus import connections, Collection
connections.connect(host='localhost', port=19530)
col = Collection('rag_chunks_384')
print(f'Milvus collection count: {col.num_entities}')
\"
"

# 3. Check retrieval logs
docker logs api-1 | grep RETRIEVAL
```

**Solutions:**

1. **Verify query embedding is generated:**
```bash
# Check if query_embedding is present in logs
docker logs api-1 | grep "QUERY_ENHANCE"
```

2. **Check RBAC filter (role-based access):**
```bash
# Verify user role is "admin" or higher
docker exec postgres-1 psql -U postgres -d project -c "
SELECT id, email, role FROM users WHERE id = 5;
"
```

3. **Check document is not restricted:**
```bash
# Verify allowed_roles includes user's role
docker exec postgres-1 psql -U postgres -d project -c "
SELECT id, filename, allowed_roles FROM documents WHERE id = 282;
"
```

4. **Manually test Milvus search:**
```bash
docker exec milvus-standalone bash -c "
python -c \"
from pymilvus import connections, Collection
connections.connect(host='localhost', port=19530)
col = Collection('rag_chunks_384')
col.load()
# Simple search with no filter
results = col.search(
    data=[[[0.1]*384]],  # Dummy vector
    anns_field='embedding',
    param={'metric_type': 'COSINE', 'params': {'ef': 100}},
    limit=5,
)
print(f'Test search returned {len(results[0])} results')
\"
"
```

---

## Monitoring & Alerts

### Health Check Endpoint
```bash
# Basic health
curl http://localhost:8000/health
# Returns: {"status": "ok"}

# Deep health check
curl http://localhost:8000/health/deep
# Returns:
# {
#   "status": "ok" | "degraded",
#   "checks": {
#     "postgres": true|false,
#     "redis": true|false,
#     "minio": true|false,
#     "milvus": true|false
#   }
# }
```

### Prometheus Metrics (Optional)
```bash
# Add to docker-compose.yml if metrics are needed
curl http://localhost:8000/metrics
```

### Log Monitoring
```bash
# Tail all errors
docker logs api-1 -f | grep ERROR

# Tail specific component
docker logs api-1 -f | grep MILVUS
docker logs api-1 -f | grep INGEST
docker logs api-1 -f | grep RETRIEVAL
```

---

## Deployment Checklist

- [ ] Database schema validated (teams.manager_id exists)
- [ ] All migrations applied (`python migrate.py`)
- [ ] Milvus collection exists and loads successfully
- [ ] Test ingestion completes within 30 seconds
- [ ] Test retrieval returns results for uploaded documents
- [ ] Frontend status updates reflect actual ingestion progress
- [ ] Error messages are descriptive (not generic 500 errors)
- [ ] Logs show structured timestamps and request IDs
- [ ] Health check passes for all services
- [ ] Rate limiting is configured appropriately
- [ ] CORS is set for frontend origin
- [ ] LLM API keys are configured (NVIDIA, OpenAI, etc.)

