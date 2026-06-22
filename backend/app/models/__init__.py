"""
AgriBangladesh AI — Complete Database Schema
=============================================

Entity Relationship Overview:
─────────────────────────────
Users ──1:N──► ChatSessions ──1:N──► Messages
Users ──1:N──► Feedback ◄──N:1── Messages
Sources ──1:N──► Documents ──1:N──► DocumentChunks (stores Pinecone vector_id)
Crops ──1:N──► Diseases
Crops ──1:N──► Pests

Design Decisions:
- UUIDs for all PKs (distributed-friendly, no sequence contention on Neon)
- TIMESTAMPTZ for all timestamps (timezone-aware)
- JSONB for flexible metadata fields
- Soft references to Pinecone via vector_id on DocumentChunks
- Composite indexes optimized for common query patterns
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Float,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


# ─────────────────────────────────────────────
# 1. Users
# ─────────────────────────────────────────────
class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        Index("idx_users_district", "district"),
        Index("idx_users_created", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    phone: Mapped[str | None] = mapped_column(String(15), unique=True)
    email: Mapped[str | None] = mapped_column(String(255), unique=True)
    name: Mapped[str | None] = mapped_column(String(100))
    language_pref: Mapped[str] = mapped_column(String(5), default="bn")
    district: Mapped[str | None] = mapped_column(String(50))
    role: Mapped[str] = mapped_column(String(20), default="farmer")  # farmer, admin, researcher
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    metadata_: Mapped[dict | None] = mapped_column("metadata", JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    sessions: Mapped[list["ChatSession"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    feedback: Mapped[list["Feedback"]] = relationship(back_populates="user", cascade="all, delete-orphan")


# ─────────────────────────────────────────────
# 2. ChatSessions
# ─────────────────────────────────────────────
class ChatSession(Base):
    __tablename__ = "chat_sessions"
    __table_args__ = (
        Index("idx_sessions_user_updated", "user_id", "updated_at"),
        Index("idx_sessions_active", "is_active", "updated_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    title: Mapped[str | None] = mapped_column(String(200))
    language: Mapped[str] = mapped_column(String(5), default="bn")
    topic: Mapped[str | None] = mapped_column(String(100))  # e.g., rice_cultivation, pest_control
    message_count: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    user: Mapped["User"] = relationship(back_populates="sessions")
    messages: Mapped[list["Message"]] = relationship(back_populates="session", cascade="all, delete-orphan", order_by="Message.created_at")


# ─────────────────────────────────────────────
# 3. Messages
# ─────────────────────────────────────────────
class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (
        CheckConstraint("role IN ('user', 'assistant', 'system')", name="ck_message_role"),
        Index("idx_messages_session_time", "session_id", "created_at"),
        Index("idx_messages_role", "session_id", "role"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    session_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("chat_sessions.id", ondelete="CASCADE"))
    role: Mapped[str] = mapped_column(String(10))
    content: Mapped[str] = mapped_column(Text)
    # Which chunks were used to generate this response
    retrieved_chunk_ids: Mapped[list | None] = mapped_column(JSONB, default=list)  # list of DocumentChunk UUIDs
    tokens_input: Mapped[int | None] = mapped_column(Integer)
    tokens_output: Mapped[int | None] = mapped_column(Integer)
    latency_ms: Mapped[int | None] = mapped_column(Integer)  # response generation time
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), default=datetime.utcnow)

    # Relationships
    session: Mapped["ChatSession"] = relationship(back_populates="messages")
    feedback: Mapped[list["Feedback"]] = relationship(back_populates="message", cascade="all, delete-orphan")


# ─────────────────────────────────────────────
# 4. Sources (institutional data providers)
# ─────────────────────────────────────────────
class Source(Base):
    __tablename__ = "sources"
    __table_args__ = (UniqueConstraint("slug", name="uq_source_slug"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(100))  # e.g., "Bangladesh Rice Research Institute"
    slug: Mapped[str] = mapped_column(String(50))    # e.g., "brri"
    base_url: Mapped[str | None] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    scrape_config: Mapped[dict | None] = mapped_column(JSONB, default=dict)  # scraping rules
    last_scraped_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True))
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), default=datetime.utcnow)

    # Relationships
    documents: Mapped[list["Document"]] = relationship(back_populates="source", cascade="all, delete-orphan")


# ─────────────────────────────────────────────
# 5. Documents
# ─────────────────────────────────────────────
class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint("source_type IN ('pdf', 'web', 'manual')", name="ck_doc_source_type"),
        CheckConstraint("status IN ('pending', 'processing', 'completed', 'failed')", name="ck_doc_status"),
        Index("idx_documents_status", "status"),
        Index("idx_documents_source_id", "source_id"),
        Index("idx_documents_language", "language"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("sources.id", ondelete="SET NULL"))
    title: Mapped[str | None] = mapped_column(String(500))
    source_url: Mapped[str | None] = mapped_column(Text)
    source_type: Mapped[str] = mapped_column(String(20))
    language: Mapped[str] = mapped_column(String(5), default="bn")
    file_path: Mapped[str | None] = mapped_column(Text)  # S3/R2 path
    file_hash: Mapped[str | None] = mapped_column(String(64))  # SHA-256 for dedup
    status: Mapped[str] = mapped_column(String(20), default="pending")
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    total_tokens: Mapped[int | None] = mapped_column(Integer)
    metadata_: Mapped[dict | None] = mapped_column("metadata", JSONB, default=dict)
    error_message: Mapped[str | None] = mapped_column(Text)
    processed_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True))
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), default=datetime.utcnow)

    # Relationships
    source: Mapped["Source | None"] = relationship(back_populates="documents")
    chunks: Mapped[list["DocumentChunk"]] = relationship(back_populates="document", cascade="all, delete-orphan")


# ─────────────────────────────────────────────
# 6. DocumentChunks (bridge to Pinecone)
# ─────────────────────────────────────────────
class DocumentChunk(Base):
    """
    Each chunk stores its Pinecone vector_id for bidirectional lookup:
    - Forward: chunk → Pinecone (for deletion/updates)
    - Reverse: Pinecone result → chunk → document → source (for citations)
    """
    __tablename__ = "document_chunks"
    __table_args__ = (
        UniqueConstraint("vector_id", name="uq_chunk_vector_id"),
        Index("idx_chunks_document", "document_id", "chunk_index"),
        Index("idx_chunks_vector_id", "vector_id"),
        Index("idx_chunks_namespace", "pinecone_namespace"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))

    # Pinecone reference
    vector_id: Mapped[str] = mapped_column(String(200), nullable=False)  # Pinecone vector ID
    pinecone_namespace: Mapped[str] = mapped_column(String(50), default="general")

    # Chunk content
    chunk_index: Mapped[int] = mapped_column(Integer)  # order within document
    content: Mapped[str] = mapped_column(Text)  # actual text for retrieval display
    token_count: Mapped[int] = mapped_column(Integer)
    language: Mapped[str] = mapped_column(String(5), default="bn")

    # Metadata for filtering
    topic: Mapped[str | None] = mapped_column(String(100))
    metadata_: Mapped[dict | None] = mapped_column("metadata", JSONB, default=dict)

    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), default=datetime.utcnow)

    # Relationships
    document: Mapped["Document"] = relationship(back_populates="chunks")


# ─────────────────────────────────────────────
# 7. Crops
# ─────────────────────────────────────────────
class Crop(Base):
    __tablename__ = "crops"
    __table_args__ = (
        UniqueConstraint("slug", name="uq_crop_slug"),
        Index("idx_crops_category", "category"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name_en: Mapped[str] = mapped_column(String(100))
    name_bn: Mapped[str] = mapped_column(String(100))
    slug: Mapped[str] = mapped_column(String(100))
    category: Mapped[str] = mapped_column(String(50))  # cereal, vegetable, fruit, spice, fiber
    growing_season: Mapped[str | None] = mapped_column(String(50))  # kharif, rabi, year-round
    description_en: Mapped[str | None] = mapped_column(Text)
    description_bn: Mapped[str | None] = mapped_column(Text)
    metadata_: Mapped[dict | None] = mapped_column("metadata", JSONB, default=dict)  # yield, water needs, etc.
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), default=datetime.utcnow)

    # Relationships
    diseases: Mapped[list["Disease"]] = relationship(back_populates="crop", cascade="all, delete-orphan")
    pests: Mapped[list["Pest"]] = relationship(back_populates="crop", cascade="all, delete-orphan")


# ─────────────────────────────────────────────
# 8. Diseases
# ─────────────────────────────────────────────
class Disease(Base):
    __tablename__ = "diseases"
    __table_args__ = (
        Index("idx_diseases_crop", "crop_id"),
        Index("idx_diseases_severity", "severity"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    crop_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("crops.id", ondelete="CASCADE"))
    name_en: Mapped[str] = mapped_column(String(200))
    name_bn: Mapped[str] = mapped_column(String(200))
    pathogen_type: Mapped[str | None] = mapped_column(String(50))  # fungal, bacterial, viral
    symptoms_en: Mapped[str | None] = mapped_column(Text)
    symptoms_bn: Mapped[str | None] = mapped_column(Text)
    treatment_en: Mapped[str | None] = mapped_column(Text)
    treatment_bn: Mapped[str | None] = mapped_column(Text)
    prevention_en: Mapped[str | None] = mapped_column(Text)
    prevention_bn: Mapped[str | None] = mapped_column(Text)
    severity: Mapped[str] = mapped_column(String(20), default="medium")  # low, medium, high, critical
    image_urls: Mapped[list | None] = mapped_column(JSONB, default=list)
    metadata_: Mapped[dict | None] = mapped_column("metadata", JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), default=datetime.utcnow)

    # Relationships
    crop: Mapped["Crop"] = relationship(back_populates="diseases")


# ─────────────────────────────────────────────
# 9. Pests
# ─────────────────────────────────────────────
class Pest(Base):
    __tablename__ = "pests"
    __table_args__ = (
        Index("idx_pests_crop", "crop_id"),
        Index("idx_pests_type", "pest_type"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    crop_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("crops.id", ondelete="CASCADE"))
    name_en: Mapped[str] = mapped_column(String(200))
    name_bn: Mapped[str] = mapped_column(String(200))
    pest_type: Mapped[str | None] = mapped_column(String(50))  # insect, rodent, nematode, mite
    scientific_name: Mapped[str | None] = mapped_column(String(200))
    damage_symptoms_en: Mapped[str | None] = mapped_column(Text)
    damage_symptoms_bn: Mapped[str | None] = mapped_column(Text)
    control_measures_en: Mapped[str | None] = mapped_column(Text)
    control_measures_bn: Mapped[str | None] = mapped_column(Text)
    active_season: Mapped[str | None] = mapped_column(String(100))
    severity: Mapped[str] = mapped_column(String(20), default="medium")
    image_urls: Mapped[list | None] = mapped_column(JSONB, default=list)
    metadata_: Mapped[dict | None] = mapped_column("metadata", JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), default=datetime.utcnow)

    # Relationships
    crop: Mapped["Crop"] = relationship(back_populates="pests")


# ─────────────────────────────────────────────
# 10. Feedback
# ─────────────────────────────────────────────
class Feedback(Base):
    __tablename__ = "feedback"
    __table_args__ = (
        CheckConstraint("rating BETWEEN 1 AND 5", name="ck_rating_range"),
        Index("idx_feedback_message", "message_id"),
        Index("idx_feedback_user", "user_id"),
        Index("idx_feedback_rating", "rating"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    message_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("messages.id", ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    rating: Mapped[int] = mapped_column(SmallInteger)
    is_helpful: Mapped[bool | None] = mapped_column(Boolean)
    comment: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), default=datetime.utcnow)

    # Relationships
    message: Mapped["Message"] = relationship(back_populates="feedback")
    user: Mapped["User"] = relationship(back_populates="feedback")
