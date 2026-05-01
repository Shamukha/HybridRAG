from functools import lru_cache
from typing import List

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Enterprise Multimodal RAG"
    api_prefix: str = "/api/v1"
    debug: bool = Field(default=False, alias="APP_DEBUG")

    # NVIDIA LLM
    nvidia_api_key: str | None = Field(default=None, alias="NVIDIA_API_KEY")
    nvidia_model: str = Field(default="meta/llama-3.1-8b-instruct", alias="NVIDIA_MODEL")

    # Databricks LLM
    databricks_token: str | None = Field(default=None, alias="DATABRICKS_TOKEN")
    databricks_url: str | None = Field(default=None, alias="DATABRICKS_URL")
    databricks_model: str | None = Field(default=None, alias="DATABRICKS_MODEL")

    # Google OAuth
    google_client_id: str | None = Field(default=None, alias="GOOGLE_CLIENT_ID")
    google_client_secret: str | None = Field(default=None, alias="GOOGLE_CLIENT_SECRET")
    google_redirect_uri: str | None = Field(default=None, alias="GOOGLE_REDIRECT_URI")

    # Database
    database_url: str = Field(
        default="postgresql+asyncpg://rag:rag@localhost:5432/ragdb", alias="DATABASE_URL"
    )

    # Milvus vector DB
    milvus_host: str = Field(default="localhost", alias="MILVUS_HOST")
    milvus_port: int = Field(default=19530, alias="MILVUS_PORT")
    milvus_collection: str = Field(default="rag_chunks_384", alias="MILVUS_COLLECTION")
    milvus_dim: int = Field(default=384, alias="MILVUS_DIM")

    # MinIO
    minio_endpoint: str = Field(default="localhost:9000", alias="MINIO_ENDPOINT")
    minio_access_key: str = Field(default="minioadmin", alias="MINIO_ACCESS_KEY")
    minio_secret_key: str = Field(default="minioadmin", alias="MINIO_SECRET_KEY")
    minio_bucket: str = Field(default="rag-docs", alias="MINIO_BUCKET")
    minio_secure: bool = Field(default=False, alias="MINIO_SECURE")

    # Redis
    redis_url: str = Field(default="redis://localhost:6379/0", alias="REDIS_URL")

    # Celery
    celery_broker_url: str = Field(default="redis://localhost:6379/1", alias="CELERY_BROKER_URL")
    celery_result_backend: str = Field(default="redis://localhost:6379/2", alias="CELERY_RESULT_BACKEND")

    # JWT
    jwt_secret_key: str = Field(default="change-this-secret", alias="JWT_SECRET_KEY")
    jwt_algorithm: str = Field(default="HS256", alias="JWT_ALGORITHM")
    access_token_exp_minutes: int = Field(default=30, alias="ACCESS_TOKEN_EXP_MINUTES")
    refresh_token_exp_days: int = Field(default=7, alias="REFRESH_TOKEN_EXP_DAYS")

    # Embeddings + Reranking
    embedding_model: str = Field(default="sentence-transformers/all-MiniLM-L6-v2", alias="EMBEDDING_MODEL")
    # ms-marco-MiniLM-L6-v2 is ~4x faster than bge-reranker-large with comparable top-5 quality
    reranker_model: str = Field(default="cross-encoder/ms-marco-MiniLM-L6-v2", alias="RERANKER_MODEL")
    embed_batch_size: int = Field(default=64, alias="EMBED_BATCH_SIZE")
    embed_cache_ttl: int = Field(default=600, alias="EMBED_CACHE_TTL")

    # Chunking — 512–2 k token range; overlap ~15 %
    chunk_size: int = Field(default=512, alias="CHUNK_SIZE")
    chunk_overlap: int = Field(default=80, alias="CHUNK_OVERLAP")
    semantic_merge_threshold: float = Field(default=0.82, alias="SEMANTIC_MERGE_THRESHOLD")
    # Minimum extractable-text length per PDF page before OCR is triggered
    pdf_ocr_threshold: int = Field(default=100, alias="PDF_OCR_THRESHOLD")

    # Retrieval
    retrieval_candidate_k: int = Field(default=30, alias="RETRIEVAL_CANDIDATE_K")
    retrieval_top_k: int = Field(default=8, alias="RETRIEVAL_TOP_K")
    retrieval_keyword_k: int = Field(default=20, alias="RETRIEVAL_KEYWORD_K")
    context_token_budget: int = Field(default=5000, alias="CONTEXT_TOKEN_BUDGET")
    retrieval_cache_ttl: int = Field(default=1800, alias="RETRIEVAL_CACHE_TTL")

    # Milvus index / search tuning
    milvus_hnsw_m: int = Field(default=32, alias="MILVUS_HNSW_M")
    milvus_hnsw_ef_construction: int = Field(default=512, alias="MILVUS_HNSW_EF_CONSTRUCTION")
    milvus_search_ef: int = Field(default=256, alias="MILVUS_SEARCH_EF")

    # Semantic cache
    semantic_cache_threshold: float = Field(default=0.92, alias="SEMANTIC_CACHE_THRESHOLD")
    semantic_cache_ttl: int = Field(default=3600, alias="SEMANTIC_CACHE_TTL")

    # Rate limit
    rate_limit_per_minute: int = Field(default=60, alias="RATE_LIMIT_PER_MINUTE")

    admin_bootstrap_email: str | None = Field(default=None, alias="ADMIN_BOOTSTRAP_EMAIL")
    default_allowed_roles: List[str] = ["admin", "manager", "analyst", "viewer"]


@lru_cache
def get_settings() -> Settings:
    return Settings()
