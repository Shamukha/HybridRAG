"""Unit tests for application configuration."""
import os
import pytest

os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-for-unit-tests-only")

from app.core.config import Settings, get_settings


class TestSettings:
    def test_default_app_name(self):
        s = Settings()
        assert s.app_name == "Enterprise Multimodal RAG"

    def test_default_api_prefix(self):
        s = Settings()
        assert s.api_prefix == "/api/v1"

    def test_default_jwt_algorithm(self):
        s = Settings()
        assert s.jwt_algorithm == "HS256"

    def test_default_chunk_size(self):
        s = Settings()
        assert s.chunk_size == 512

    def test_default_chunk_overlap_positive(self):
        s = Settings()
        assert s.chunk_overlap > 0

    def test_default_retrieval_top_k(self):
        s = Settings()
        assert s.retrieval_top_k > 0

    def test_default_roles_include_admin(self):
        s = Settings()
        assert "admin" in s.default_allowed_roles

    def test_default_milvus_dim(self):
        s = Settings()
        assert s.milvus_dim == 384

    def test_env_override_jwt_secret(self):
        os.environ["JWT_SECRET_KEY"] = "custom-secret-for-test"
        s = Settings()
        assert s.jwt_secret_key == "custom-secret-for-test"

    def test_env_override_chunk_size(self):
        os.environ["CHUNK_SIZE"] = "256"
        s = Settings()
        assert s.chunk_size == 256
        del os.environ["CHUNK_SIZE"]

    def test_get_settings_returns_settings_instance(self):
        settings = get_settings()
        assert isinstance(settings, Settings)

    def test_semantic_cache_threshold_range(self):
        s = Settings()
        assert 0.0 < s.semantic_cache_threshold <= 1.0

    def test_semantic_merge_threshold_range(self):
        s = Settings()
        assert 0.0 < s.semantic_merge_threshold <= 1.0
