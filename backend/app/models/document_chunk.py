"""
DocumentChunk model — stores parsed + chunked syllabus/marking-scheme text
with pgvector embeddings, used by the RAG pipeline in Phase 2.

Requires the `vector` extension enabled on the Supabase Postgres instance:
    CREATE EXTENSION IF NOT EXISTS vector;
"""

import uuid
from datetime import datetime

from sqlalchemy import Column, String, Text, ForeignKey, DateTime, Integer, JSON
from sqlalchemy.dialects.postgresql import UUID
from pgvector.sqlalchemy import Vector

from app.core.database import Base

# all-MiniLM-L6-v2 (sentence-transformers) -> 384 dims.
# Change to 768 if you switch to a bigger embedding model.
EMBEDDING_DIM = 384


class DocumentChunk(Base):
    __tablename__ = "document_chunks"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    course_id = Column(UUID(as_uuid=True), ForeignKey("courses.id", ondelete="CASCADE"), nullable=False, index=True)

    # "syllabus" or "marking_scheme"
    source_type = Column(String, nullable=False)
    source_path = Column(String, nullable=False)

    chunk_index = Column(Integer, nullable=False)
    content = Column(Text, nullable=False)

    # KeyBERT keywords + any per-chunk metadata (page number, section heading, etc.)
    chunk_metadata = Column(JSON, default=dict)

    embedding = Column(Vector(EMBEDDING_DIM), nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow)
