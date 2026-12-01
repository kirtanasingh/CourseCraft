"""
RAG pipeline: chunk -> embed -> store in pgvector -> retrieve by similarity.

Every agent from A3 onward pulls its working context via `retrieve_context()`
instead of re-reading the whole syllabus, so prompts stay small and relevant.
"""

import logging
import threading
import uuid
from typing import Any
from sqlalchemy.orm import Session
from sqlalchemy import select

from app.models.document_chunk import DocumentChunk
from app.services.pdf_extraction_service import sentence_chunks, extract_keywords

logger = logging.getLogger(__name__)

# Same model as DocumentChunk.embedding dimension (384). If you change this,
# update EMBEDDING_DIM in app/models/document_chunk.py to match.
_embedder: Any = None
_embedder_lock = threading.Lock()


def _get_embedder():
    global _embedder
    if _embedder is not None:
        return _embedder
    with _embedder_lock:
        if _embedder is None:
            from sentence_transformers import SentenceTransformer
            try:
                # Prefer local HF cache to avoid 6 redundant network calls on every startup
                _embedder = SentenceTransformer("all-MiniLM-L6-v2", local_files_only=True)
            except Exception:
                _embedder = SentenceTransformer("all-MiniLM-L6-v2")
    return _embedder


def embed_text(text: str) -> list[float]:
    return _get_embedder().encode(text, normalize_embeddings=True).tolist()


def embed_and_store(
    db: Session,
    course_id: uuid.UUID,
    source_type: str,
    source_path: str,
    full_text: str,
) -> int:
    """Chunks a document's full text, embeds each chunk, writes rows to
    document_chunks. Returns number of chunks created."""
    # Purge existing chunks for this course and source_type to ensure isolation
    db.query(DocumentChunk).filter(
        DocumentChunk.course_id == course_id,
        DocumentChunk.source_type == source_type,
    ).delete(synchronize_session=False)
    db.flush()

    chunks = sentence_chunks(full_text)
    if not chunks:
        return 0

    # Batch encode all chunks together for maximum throughput
    embedder = _get_embedder()
    raw_embeddings = embedder.encode(chunks, batch_size=32, normalize_embeddings=True)
    embeddings = raw_embeddings.tolist() if hasattr(raw_embeddings, "tolist") else list(raw_embeddings)

    rows = []
    for idx, (chunk_text, emb) in enumerate(zip(chunks, embeddings)):
        rows.append(
            DocumentChunk(
                course_id=course_id,
                source_type=source_type,
                source_path=source_path,
                chunk_index=idx,
                content=chunk_text,
                chunk_metadata={"keywords": extract_keywords(chunk_text, top_n=5)},
                embedding=emb,
            )
        )

    db.bulk_save_objects(rows)
    db.commit()
    return len(rows)


def retrieve_context(
    db: Session,
    course_id: uuid.UUID,
    query: str,
    top_k: int = 6,
    source_type: str | None = None,
) -> list[str]:
    """Similarity search over this course's chunks. `source_type` narrows to
    "syllabus" or "marking_scheme" when an agent only needs one document.

    Fast path: if the document has <= top_k chunks total, return all chunks in
    document order directly without loading SentenceTransformer or computing
    a query embedding (saves ~40s on cold worker start and preserves full
    syllabus/marking-scheme fidelity).
    """
    base_stmt = select(DocumentChunk.content).where(DocumentChunk.course_id == course_id)
    if source_type:
        base_stmt = base_stmt.where(DocumentChunk.source_type == source_type)

    ordered = db.execute(
        base_stmt.order_by(DocumentChunk.chunk_index.asc()).limit(top_k + 1)
    ).scalars().all()
    if len(ordered) <= top_k:
        return list(ordered)

    query_vec = embed_text(query)

    stmt = select(DocumentChunk).where(DocumentChunk.course_id == course_id)
    if source_type:
        stmt = stmt.where(DocumentChunk.source_type == source_type)

    stmt = stmt.order_by(DocumentChunk.embedding.cosine_distance(query_vec)).limit(top_k)

    results = db.execute(stmt).scalars().all()
    return [r.content for r in results]


def build_agent_context(
    db: Session,
    course_id: uuid.UUID,
    agent_query: str,
    top_k: int = 6,
    source_type: str | None = None,
) -> str:
    """Convenience wrapper agents call directly: retrieves + joins chunks into
    a single context block ready to drop into a prompt. `source_type`
    ("syllabus" | "marking_scheme") narrows the search to one document when
    an agent only needs one — e.g. A1 only wants syllabus chunks, A2 only
    wants marking-scheme chunks."""
    chunks = retrieve_context(db, course_id, agent_query, top_k=top_k, source_type=source_type)
    return "\n\n---\n\n".join(chunks)
