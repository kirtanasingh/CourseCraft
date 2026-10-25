import sys
from pathlib import Path
sys.path.insert(0, str(Path("backend")))

from app.core.database import SessionLocal
from app.models.question_paper import ReferenceMaterial, QuestionPaperWorkflowDraft
from app.models.course import Course

db = SessionLocal()
courses = db.query(Course).all()
print(f"Total courses: {len(courses)}")
for c in courses:
    mats = db.query(ReferenceMaterial).filter(ReferenceMaterial.course_id == c.id).all()
    draft = db.query(QuestionPaperWorkflowDraft).filter(QuestionPaperWorkflowDraft.course_id == c.id).first()
    print(f"\nCourse: {c.course_name} ({c.id})")
    print(f"  Draft files: {draft.uploaded_files if draft else 'No draft'}")
    print(f"  Draft session: {draft.session_id if draft else 'None'}")
    print(f"  Mats in DB ({len(mats)}):")
    for m in mats:
        print(f"    id={m.id}, name={m.filename}, status={m.status}, chunks={len(m.chunks) if m.chunks else 0}, session={m.session_id}")

db.close()
