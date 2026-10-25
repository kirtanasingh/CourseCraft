import sys
from pathlib import Path
sys.path.insert(0, str(Path("backend")))

from app.core.database import SessionLocal
from app.models.question_paper import ReferenceMaterial, QuestionPaperWorkflowDraft
from app.api.routes.question_paper import get_scoped_reference_materials, extract_chunks_from_materials
from app.services.reference_material_service import search_chunks
import uuid

if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8")

db = SessionLocal()
c_id = uuid.UUID("ed7fb3ec-3672-4b61-959f-cbc97de06ca6")
draft = db.query(QuestionPaperWorkflowDraft).filter(QuestionPaperWorkflowDraft.course_id == c_id).first()
mats = get_scoped_reference_materials(db, c_id, draft.user_id, draft.session_id)
chunks = extract_chunks_from_materials(mats)

test_topics = [
    "Definition of Artificial Intelligence",
    "State Space Search",
    "Heuristic Search Techniques",
    "Operating System Memory Management"  # Non-matching: should find 0 chunks!
]

for top in test_topics:
    res = search_chunks(chunks, query_terms=[top], top_k=3)
    print(f"Topic: '{top}' -> found {len(res)} chunks")
    for r in res:
        print(f"   file={r['filename']}, page={r.get('page_or_slide')}, topic={r.get('topic')}, text={r['text'][:60]}...")

db.close()
