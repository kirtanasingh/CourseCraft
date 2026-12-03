import sys, os, uuid
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend")))
from app.core.database import SessionLocal
from app.models.course import Course
from app.models.aap_section import AAPSection
from app.services.assembly_service import build_context_from_db

db = SessionLocal()
cid = uuid.UUID("dccc2081-6861-4cb1-bbd3-ef3dcadcb658")
course = db.get(Course, cid)
sections = db.query(AAPSection).filter(AAPSection.course_id == cid).all()
context = build_context_from_db(course, sections)
db.close()

papers = context.get("research_papers", [])
print(f"Total papers in OS003: {len(papers)}")
for idx, p in enumerate(papers):
    print(f"Paper {idx+1}: {p.get('title')}")
    print(f"   Problem: {p.get('problem_statement')}")
