import logging
from uuid import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas import ChatRequest, ChatResponse, SourceInfo
from app.repositories.chat_repository import ChatRepository

logger = logging.getLogger(__name__)


class ChatService:
    def __init__(self, db: AsyncSession):
        self.repo = ChatRepository(db)

    async def process_message(self, req: ChatRequest) -> ChatResponse:
        # Get or create session
        if req.session_id:
            session = await self.repo.get_session(req.session_id)
        else:
            session = await self.repo.create_session(title=req.message[:50])

        # Store user message
        user_msg = await self.repo.add_message(
            session_id=session.id, role="user", content=req.message
        )

        # TODO: Integrate RAG pipeline here
        # 1. Embed query with BGE-M3
        # 2. Search Pinecone
        # 3. Build prompt with context
        # 4. Call GPT-4o
        # For now, return placeholder
        assistant_content = f"[RAG pipeline pending] Received: {req.message}"
        sources: list[SourceInfo] = []

        assistant_msg = await self.repo.add_message(
            session_id=session.id,
            role="assistant",
            content=assistant_content,
            sources=[s.model_dump() for s in sources],
        )

        return ChatResponse(
            session_id=session.id,
            message_id=assistant_msg.id,
            content=assistant_content,
            sources=sources,
        )

    async def get_sessions(self, user_id: UUID):
        return await self.repo.list_sessions(user_id)

    async def get_messages(self, session_id: UUID):
        return await self.repo.list_messages(session_id)
