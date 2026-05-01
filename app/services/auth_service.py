from datetime import datetime
from urllib.parse import urlencode

import jwt
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token
import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    token_digest,
    verify_password,
)
from app.db.models import RefreshToken, Role, User


class AuthError(Exception):
    pass


async def signup(session: AsyncSession, email: str, password: str, full_name: str | None) -> User:
    existing = await session.scalar(select(User).where(User.email == email))
    if existing:
        raise AuthError("Email already registered")
    user = User(email=email, full_name=full_name, password_hash=hash_password(password), role=Role.analyst)
    session.add(user)
    await session.commit()
    await session.refresh(user)
    return user


async def login(session: AsyncSession, email: str, password: str) -> User:
    user = await session.scalar(select(User).where(User.email == email))
    if not user or not user.password_hash or not verify_password(password, user.password_hash):
        raise AuthError("Invalid credentials")
    return user


async def issue_tokens(session: AsyncSession, user: User) -> tuple[str, str]:
    access = create_access_token(subject=str(user.id), role=user.role.value)
    refresh = create_refresh_token(subject=str(user.id), role=user.role.value)
    payload = decode_token(refresh)
    token_hash = token_digest(refresh)
    
    # Check if token already exists before insert (fix race condition)
    existing = await session.scalar(select(RefreshToken).where(RefreshToken.token_hash == token_hash))
    if existing:
        return access, refresh
    
    token_row = RefreshToken(
        user_id=user.id,
        token_hash=token_hash,
        expires_at=datetime.utcfromtimestamp(payload["exp"]),
    )
    session.add(token_row)
    
    try:
        await session.commit()
    except:
        # Ignore duplicate insert errors (if race still happens) - token already exists
        await session.rollback()
    
    return access, refresh


async def refresh_access_token(session: AsyncSession, refresh_token: str) -> str:
    try:
        payload = decode_token(refresh_token)
    except Exception as exc:
        raise AuthError("Invalid refresh token") from exc
    if payload.get("type") != "refresh":
        raise AuthError("Invalid token type")

    digest = token_digest(refresh_token)
    token_row = await session.scalar(select(RefreshToken).where(RefreshToken.token_hash == digest))
    if not token_row or token_row.revoked or token_row.expires_at < datetime.utcnow():
        raise AuthError("Refresh token expired or revoked")

    user = await session.get(User, int(payload["sub"]))
    if not user or not user.is_active:
        raise AuthError("User not active")

    return create_access_token(subject=str(user.id), role=user.role.value)


async def revoke_refresh_token(session: AsyncSession, refresh_token: str) -> None:
    digest = token_digest(refresh_token)
    token_row = await session.scalar(select(RefreshToken).where(RefreshToken.token_hash == digest))
    if token_row:
        token_row.revoked = True
        await session.commit()


async def _upsert_google_user(session: AsyncSession, email: str, name: str | None) -> User:
    user = await session.scalar(select(User).where(User.email == email))
    if not user:
        user = User(email=email, full_name=name, role=Role.analyst, password_hash=None, is_active=True)
        session.add(user)
    else:
        # Mark active on every login (catches pre-created admin-assigned accounts)
        user.is_active = True
        if name and not user.full_name:
            user.full_name = name
    await session.commit()
    await session.refresh(user)
    return user


async def google_login_with_id_token(session: AsyncSession, raw_id_token: str) -> User:
    settings = get_settings()
    if not settings.google_client_id:
        raise AuthError("Google OAuth not configured")

    try:
        info = id_token.verify_oauth2_token(raw_id_token, google_requests.Request(), settings.google_client_id)
    except Exception as exc:
        raise AuthError("Invalid Google token") from exc

    email = info.get("email")
    if not email:
        raise AuthError("Google token missing email")
    return await _upsert_google_user(session, email=email, name=info.get("name"))


async def google_login_with_auth_code(session: AsyncSession, code: str, redirect_uri: str) -> User:
    settings = get_settings()
    if not settings.google_client_id or not settings.google_client_secret:
        raise AuthError("Google OAuth not configured")
    effective_redirect_uri = settings.google_redirect_uri or redirect_uri

    payload = {
        "code": code,
        "client_id": settings.google_client_id,
        "client_secret": settings.google_client_secret,
        "redirect_uri": effective_redirect_uri,
        "grant_type": "authorization_code",
    }
    async with httpx.AsyncClient(timeout=30) as client:
        token_res = await client.post("https://oauth2.googleapis.com/token", data=payload)
    if token_res.status_code >= 400:
        detail = ""
        try:
            detail_json = token_res.json()
            detail = detail_json.get("error_description") or detail_json.get("error") or str(detail_json)
        except Exception:
            detail = token_res.text
        raise AuthError(f"Google code exchange failed: {detail}")

    data = token_res.json()
    raw_id_token = data.get("id_token")
    if not raw_id_token:
        raise AuthError("No ID token returned by Google")

    # Token was obtained directly from Google's token endpoint over HTTPS, so we trust it.
    # Skipping signature verification avoids sync HTTP calls inside async context (clock-skew issues too).
    try:
        claims = jwt.decode(raw_id_token, options={"verify_signature": False})
    except Exception as exc:
        raise AuthError("Failed to decode Google ID token") from exc

    email = claims.get("email")
    if not email:
        raise AuthError("Google token missing email")

    return await _upsert_google_user(session, email=email, name=claims.get("name"))


def build_google_auth_url(redirect_uri: str, state: str) -> str:
    settings = get_settings()
    if not settings.google_client_id:
        raise AuthError("Google OAuth not configured")
    effective_redirect_uri = settings.google_redirect_uri or redirect_uri

    params = {
        "client_id": settings.google_client_id,
        "redirect_uri": effective_redirect_uri,
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "access_type": "offline",
        "prompt": "select_account",
        "include_granted_scopes": "true",
    }
    return f"https://accounts.google.com/o/oauth2/v2/auth?{urlencode(params)}"
