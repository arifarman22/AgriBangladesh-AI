import uuid
from uuid import UUID
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ChatSession, Message


class ChatRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def create_session(self, title: str, user_id: UUID | None = None) -> ChatSession:
        session = ChatSession(id=uuid.uuid4(), title=title, user_id=user_id)
        self.db.add(session)
        await self.db.flush()
        return session

    async def get_session(self, session_id: UUID) -> ChatSession | None:
        return await self.db.get(ChatSession, session_id)

    async def list_sessions(self, user_id: UUID) -> list[ChatSession]:
        stmt = (
            select(ChatSession)
            .where(ChatSession.user_id == user_id)
            .order_by(ChatSession.updated_at.desc())
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def add_message(
        self,
        session_id: UUID,
        role: str,
        content: str,
        sources: list | None = None,
        tokens_used: int | None = None,
    ) -> Message:
        msg = Message(
            id=uuid.uuid4(),
            session_id=session_id,
            role=role,
            content=content,
            retrieved_chunk_ids=sources or [],
            tokens_output=tokens_used,
        )
        self.db.add(msg)
        await self.db.flush()
        return msg

    async def list_messages(self, session_id: UUID) -> list[Message]:
        stmt = (
            select(Message)
            .where(Message.session_id == session_id)
            .order_by(Message.created_at.asc())
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())
