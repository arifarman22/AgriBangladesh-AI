# Database Schema — AgriBangladesh AI

## Entity Relationship Diagram

```
┌──────────┐       ┌──────────────┐       ┌──────────────┐
│  Users   │──1:N─►│ ChatSessions │──1:N─►│   Messages   │
│          │       │              │       │              │
│          │──1:N─►│   Feedback   │◄──N:1─│              │
└──────────┘       └──────────────┘       └──────────────┘

┌──────────┐       ┌──────────────┐       ┌────────────────┐
│ Sources  │──1:N─►│  Documents   │──1:N─►│ DocumentChunks │
│(BRRI,FAO)│       │              │       │ (vector_id →   │
└──────────┘       └──────────────┘       │  Pinecone)     │
                                          └────────────────┘

┌──────────┐       ┌──────────────┐
│  Crops   │──1:N─►│   Diseases   │
│          │       └──────────────┘
│          │──1:N─►┌──────────────┐
└──────────┘       │    Pests     │
                   └──────────────┘
```

## Indexing Strategy

| Table | Index | Type | Query Pattern |
|-------|-------|------|---------------|
| `users` | `idx_users_district` | B-Tree | Filter users by district for analytics |
| `chat_sessions` | `idx_sessions_user_updated` | Composite B-Tree | Fetch user's recent sessions (sorted) |
| `chat_sessions` | `idx_sessions_active` | Composite B-Tree | List active sessions for cleanup |
| `messages` | `idx_messages_session_time` | Composite B-Tree | Paginate messages in a session chronologically |
| `messages` | `idx_messages_role` | Composite B-Tree | Count assistant vs user messages per session |
| `documents` | `idx_documents_status` | B-Tree | Queue processing: find pending documents |
| `documents` | `idx_documents_source_id` | B-Tree | List all docs from a specific source |
| `document_chunks` | `idx_chunks_vector_id` | B-Tree (Unique) | Reverse lookup: Pinecone result → chunk metadata |
| `document_chunks` | `idx_chunks_document` | Composite B-Tree | Get all chunks of a document in order |
| `document_chunks` | `idx_chunks_namespace` | B-Tree | Filter chunks by Pinecone namespace |
| `diseases` | `idx_diseases_crop` | B-Tree | Get all diseases for a specific crop |
| `pests` | `idx_pests_crop` | B-Tree | Get all pests for a specific crop |
| `feedback` | `idx_feedback_rating` | B-Tree | Aggregate quality metrics |

## DocumentChunk ↔ Pinecone Design

```
┌─────────────────────┐         ┌──────────────────────┐
│   Neon PostgreSQL   │         │      Pinecone        │
│                     │         │                      │
│ document_chunks     │         │  Vector Store        │
│ ┌─────────────────┐ │  ref    │ ┌──────────────────┐ │
│ │ id: UUID        │ │◄───────►│ │ id: vector_id    │ │
│ │ vector_id ──────│─│─────────│─│ values: [1024d]  │ │
│ │ content: text   │ │         │ │ metadata: {...}  │ │
│ │ document_id ────│─│──┐      │ └──────────────────┘ │
│ └─────────────────┘ │  │      └──────────────────────┘
│                     │  │
│ documents           │  │
│ ┌─────────────────┐ │  │
│ │ id: UUID  ◄─────│─│──┘
│ │ source_id ──────│─│──┐
│ └─────────────────┘ │  │
│                     │  │
│ sources             │  │
│ ┌─────────────────┐ │  │
│ │ id: UUID  ◄─────│─│──┘
│ │ name: "BRRI"    │ │
│ └─────────────────┘ │
└─────────────────────┘
```

### Flow: RAG Query Result → Citation

1. User asks a question → embed → search Pinecone
2. Pinecone returns `vector_id` values
3. Query `document_chunks WHERE vector_id IN (...)` → get chunk content + document_id
4. Join `documents` → `sources` to build citation: "Source: BRRI, Title: Rice Blast Management"

### Flow: Document Deletion (cascade)

1. Delete document → triggers CASCADE to `document_chunks`
2. Application code collects `vector_id` list before delete
3. Batch delete from Pinecone using collected vector IDs

## Alembic Usage

```bash
# Generate migration from model changes
alembic revision --autogenerate -m "description"

# Apply all migrations
alembic upgrade head

# Rollback one step
alembic downgrade -1

# View current state
alembic current
```

## Neon-Specific Optimizations

- **Connection pooling**: Neon uses its own pooler; SQLAlchemy pool_size kept small (5) to avoid exhausting Neon's connection limit
- **Serverless scale-to-zero**: No persistent connections; `pool_pre_ping=True` handles cold starts
- **Branching**: Use `alembic upgrade head` on Neon branches for safe staging migrations
