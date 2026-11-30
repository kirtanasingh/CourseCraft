import os
import sys
import time
import uuid
from pathlib import Path

# Add backend directory to sys.path
backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend"))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

from app.core.database import SessionLocal
from app.models.course import Course
from app.models.user import User
from app.services.pdf_extraction_service import extract_pdf
from app.services.document_validation_service import validate_document
from app.services.rag_service import embed_and_store

DATA_SAMPLES = Path(__file__).resolve().parent.parent / "data_samples"
SYLLABUS_PDF = DATA_SAMPLES / "sample_syllabus.pdf"
MARKING_PDF = DATA_SAMPLES / "sample_marking_scheme.pdf"
SCANNED_PDF = Path(__file__).resolve().parent.parent / "storage" / "reference_materials" / "test_scanned_sample.pdf"

def measure_stage(name, func, *args, **kwargs):
    t0 = time.perf_counter()
    res = func(*args, **kwargs)
    t1 = time.perf_counter()
    elapsed = t1 - t0
    print(f"  [{name}] {elapsed:.3f}s")
    return res, elapsed

def benchmark_single(pdf_path: Path, kind: str, course_id: uuid.UUID, db):
    print(f"\n--- Benchmarking {kind} with {pdf_path.name} ({pdf_path.stat().st_size} bytes) ---")
    timings = {}
    
    # 1. Extraction (PDF text + OCR + tables + keywords)
    extraction, timings["extraction"] = measure_stage("PDF Extraction", extract_pdf, str(pdf_path))
    
    # 2. Document Validation (Heuristic + LLM call)
    val_res, timings["validation"] = measure_stage("Document Validation (LLM)", validate_document, extraction.full_text, kind)
    
    # 3. Embedding and Storage (Chunking + KeyBERT + SentenceTransformer + DB write)
    chunks, timings["rag_embedding"] = measure_stage("RAG Chunk & Embed & DB", embed_and_store, db, course_id, kind, str(pdf_path), extraction.full_text)
    
    total = sum(timings.values())
    timings["total"] = total
    print(f"  >> Total for {kind}: {total:.3f}s (Pages: {len(extraction.pages)}, Chunks: {chunks})")
    return timings

def main():
    print("=======================================================")
    print("BASELINE UPLOAD & PROCESSING BENCHMARK")
    print("=======================================================")
    db = SessionLocal()
    user = db.query(User).first()
    
    # Temporary course for benchmark
    course = Course(
        id=uuid.uuid4(),
        user_id=user.id,
        course_name="Benchmark Course",
        course_code="BENCH101",
        semester="1",
        program="B.Tech in Information Technology",
    )
    db.add(course)
    db.commit()

    try:
        t_start_all = time.perf_counter()
        
        # 1. Syllabus
        syl_timings = benchmark_single(SYLLABUS_PDF, "syllabus", course.id, db)
        
        # 2. Marking scheme
        mark_timings = benchmark_single(MARKING_PDF, "marking_scheme", course.id, db)
        
        t_end_both = time.perf_counter()
        both_total = t_end_both - t_start_all
        
        print(f"\n=======================================================")
        print(f"BOTH DOCUMENTS (Sequential Upload / Processing): {both_total:.3f}s")
        print(f"=======================================================")
        
        # 3. Scanned PDF check
        if SCANNED_PDF.exists():
            scanned_timings = benchmark_single(SCANNED_PDF, "syllabus", course.id, db)
        else:
            print(f"Scanned PDF not found at {SCANNED_PDF}")

    finally:
        # Cleanup
        db.query(Course).filter(Course.id == course.id).delete()
        db.commit()
        db.close()

if __name__ == "__main__":
    main()
