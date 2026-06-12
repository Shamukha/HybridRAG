"""Unit tests for security utilities — no external services required."""
import os
import time
from datetime import timedelta

import pytest

os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-for-unit-tests-only")


from app.core.security import (
    hash_password,
    verify_password,
    create_token,
    decode_token,
    create_access_token,
    create_refresh_token,
    token_digest,
    role_allows,
    ROLE_HIERARCHY,
)


class TestPasswordHashing:
    def test_hash_is_not_plaintext(self):
        hashed = hash_password("mysecretpassword")
        assert hashed != "mysecretpassword"

    def test_verify_correct_password(self):
        hashed = hash_password("correct-horse-battery-staple")
        assert verify_password("correct-horse-battery-staple", hashed) is True

    def test_reject_wrong_password(self):
        hashed = hash_password("correct-horse-battery-staple")
        assert verify_password("wrong-password", hashed) is False

    def test_same_password_produces_different_hashes(self):
        h1 = hash_password("password123")
        h2 = hash_password("password123")
        assert h1 != h2  # bcrypt/pbkdf2 salts are random

    def test_empty_password_hashes(self):
        hashed = hash_password("")
        assert verify_password("", hashed) is True


class TestJWTTokens:
    def test_create_and_decode_token(self):
        token = create_token(
            subject="user@example.com",
            role="analyst",
            token_type="access",
            expires_delta=timedelta(minutes=30),
        )
        payload = decode_token(token)
        assert payload["sub"] == "user@example.com"
        assert payload["role"] == "analyst"
        assert payload["type"] == "access"

    def test_token_contains_iat_and_exp(self):
        token = create_token(
            subject="user@example.com",
            role="admin",
            token_type="access",
            expires_delta=timedelta(minutes=10),
        )
        payload = decode_token(token)
        assert "iat" in payload
        assert "exp" in payload
        assert payload["exp"] > payload["iat"]

    def test_extra_claims_included(self):
        token = create_token(
            subject="user@example.com",
            role="manager",
            token_type="access",
            expires_delta=timedelta(minutes=30),
            extra={"org_id": 42},
        )
        payload = decode_token(token)
        assert payload["org_id"] == 42

    def test_create_access_token(self):
        token = create_access_token("user@example.com", "analyst")
        payload = decode_token(token)
        assert payload["type"] == "access"

    def test_create_refresh_token(self):
        token = create_refresh_token("user@example.com", "analyst")
        payload = decode_token(token)
        assert payload["type"] == "refresh"

    def test_expired_token_raises(self):
        import jwt
        token = create_token(
            subject="user@example.com",
            role="analyst",
            token_type="access",
            expires_delta=timedelta(seconds=-1),
        )
        with pytest.raises(jwt.ExpiredSignatureError):
            decode_token(token)

    def test_tampered_token_raises(self):
        import jwt
        token = create_access_token("user@example.com", "analyst")
        tampered = token[:-5] + "XXXXX"
        with pytest.raises(jwt.InvalidTokenError):
            decode_token(tampered)


class TestTokenDigest:
    def test_digest_is_hex_string(self):
        digest = token_digest("sometoken")
        assert len(digest) == 64  # SHA-256 hex
        assert all(c in "0123456789abcdef" for c in digest)

    def test_same_token_same_digest(self):
        assert token_digest("abc") == token_digest("abc")

    def test_different_tokens_different_digests(self):
        assert token_digest("token1") != token_digest("token2")


class TestRoleHierarchy:
    def test_admin_allows_all(self):
        for role in ["analyst", "manager", "admin"]:
            assert role_allows("admin", role) is True

    def test_analyst_cannot_do_manager(self):
        assert role_allows("analyst", "manager") is False

    def test_analyst_cannot_do_admin(self):
        assert role_allows("analyst", "admin") is False

    def test_manager_allows_analyst(self):
        assert role_allows("manager", "analyst") is True

    def test_manager_cannot_do_admin(self):
        assert role_allows("manager", "admin") is False

    def test_same_role_allows(self):
        for role in ["analyst", "manager", "admin"]:
            assert role_allows(role, role) is True

    def test_unknown_role_denied(self):
        assert role_allows("unknown_role", "analyst") is False

    def test_role_hierarchy_values(self):
        assert ROLE_HIERARCHY["analyst"] < ROLE_HIERARCHY["manager"]
        assert ROLE_HIERARCHY["manager"] < ROLE_HIERARCHY["admin"]
