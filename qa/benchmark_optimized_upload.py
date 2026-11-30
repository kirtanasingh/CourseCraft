import asyncio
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
PE_SYLLABUS = DATA_SAMPLES / "physical_education_sports_syllabus.pdf"
PE_MARKING = DATA_SAMPLES / "physical_education_sports_marking_scheme.pdf"
SCANNED_PDF = Path(__file__).resolve().parent.parent / "storage" / "reference_materials" / "test_scanned_sample.pdf"

def measure_stage(name, func, *args, **kwargs):
    t0 = time.perf_counter()
    res = func(*args, **kwargs)
    t1 = time.perf_counter()
    elapsed = t1 - t0
    print(f"  [{name}] {elapsed:.3f}s")
    return res, elapsed

def benchmark_single(pdf_path: Path, kind: str, course_id: uuid.UUID, db, use_cache: bool = True):
    timings = {}
    
    # 1. Extraction (PDF text + RapidOCR + native tables + fast keywords)
    extraction, timings["extraction"] = measure_stage("PDF Extraction", extract_pdf, str(pdf_path), use_cache=use_cache)
    
    # 2. Document Validation (Fast structural check)
    val_res, timings["validation"] = measure_stage("Document Validation", validate_document, extraction.full_text, kind)
    
    # 3. Embedding and Storage (Sentence chunking + Batched SentenceTransformer + DB write)
    chunks, timings["rag_embedding"] = measure_stage("RAG Chunk & Embed & DB", embed_and_store, db, course_id, kind, str(pdf_path), extraction.full_text)
    
    total = sum(timings.values())
    timings["total"] = total
    print(f"  >> Total for {kind}: {total:.3f}s (Pages: {len(extraction.pages)}, Chunks: {chunks}, Valid: {val_res.is_valid})")
    return timings

def main():
    print("=======================================================")
    print("OPTIMIZED UPLOAD & PROCESSING BENCHMARK")
    print("=======================================================")
    db = SessionLocal()
    user = db.query(User).first()
    
    course = Course(
        id=uuid.uuid4(),
        user_id=user.id,
        course_name="Optimized Benchmark Course",
        course_code="OPT101",
        semester="1",
        program="B.Tech in Information Technology",
    )
    db.add(course)
    db.commit()

    try:
        # Clear extraction cache to measure true cold optimization first
        from app.services.pdf_extraction_service import EXTRACTION_CACHE_DIR
        for f in EXTRACTION_CACHE_DIR.glob("*.json"):
            try:
                f.unlink()
            except Exception:
                pass
        print("Cleared extraction cache for fresh cold benchmark.")

        print("\n--- 1. FIRST RUN (UNCACED COLD) ---")
        t_start_all = time.perf_counter()
        syl_timings = benchmark_single(SYLLABUS_PDF, "syllabus", course.id, db, use_cache=True)
        mark_timings = benchmark_single(MARKING_PDF, "marking_scheme", course.id, db, use_cache=True)
        both_sequential = time.perf_counter() - t_start_all
        print(f"\nSequential Both Documents (Uncached): {both_sequential:.3f}s")

        print("\n--- 2. SECOND RUN (CACHED / RE-UPLOAD) ---")
        t_start_cached = time.perf_counter()
        syl_cached = benchmark_single(SYLLABUS_PDF, "syllabus", course.id, db, use_cache=True)
        mark_cached = benchmark_single(MARKING_PDF, "marking_scheme", course.id, db, use_cache=True)
        both_cached = time.perf_counter() - t_start_cached
        print(f"\nSequential Both Documents (Cached): {both_cached:.3f}s")

        print("\n--- 3. SCANNED DOCUMENT WITH RAPIDOCR ---")
        if SCANNED_PDF.exists():
            scanned_timings = benchmark_single(SCANNED_PDF, "syllabus", course.id, db, use_cache=False)
            print(f"Scanned PDF extraction succeeded with RapidOCR! Total: {scanned_timings['total']:.3f}s")

        print("\n--- 4. PHYSICAL EDUCATION DOCUMENTS (PARALLEL RUN) ---")
        # Measure concurrent execution of syllabus and marking scheme
        async def run_parallel():
            t0 = time.perf_counter()
            from app.api.routes.upload import _sync_process_document
            task1 = asyncio.to_thread(_sync_process_document, course.id, "syllabus", str(PE_SYLLABUS), user.id)
            task2 = asyncio.to_thread(_sync_process_document, course.id, "marking_scheme", str(PE_MARKING), user.id)
            res1, res2 = await asyncio.gather(task1, task2)
            t_total = time.perf_counter() - t0
            print(f"Parallel Bundle Processing of PE Syllabus & Marking: {t_total:.3f}s")
            return t_total

        asyncio.run(run_parallel())

    finally:
        db.query(Course).filter(Course.id == course.id).delete()
        db.commit()
        db.close()

if __name__ == "__main__":
    main()

