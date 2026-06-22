from uuid import UUID
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.schemas import ChatRequest, ChatResponse, SessionOut, MessageOut
from app.services.chat_service import ChatService

router = APIRouter()


@router.post("/", response_model=ChatResponse)
async def send_message(req: ChatRequest, db: AsyncSession = Depends(get_db)):
    service = ChatService(db)
    return await service.process_message(req)


@router.get("/sessions/{user_id}", response_model=list[SessionOut])
async def list_sessions(user_id: UUID, db: AsyncSession = Depends(get_db)):
    service = ChatService(db)
    return await service.get_sessions(user_id)


@router.get("/messages/{session_id}", response_model=list[MessageOut])
async def get_messages(session_id: UUID, db: AsyncSession = Depends(get_db)):
    service = ChatService(db)
    return await service.get_messages(session_id)
