"""initial schema - all 10 entities

Revision ID: 001_initial
Revises:
Create Date: 2024-01-01 00:00:00.000000
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID, JSONB, TIMESTAMP

revision: str = "001_initial"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Users
    op.create_table(
        "users",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("phone", sa.String(15), unique=True),
        sa.Column("email", sa.String(255), unique=True),
        sa.Column("name", sa.String(100)),
        sa.Column("language_pref", sa.String(5), server_default="bn"),
        sa.Column("district", sa.String(50)),
        sa.Column("role", sa.String(20), server_default="farmer"),
        sa.Column("is_active", sa.Boolean, server_default="true"),
        sa.Column("metadata", JSONB, server_default="{}"),
        sa.Column("created_at", TIMESTAMP(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", TIMESTAMP(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("idx_users_district", "users", ["district"])
    op.create_index("idx_users_created", "users", ["created_at"])

    # 2. Sources
    op.create_table(
        "sources",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("slug", sa.String(50), nullable=False),
        sa.Column("base_url", sa.Text),
        sa.Column("description", sa.Text),
        sa.Column("is_active", sa.Boolean, server_default="true"),
        sa.Column("scrape_config", JSONB, server_default="{}"),
        sa.Column("last_scraped_at", TIMESTAMP(timezone=True)),
        sa.Column("created_at", TIMESTAMP(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("slug", name="uq_source_slug"),
    )

    # 3. Chat Sessions
    op.create_table(
        "chat_sessions",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("title", sa.String(200)),
        sa.Column("language", sa.String(5), server_default="bn"),
        sa.Column("topic", sa.String(100)),
        sa.Column("message_count", sa.Integer, server_default="0"),
        sa.Column("is_active", sa.Boolean, server_default="true"),
        sa.Column("created_at", TIMESTAMP(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", TIMESTAMP(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("idx_sessions_user_updated", "chat_sessions", ["user_id", "updated_at"])
    op.create_index("idx_sessions_active", "chat_sessions", ["is_active", "updated_at"])

    # 4. Messages
    op.create_table(
        "messages",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("session_id", UUID(as_uuid=True), sa.ForeignKey("chat_sessions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("role", sa.String(10), nullable=False),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("retrieved_chunk_ids", JSONB, server_default="[]"),
        sa.Column("tokens_input", sa.Integer),
        sa.Column("tokens_output", sa.Integer),
        sa.Column("latency_ms", sa.Integer),
        sa.Column("created_at", TIMESTAMP(timezone=True), server_default=sa.func.now()),
        sa.CheckConstraint("role IN ('user', 'assistant', 'system')", name="ck_message_role"),
    )
    op.create_index("idx_messages_session_time", "messages", ["session_id", "created_at"])
    op.create_index("idx_messages_role", "messages", ["session_id", "role"])

    # 5. Documents
    op.create_table(
        "documents",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("source_id", UUID(as_uuid=True), sa.ForeignKey("sources.id", ondelete="SET NULL")),
        sa.Column("title", sa.String(500)),
        sa.Column("source_url", sa.Text),
        sa.Column("source_type", sa.String(20), nullable=False),
        sa.Column("language", sa.String(5), server_default="bn"),
        sa.Column("file_path", sa.Text),
        sa.Column("file_hash", sa.String(64)),
        sa.Column("status", sa.String(20), server_default="pending"),
        sa.Column("chunk_count", sa.Integer, server_default="0"),
        sa.Column("total_tokens", sa.Integer),
        sa.Column("metadata", JSONB, server_default="{}"),
        sa.Column("error_message", sa.Text),
        sa.Column("processed_at", TIMESTAMP(timezone=True)),
        sa.Column("created_at", TIMESTAMP(timezone=True), server_default=sa.func.now()),
        sa.CheckConstraint("source_type IN ('pdf', 'web', 'manual')", name="ck_doc_source_type"),
        sa.CheckConstraint("status IN ('pending', 'processing', 'completed', 'failed')", name="ck_doc_status"),
    )
    op.create_index("idx_documents_status", "documents", ["status"])
    op.create_index("idx_documents_source_id", "documents", ["source_id"])
    op.create_index("idx_documents_language", "documents", ["language"])

    # 6. Document Chunks (Pinecone bridge)
    op.create_table(
        "document_chunks",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("document_id", UUID(as_uuid=True), sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("vector_id", sa.String(200), nullable=False),
        sa.Column("pinecone_namespace", sa.String(50), server_default="general"),
        sa.Column("chunk_index", sa.Integer, nullable=False),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("token_count", sa.Integer, nullable=False),
        sa.Column("language", sa.String(5), server_default="bn"),
        sa.Column("topic", sa.String(100)),
        sa.Column("metadata", JSONB, server_default="{}"),
        sa.Column("created_at", TIMESTAMP(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("vector_id", name="uq_chunk_vector_id"),
    )
    op.create_index("idx_chunks_document", "document_chunks", ["document_id", "chunk_index"])
    op.create_index("idx_chunks_vector_id", "document_chunks", ["vector_id"])
    op.create_index("idx_chunks_namespace", "document_chunks", ["pinecone_namespace"])

    # 7. Crops
    op.create_table(
        "crops",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("name_en", sa.String(100), nullable=False),
        sa.Column("name_bn", sa.String(100), nullable=False),
        sa.Column("slug", sa.String(100), nullable=False),
        sa.Column("category", sa.String(50), nullable=False),
        sa.Column("growing_season", sa.String(50)),
        sa.Column("description_en", sa.Text),
        sa.Column("description_bn", sa.Text),
        sa.Column("metadata", JSONB, server_default="{}"),
        sa.Column("is_active", sa.Boolean, server_default="true"),
        sa.Column("created_at", TIMESTAMP(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("slug", name="uq_crop_slug"),
    )
    op.create_index("idx_crops_category", "crops", ["category"])

    # 8. Diseases
    op.create_table(
        "diseases",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("crop_id", UUID(as_uuid=True), sa.ForeignKey("crops.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name_en", sa.String(200), nullable=False),
        sa.Column("name_bn", sa.String(200), nullable=False),
        sa.Column("pathogen_type", sa.String(50)),
        sa.Column("symptoms_en", sa.Text),
        sa.Column("symptoms_bn", sa.Text),
        sa.Column("treatment_en", sa.Text),
        sa.Column("treatment_bn", sa.Text),
        sa.Column("prevention_en", sa.Text),
        sa.Column("prevention_bn", sa.Text),
        sa.Column("severity", sa.String(20), server_default="medium"),
        sa.Column("image_urls", JSONB, server_default="[]"),
        sa.Column("metadata", JSONB, server_default="{}"),
        sa.Column("created_at", TIMESTAMP(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("idx_diseases_crop", "diseases", ["crop_id"])
    op.create_index("idx_diseases_severity", "diseases", ["severity"])

    # 9. Pests
    op.create_table(
        "pests",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("crop_id", UUID(as_uuid=True), sa.ForeignKey("crops.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name_en", sa.String(200), nullable=False),
        sa.Column("name_bn", sa.String(200), nullable=False),
        sa.Column("pest_type", sa.String(50)),
        sa.Column("scientific_name", sa.String(200)),
        sa.Column("damage_symptoms_en", sa.Text),
        sa.Column("damage_symptoms_bn", sa.Text),
        sa.Column("control_measures_en", sa.Text),
        sa.Column("control_measures_bn", sa.Text),
        sa.Column("active_season", sa.String(100)),
        sa.Column("severity", sa.String(20), server_default="medium"),
        sa.Column("image_urls", JSONB, server_default="[]"),
        sa.Column("metadata", JSONB, server_default="{}"),
        sa.Column("created_at", TIMESTAMP(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("idx_pests_crop", "pests", ["crop_id"])
    op.create_index("idx_pests_type", "pests", ["pest_type"])

    # 10. Feedback
    op.create_table(
        "feedback",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("message_id", UUID(as_uuid=True), sa.ForeignKey("messages.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("rating", sa.SmallInteger, nullable=False),
        sa.Column("is_helpful", sa.Boolean),
        sa.Column("comment", sa.Text),
        sa.Column("created_at", TIMESTAMP(timezone=True), server_default=sa.func.now()),
        sa.CheckConstraint("rating BETWEEN 1 AND 5", name="ck_rating_range"),
    )
    op.create_index("idx_feedback_message", "feedback", ["message_id"])
    op.create_index("idx_feedback_user", "feedback", ["user_id"])
    op.create_index("idx_feedback_rating", "feedback", ["rating"])


def downgrade() -> None:
    op.drop_table("feedback")
    op.drop_table("pests")
    op.drop_table("diseases")
    op.drop_table("crops")
    op.drop_table("document_chunks")
    op.drop_table("documents")
    op.drop_table("messages")
    op.drop_table("chat_sessions")
    op.drop_table("sources")
    op.drop_table("users")
