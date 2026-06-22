from fastapi import APIRouter, Depends, UploadFile, File
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.core.vectorstore import PineconeService, IngestionPipeline

router = APIRouter()


class IngestRequest(BaseModel):
    document_id: str
    text: str
    namespace: str = "general"
    topic: str | None = None
    language: str = "bn"
    source_org: str | None = None
    source_url: str | None = None


class IngestResponse(BaseModel):
    document_id: str
    chunks_created: int
    vectors_upserted: int
    success: bool
    error: str | None = None


class StatsResponse(BaseModel):
    namespaces: dict
    total_vector_count: int


@router.post("/ingest", response_model=IngestResponse)
async def ingest_document(req: IngestRequest, db: AsyncSession = Depends(get_db)):
    """Ingest a document: chunk → embed → upsert to Pinecone → save to Neon."""
    pipeline = IngestionPipeline(db)
    result = await pipeline.ingest_document(
        document_id=req.document_id,
        text=req.text,
        namespace=req.namespace,
        topic=req.topic,
        language=req.language,
        source_org=req.source_org,
        source_url=req.source_url,
    )
    return IngestResponse(**result.__dict__)


@router.delete("/document/{document_id}")
async def delete_document_vectors(
    document_id: str,
    namespace: str = "general",
    db: AsyncSession = Depends(get_db),
):
    """Delete all vectors for a document from Pinecone and Neon."""
    pipeline = IngestionPipeline(db)
    await pipeline.delete_document_vectors(document_id, namespace=namespace)
    return {"status": "deleted", "document_id": document_id}


@router.get("/stats", response_model=StatsResponse)
async def get_vector_stats():
    """Get Pinecone index statistics."""
    pinecone = PineconeService()
    stats = pinecone.get_stats()
    return StatsResponse(
        namespaces=stats.get("namespaces", {}),
        total_vector_count=stats.get("total_vector_count", 0),
    )
