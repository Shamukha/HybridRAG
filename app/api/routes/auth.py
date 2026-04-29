import logging
import secrets

from fastapi import APIRouter, Depends, HTTPException

logger = logging.getLogger(__name__)
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.models import User
from app.db.session import get_db
from app.schemas.auth import (
    AuthTokens,
    GoogleIdTokenRequest,
    LoginRequest,
    RefreshRequest,
    SignupRequest,
    UserOut,
)
from app.services.auth_service import (
    AuthError,
    build_google_auth_url,
    google_login_with_auth_code,
    google_login_with_id_token,
    issue_tokens,
    login,
    refresh_access_token,
    revoke_refresh_token,
    signup,
)

router = APIRouter(prefix="/auth", tags=["auth"])


class GoogleURLResponse(BaseModel):
    url: str
    state: str


class GoogleCodeRequest(BaseModel):
    code: str
    redirect_uri: str


@router.post("/signup", response_model=UserOut)
async def signup_route(payload: SignupRequest, db: AsyncSession = Depends(get_db)):
    try:
        user = await signup(db, payload.email, payload.password, payload.full_name)
        return user
    except AuthError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/login", response_model=AuthTokens)
async def login_route(payload: LoginRequest, db: AsyncSession = Depends(get_db)):
    try:
        user = await login(db, payload.email, payload.password)
        access, refresh = await issue_tokens(db, user)
        return AuthTokens(access_token=access, refresh_token=refresh)
    except AuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc


@router.post("/refresh")
async def refresh_route(payload: RefreshRequest, db: AsyncSession = Depends(get_db)):
    try:
        access = await refresh_access_token(db, payload.refresh_token)
        return {"access_token": access, "token_type": "bearer"}
    except AuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc


@router.post("/logout")
async def logout_route(payload: RefreshRequest, db: AsyncSession = Depends(get_db)):
    await revoke_refresh_token(db, payload.refresh_token)
    return {"ok": True}


@router.post("/google/id-token", response_model=AuthTokens)
async def google_id_token_route(payload: GoogleIdTokenRequest, db: AsyncSession = Depends(get_db)):
    try:
        user = await google_login_with_id_token(db, payload.id_token)
        access, refresh = await issue_tokens(db, user)
        return AuthTokens(access_token=access, refresh_token=refresh)
    except AuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc


@router.post("/google/code", response_model=AuthTokens)
async def google_code_route(payload: GoogleCodeRequest, db: AsyncSession = Depends(get_db)):
    try:
        user = await google_login_with_auth_code(db, payload.code, payload.redirect_uri)
        access, refresh = await issue_tokens(db, user)
        return AuthTokens(access_token=access, refresh_token=refresh)
    except AuthError as exc:
        logger.error("google/code AuthError: %s", exc, exc_info=True)
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except Exception as exc:
        logger.error("google/code unexpected error: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail=f"Unexpected: {exc}") from exc


@router.get("/google/url", response_model=GoogleURLResponse)
async def google_url_route(redirect_uri: str):
    state = secrets.token_urlsafe(24)
    try:
        url = build_google_auth_url(redirect_uri=redirect_uri, state=state)
        return GoogleURLResponse(url=url, state=state)
    except AuthError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/me", response_model=UserOut)
async def me_route(user: User = Depends(get_current_user)):
    return user
