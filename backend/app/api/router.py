from fastapi import APIRouter
from app.api.v1 import health, chat, ingestion

api_router = APIRouter()
api_router.include_router(health.router, prefix="/v1", tags=["health"])
api_router.include_router(chat.router, prefix="/v1/chat", tags=["chat"])
api_router.include_router(ingestion.router, prefix="/v1/vectors", tags=["vectors"])
