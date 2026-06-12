import os
import pytest

# Set required env vars before any app imports so Settings loads without errors
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-for-unit-tests-only")
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://rag:rag@localhost:5432/ragdb")
os.environ.setdefault("MILVUS_HOST", "localhost")
os.environ.setdefault("EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
