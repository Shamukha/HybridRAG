from fastapi import APIRouter

from app.api.routes import admin, auth, chat, ingest

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(ingest.router)
api_router.include_router(chat.router)
api_router.include_router(admin.router)
