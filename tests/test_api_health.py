"""
Integration smoke tests for the FastAPI app — no real databases needed.
Uses TestClient with mocked dependencies.
"""
import os
import pytest

os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-for-unit-tests-only")
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://rag:rag@localhost:5432/ragdb")

from unittest.mock import AsyncMock, MagicMock, patch
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client():
    """Create a test client with all external services mocked out."""
    with (
        patch("app.db.session.get_db", return_value=AsyncMock()),
        patch("app.services.cache_service.Cache.connect", new_callable=AsyncMock),
        patch("app.db.init_db.init_db", new_callable=AsyncMock),
        patch("app.services.health_service.check_db", new_callable=AsyncMock, return_value=True),
        patch("app.services.health_service.check_redis", new_callable=AsyncMock, return_value=True),
        patch("app.services.health_service.check_milvus", new_callable=AsyncMock, return_value=True),
        patch("app.services.health_service.check_minio", new_callable=AsyncMock, return_value=True),
    ):
        from app.main import app
        with TestClient(app, raise_server_exceptions=False) as c:
            yield c


class TestHealthEndpoint:
    def test_health_endpoint_exists(self, client):
        response = client.get("/health")
        assert response.status_code in (200, 503)

    def test_health_returns_json(self, client):
        response = client.get("/health")
        assert response.headers["content-type"].startswith("application/json")

    def test_docs_endpoint_accessible(self, client):
        response = client.get("/docs")
        assert response.status_code == 200

    def test_openapi_schema_accessible(self, client):
        response = client.get("/openapi.json")
        assert response.status_code == 200
        data = response.json()
        assert "openapi" in data
        assert "paths" in data


class TestAPIRoutes:
    def test_unprotected_path_returns_not_401(self, client):
        response = client.get("/health")
        assert response.status_code != 401

    def test_protected_route_requires_auth(self, client):
        response = client.get("/api/v1/admin/users")
        assert response.status_code in (401, 403, 422)

    def test_unknown_route_returns_404(self, client):
        response = client.get("/api/v1/nonexistent-route-xyz")
        assert response.status_code == 404
