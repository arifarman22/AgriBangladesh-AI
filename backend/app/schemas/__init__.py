from datetime import datetime
from uuid import UUID
from pydantic import BaseModel, Field


# --- Chat ---
class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    session_id: UUID | None = None


class SourceInfo(BaseModel):
    document_id: str
    source_org: str | None = None
    chunk_text: str | None = None


class ChatResponse(BaseModel):
    session_id: UUID
    message_id: UUID
    content: str
    sources: list[SourceInfo] = []


class MessageOut(BaseModel):
    id: UUID
    role: str
    content: str
    sources: list | None = []
    created_at: datetime

    class Config:
        from_attributes = True


class SessionOut(BaseModel):
    id: UUID
    title: str | None
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


# --- Document ---
class DocumentOut(BaseModel):
    id: UUID
    title: str | None
    source_type: str
    source_org: str | None
    status: str
    chunk_count: int
    created_at: datetime

    class Config:
        from_attributes = True


# --- Health ---
class HealthResponse(BaseModel):
    status: str = "healthy"
    version: str
    database: str = "connected"
