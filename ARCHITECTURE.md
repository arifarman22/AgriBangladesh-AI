# AgriBangladesh AI — System Architecture

## 1. High-Level Architecture

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                            CLIENT LAYER                                       │
│  ┌─────────────────────────────────────────────────────────────────────┐    │
│  │  Next.js 15 Frontend (Vercel)                                        │    │
│  │  - Chat UI (Bangla/English)                                          │    │
│  │  - Document Upload                                                   │    │
│  │  - Disease Detection (Image Upload)                                  │    │
│  │  - Admin Dashboard                                                   │    │
│  └──────────────────────────────┬──────────────────────────────────────┘    │
└─────────────────────────────────┼───────────────────────────────────────────┘
                                  │ HTTPS/WSS
                                  ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                          API GATEWAY / LOAD BALANCER                          │
│                          (AWS ALB or Render Proxy)                            │
└──────────────────────────────┬──────────────────────────────────────────────┘
                               │
          ┌────────────────────┼────────────────────┐
          ▼                    ▼                    ▼
┌──────────────────┐ ┌──────────────────┐ ┌──────────────────┐
│  Chat Service    │ │  Ingestion Svc   │ │  Disease Detect  │
│  (FastAPI)       │ │  (FastAPI)       │ │  (FastAPI)       │
│  - RAG pipeline  │ │  - PDF parse     │ │  - Image classify│
│  - LLM calls    │ │  - Web scrape    │ │  - CNN model     │
│  - Chat history  │ │  - Chunking      │ │                  │
└───────┬──────────┘ └───────┬──────────┘ └──────────────────┘
        │                    │
        ▼                    ▼
┌──────────────────────────────────────────────────────────────┐
│                      INTELLIGENCE LAYER                        │
│  ┌────────────────┐  ┌────────────────┐  ┌────────────────┐ │
│  │  Pinecone      │  │  GPT-4o        │  │  BGE-M3        │ │
│  │  Vector DB     │  │  (OpenAI API)  │  │  Embeddings    │ │
│  └────────────────┘  └────────────────┘  └────────────────┘ │
└──────────────────────────────────────────────────────────────┘
        │
        ▼
┌──────────────────────────────────────────────────────────────┐
│                      DATA LAYER                                │
│  ┌────────────────────────────────────────────────────────┐  │
│  │  Neon PostgreSQL (Serverless)                           │  │
│  │  - Users, Sessions, Chat History                        │  │
│  │  - Document Metadata, Ingestion Logs                    │  │
│  │  - Analytics, Feedback                                  │  │
│  └────────────────────────────────────────────────────────┘  │
│  ┌────────────────────────────────────────────────────────┐  │
│  │  Object Storage (S3 / Cloudflare R2)                    │  │
│  │  - Raw PDFs, Images, Scraped HTML                       │  │
│  └────────────────────────────────────────────────────────┘  │
└──────────────────────────────────────────────────────────────┘
```

---

## 2. Data Flow Pipeline

```
┌──────────────────────────────────────────────────────────────────────────┐
│                         INGESTION PIPELINE                                 │
│                                                                            │
│  [Source]           [Extract]         [Transform]        [Load]           │
│                                                                            │
│  FAO/BRRI/BARI ──► Web Scraper ──►┐                                      │
│  DAE/IRRI      ──► Web Scraper ──►├──► Text Chunker ──► BGE-M3 ──►      │
│  PDF Uploads   ──► PDF Parser  ──►│   (512 tokens,    Embeddings   │      │
│  Manual Docs   ──► Text Extract──►┘    50 overlap)       │               │
│                                                           ▼               │
│                                                    ┌─────────────┐       │
│                                                    │  Pinecone   │       │
│                                                    │  Upsert     │       │
│                                                    └─────────────┘       │
│                                                           │               │
│                                          Metadata ──►  Neon PostgreSQL    │
└──────────────────────────────────────────────────────────────────────────┘

┌──────────────────────────────────────────────────────────────────────────┐
│                         QUERY PIPELINE (RAG)                               │
│                                                                            │
│  User Query ──► Language Detect ──► BGE-M3 Embed ──► Pinecone Search     │
│       │                                                      │            │
│       │              ┌───────────────────────────────────────┘            │
│       │              ▼                                                     │
│       │         Top-K Chunks (k=5)                                        │
│       │              │                                                     │
│       ▼              ▼                                                     │
│  [Prompt Builder] ◄─── Context + Query + System Prompt                    │
│       │                                                                    │
│       ▼                                                                    │
│  GPT-4o ──► Response ──► Store in Chat History ──► Return to User         │
└──────────────────────────────────────────────────────────────────────────┘
```

---

## 3. RAG Architecture (Detailed)

### 3.1 Embedding Strategy

| Component | Choice | Rationale |
|-----------|--------|-----------|
| Model | BAAI/bge-m3 | Multilingual (Bangla+English), 1024-dim, dense+sparse |
| Chunking | RecursiveCharacterTextSplitter | 512 tokens, 50 overlap |
| Metadata | source, language, topic, date, chunk_index | Enables filtered search |

### 3.2 Retrieval Strategy

```
Query ──► Hybrid Search (Dense + Sparse via BGE-M3)
      ──► Metadata Filter (language, topic, source)
      ──► Top-K = 5 (re-rank if needed)
      ──► Context Window Assembly (max 4000 tokens)
```

### 3.3 Prompt Template

```
System: You are AgriBangladesh AI, an agricultural expert for Bangladeshi farmers.
        Respond in the same language as the user's query.
        Use ONLY the provided context. If unsure, say so.

Context: {retrieved_chunks}

Chat History: {last_5_messages}

User: {query}
```

### 3.4 Guardrails

- Token budget: 4000 context + 1000 response
- Fallback: If no relevant chunks (similarity < 0.7), use general knowledge with disclaimer
- Language detection: `langdetect` → route Bangla queries with Bangla context preference
- Citation: Include source document reference in response

---

## 4. Microservices Breakdown

| Service | Responsibility | Port | Deploy |
|---------|---------------|------|--------|
| `api-gateway` | Auth, rate limiting, routing | 8000 | Render |
| `chat-service` | RAG pipeline, LLM calls, chat history | 8001 | Render |
| `ingestion-service` | PDF parsing, web scraping, embedding, upsert | 8002 | Render (background worker) |
| `disease-service` | Image classification (optional) | 8003 | Render (GPU if available) |
| `frontend` | Next.js UI | 3000 | Vercel |

### Inter-Service Communication

- Synchronous: REST (chat, disease detection)
- Asynchronous: Redis Queue / BullMQ (ingestion jobs)
- Event-driven: Webhook callbacks on ingestion completion

---

## 5. Database Design (Neon PostgreSQL)

```sql
-- Users & Auth
CREATE TABLE users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    phone VARCHAR(15) UNIQUE,
    name VARCHAR(100),
    language_pref VARCHAR(5) DEFAULT 'bn',
    district VARCHAR(50),
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Chat Sessions
CREATE TABLE chat_sessions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID REFERENCES users(id) ON DELETE CASCADE,
    title VARCHAR(200),
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

-- Chat Messages
CREATE TABLE chat_messages (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id UUID REFERENCES chat_sessions(id) ON DELETE CASCADE,
    role VARCHAR(10) CHECK (role IN ('user', 'assistant', 'system')),
    content TEXT NOT NULL,
    sources JSONB DEFAULT '[]',
    tokens_used INT,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Document Registry
CREATE TABLE documents (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    title VARCHAR(300),
    source_url TEXT,
    source_type VARCHAR(20) CHECK (source_type IN ('pdf', 'web', 'manual')),
    source_org VARCHAR(50),  -- FAO, BRRI, BARI, DAE, IRRI
    language VARCHAR(5),
    file_path TEXT,
    status VARCHAR(20) DEFAULT 'pending',  -- pending, processing, completed, failed
    chunk_count INT DEFAULT 0,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Ingestion Logs
CREATE TABLE ingestion_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id UUID REFERENCES documents(id),
    action VARCHAR(50),
    status VARCHAR(20),
    error_message TEXT,
    metadata JSONB,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Feedback
CREATE TABLE feedback (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    message_id UUID REFERENCES chat_messages(id),
    user_id UUID REFERENCES users(id),
    rating SMALLINT CHECK (rating BETWEEN 1 AND 5),
    comment TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Indexes
CREATE INDEX idx_messages_session ON chat_messages(session_id, created_at);
CREATE INDEX idx_sessions_user ON chat_sessions(user_id, updated_at DESC);
CREATE INDEX idx_documents_status ON documents(status);
CREATE INDEX idx_documents_source ON documents(source_org);
```

---

## 6. Pinecone Integration Design

### 6.1 Index Configuration

```yaml
index_name: agribangladesh-prod
dimension: 1024          # BGE-M3 output dimension
metric: cosine
spec:
  serverless:
    cloud: aws
    region: us-east-1
```

### 6.2 Vector Record Schema

```json
{
  "id": "doc_{document_id}_chunk_{chunk_index}",
  "values": [0.012, -0.034, ...],  // 1024-dim dense vector
  "sparse_values": { "indices": [...], "values": [...] },  // BGE-M3 sparse
  "metadata": {
    "document_id": "uuid",
    "chunk_index": 0,
    "text": "actual chunk text (for retrieval)",
    "source_org": "BRRI",
    "source_url": "https://...",
    "language": "bn",
    "topic": "rice_cultivation",
    "date_published": "2024-01-15",
    "tokens": 487
  }
}
```

### 6.3 Namespace Strategy

| Namespace | Content |
|-----------|---------|
| `crops` | Crop cultivation guides |
| `diseases` | Plant disease info |
| `weather` | Weather/climate data |
| `policy` | Government schemes, subsidies |
| `market` | Pricing, market info |
| `general` | General agriculture |

### 6.4 Query Pattern

```python
# Hybrid search with metadata filter
results = index.query(
    vector=dense_embedding,
    sparse_vector=sparse_embedding,
    top_k=5,
    namespace="crops",
    filter={
        "language": {"$in": ["bn", "en"]},
        "source_org": {"$in": ["BRRI", "BARI"]}
    },
    include_metadata=True
)
```

---

## 7. Folder Structure

### 7.1 Backend (FastAPI)

```
backend/
├── app/
│   ├── main.py                    # FastAPI app entry, CORS, lifespan
│   ├── config.py                  # Settings via pydantic-settings
│   ├── dependencies.py            # Shared deps (DB session, auth)
│   │
│   ├── api/
│   │   ├── v1/
│   │   │   ├── chat.py            # Chat endpoints
│   │   │   ├── documents.py       # Document upload/management
│   │   │   ├── ingestion.py       # Trigger ingestion jobs
│   │   │   ├── disease.py         # Disease detection endpoints
│   │   │   └── health.py          # Health check
│   │   └── router.py              # API router aggregation
│   │
│   ├── core/
│   │   ├── rag/
│   │   │   ├── embedder.py        # BGE-M3 embedding wrapper
│   │   │   ├── retriever.py       # Pinecone query logic
│   │   │   ├── prompt_builder.py  # Prompt template assembly
│   │   │   └── chain.py           # Full RAG chain orchestration
│   │   ├── llm/
│   │   │   └── openai_client.py   # GPT-4o client with retry
│   │   ├── ingestion/
│   │   │   ├── scraper.py         # Web scraping (FAO, BRRI, etc.)
│   │   │   ├── pdf_parser.py      # PDF text extraction
│   │   │   ├── chunker.py         # Text splitting logic
│   │   │   └── pipeline.py        # Orchestrates scrape→chunk→embed→upsert
│   │   └── disease/
│   │       └── classifier.py      # Image classification model
│   │
│   ├── db/
│   │   ├── session.py             # Async SQLAlchemy + Neon connection
│   │   ├── models.py              # SQLAlchemy ORM models
│   │   └── migrations/            # Alembic migrations
│   │
│   ├── schemas/
│   │   ├── chat.py                # Pydantic request/response models
│   │   ├── document.py
│   │   └── common.py
│   │
│   └── utils/
│       ├── language.py            # Language detection
│       └── tokens.py              # Token counting
│
├── scripts/
│   ├── seed_data.py               # Initial data seeding
│   └── scrape_sources.py          # One-off scraping scripts
│
├── tests/
│   ├── test_chat.py
│   ├── test_ingestion.py
│   └── conftest.py
│
├── alembic.ini
├── requirements.txt
├── Dockerfile
└── docker-compose.yml
```

### 7.2 Frontend (Next.js 15)

```
frontend/
├── src/
│   ├── app/
│   │   ├── layout.tsx             # Root layout (fonts, providers)
│   │   ├── page.tsx               # Landing page
│   │   ├── chat/
│   │   │   ├── page.tsx           # Chat interface
│   │   │   └── [sessionId]/
│   │   │       └── page.tsx       # Specific chat session
│   │   ├── documents/
│   │   │   └── page.tsx           # Document management
│   │   ├── disease/
│   │   │   └── page.tsx           # Disease detection upload
│   │   └── admin/
│   │       ├── page.tsx           # Admin dashboard
│   │       └── ingestion/
│   │           └── page.tsx       # Ingestion monitoring
│   │
│   ├── components/
│   │   ├── chat/
│   │   │   ├── ChatWindow.tsx
│   │   │   ├── MessageBubble.tsx
│   │   │   ├── ChatInput.tsx
│   │   │   └── SourceCitation.tsx
│   │   ├── ui/                    # Shared UI (shadcn/ui)
│   │   │   ├── button.tsx
│   │   │   ├── input.tsx
│   │   │   └── card.tsx
│   │   └── layout/
│   │       ├── Header.tsx
│   │       ├── Sidebar.tsx
│   │       └── Footer.tsx
│   │
│   ├── lib/
│   │   ├── api.ts                 # API client (fetch wrapper)
│   │   ├── hooks/
│   │   │   ├── useChat.ts         # Chat state management
│   │   │   └── useSession.ts
│   │   └── utils.ts               # Helpers
│   │
│   ├── types/
│   │   └── index.ts               # TypeScript interfaces
│   │
│   └── styles/
│       └── globals.css            # Tailwind + custom styles
│
├── public/
│   └── locales/
│       ├── bn.json                # Bangla translations
│       └── en.json                # English translations
│
├── next.config.ts
├── tailwind.config.ts
├── tsconfig.json
└── package.json
```

---

## 8. Deployment Architecture

### Option A: Vercel + Render (Recommended for MVP → Scale)

```
┌─────────────────────────────────────────────────────────────────┐
│                        PRODUCTION DEPLOYMENT                      │
│                                                                   │
│  ┌─────────────┐     ┌──────────────────────────────────────┐  │
│  │   Vercel    │     │          Render                        │  │
│  │             │     │                                        │  │
│  │  Next.js    │────►│  Web Service: api-gateway (8000)      │  │
│  │  Frontend   │     │  Web Service: chat-service (8001)     │  │
│  │  + Edge     │     │  Background Worker: ingestion-service │  │
│  │  Functions  │     │  Web Service: disease-service (8003)  │  │
│  │             │     │                                        │  │
│  └─────────────┘     └──────────────────────────────────────┘  │
│                              │                                    │
│         ┌────────────────────┼────────────────────┐              │
│         ▼                    ▼                    ▼              │
│  ┌─────────────┐     ┌─────────────┐     ┌─────────────┐      │
│  │   Neon      │     │  Pinecone   │     │  OpenAI     │      │
│  │  PostgreSQL │     │  Serverless │     │  API        │      │
│  │  (us-east-1)│     │  (us-east-1)│     │  (GPT-4o)   │      │
│  └─────────────┘     └─────────────┘     └─────────────┘      │
│                                                                   │
│  ┌─────────────┐     ┌─────────────┐                           │
│  │  Redis      │     │  S3 / R2    │                           │
│  │  (Upstash)  │     │  (Storage)  │                           │
│  │  Queue+Cache│     │  PDFs/Images│                           │
│  └─────────────┘     └─────────────┘                           │
└─────────────────────────────────────────────────────────────────┘
```

### Option B: Full AWS (Production Scale)

```
┌─────────────────────────────────────────────────────────────────┐
│  CloudFront CDN ──► S3 (Next.js Static) + Lambda@Edge           │
│       │                                                          │
│       ▼                                                          │
│  ALB ──► ECS Fargate (chat-service, ingestion-service)          │
│       │                                                          │
│       ├──► SQS (ingestion job queue)                            │
│       ├──► Neon PostgreSQL (external, us-east-1)                │
│       ├──► Pinecone (external, us-east-1)                       │
│       ├──► S3 (document storage)                                │
│       └──► Secrets Manager (API keys)                           │
│                                                                   │
│  Monitoring: CloudWatch + X-Ray                                  │
│  CI/CD: GitHub Actions → ECR → ECS                              │
└─────────────────────────────────────────────────────────────────┘
```

### Environment Variables

```bash
# Backend (.env)
DATABASE_URL=postgresql+asyncpg://<user>:<pass>@<neon-host>/agribangladesh
PINECONE_API_KEY=<key>
PINECONE_INDEX=agribangladesh-prod
OPENAI_API_KEY=<key>
REDIS_URL=redis://<upstash-host>:6379
S3_BUCKET=agribangladesh-docs
BGE_MODEL_NAME=BAAI/bge-m3

# Frontend (.env.local)
NEXT_PUBLIC_API_URL=https://api.agribangladesh.ai
NEXT_PUBLIC_APP_ENV=production
```

### Scaling Strategy

| Load Level | Strategy |
|------------|----------|
| 0-1K users | Single Render instance, Neon free tier |
| 1K-10K | Render auto-scale (2-4 instances), Neon Pro |
| 10K-100K | Migrate to ECS Fargate, ALB, SQS decoupling |
| 100K+ | Multi-region, read replicas, CDN caching of common queries |

### CI/CD Pipeline

```
GitHub Push ──► GitHub Actions
                  ├── Lint + Type Check
                  ├── Unit Tests
                  ├── Build Docker Images
                  ├── Push to Registry
                  └── Deploy
                       ├── Frontend → Vercel (auto)
                       └── Backend → Render (auto) or ECS (manual promote)
```

---

## Key Design Decisions

1. **BGE-M3 over OpenAI embeddings**: Native Bangla support, hybrid dense+sparse retrieval, no per-token embedding cost at scale
2. **Neon over Supabase**: True serverless PostgreSQL with branching for dev/staging, auto-scale to zero
3. **Pinecone namespaces**: Topic-based partitioning enables filtered retrieval and independent scaling
4. **Async ingestion**: Background workers prevent API timeouts on large PDF/scraping jobs
5. **Hybrid search**: Dense (semantic) + Sparse (keyword) via BGE-M3 handles both Bangla semantic queries and specific term lookups
6. **Chat session model**: Enables conversation memory without bloating LLM context window
