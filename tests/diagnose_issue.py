import sys
from pathlib import Path
backend_dir = Path(__file__).resolve().parent.parent / "backend"
sys.path.insert(0, str(backend_dir))
import uuid
from app.core.database import SessionLocal
from app.models.course import Course
from app.models.question_paper import ReferenceMaterial, QuestionPaper, QuestionPaperWorkflowDraft

sys.stdout.reconfigure(encoding='utf-8')

db = SessionLocal()

print("=" * 80)
print("A. INVESTIGATING MSE-2 FOR COURSE ed7fb3ec-3672-4b61-959f-cbc97de06ca6")
print("=" * 80)

course_id = "ed7fb3ec-3672-4b61-959f-cbc97de06ca6"
course = db.query(Course).filter(Course.id == course_id).first()
print(f"Course: {course.id} - {course.course_name}")

draft = db.query(QuestionPaperWorkflowDraft).filter(QuestionPaperWorkflowDraft.course_id == course_id).first()
print(f"Workflow Draft Session ID: {draft.session_id}")
print(f"Workflow Draft Uploaded Files: {draft.uploaded_files}")

paper = db.query(QuestionPaper).filter(
    QuestionPaper.course_id == course_id,
    QuestionPaper.exam_type == 'MSE-2'
).first()

print("\n--- MSE-2 Current Questions ---")
for q in (paper.questions or []):
    print(f"Q{q.get('question_number')}.{q.get('sub_letter')}: {q.get('subtopic')}")
    print(f"  Question text: {repr(q.get('question_text', ''))[:100]}")
    print(f"  Source: {q.get('source_file')} (p.{q.get('source_page')})")
    print(f"  Status: {q.get('status')}")
    print(f"  Flag Reason: {q.get('flag_reason')}")

print("\n--- Reference Materials in DB for this course ---")
mats = db.query(ReferenceMaterial).filter(ReferenceMaterial.course_id == course_id).all()
for m in mats:
    print(f"Mat ID: {m.id} | File: {m.filename} | Status: {m.status} | Session: {m.session_id} | Chunks: {len(m.chunks or [])}")
    if m.chunks:
        print(f"   Sample chunk 0: file={m.chunks[0].get('filename')}, topic={m.chunks[0].get('topic')}, session={m.chunks[0].get('session_id')}")

print("\n--- Testing API Route Query in question_paper.py ---")
print("Query used in question_paper.py lines 682-689 and 817-824:")
print("  db.query(ReferenceMaterial).filter(ReferenceMaterial.course_id == course_id, ReferenceMaterial.status.in_(['ready', 'partial']))")
ready_partial = db.query(ReferenceMaterial).filter(
    ReferenceMaterial.course_id == course_id,
    ReferenceMaterial.status.in_(["ready", "partial"])
).all()
print(f"Matches count: {len(ready_partial)}")
for m in ready_partial:
    print(f"  -> {m.filename} (status: {m.status}, session: {m.session_id})")

print("\nQuery if status includes 'complete':")
ready_partial_complete = db.query(ReferenceMaterial).filter(
    ReferenceMaterial.course_id == course_id,
    ReferenceMaterial.status.in_(["ready", "partial", "complete"])
).all()
print(f"Matches count: {len(ready_partial_complete)}")
for m in ready_partial_complete:
    print(f"  -> {m.filename} (status: {m.status}, session: {m.session_id})")
