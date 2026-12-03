import sys, os, uuid
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend")))
from app.core.database import SessionLocal
from app.models.course import Course
from app.models.aap_section import AAPSection
from app.services.assembly_service import build_context_from_db

db = SessionLocal()
cid = uuid.UUID("3ff5308f-98b8-44ea-a2ad-8b216c163973")
course = db.get(Course, cid)
sections = db.query(AAPSection).filter(AAPSection.course_id == cid).all()
context = build_context_from_db(course, sections)
db.close()

found = False
for k, v in context.items():
    v_str = str(v)
    if any(m in v_str for m in ["Machine Learning", "Support Vector", "Scikit"]):
        print(f"Key '{k}' in context has ML content:")
        print(f"  {v_str[:250]}\n")
        found = True

if not found:
    print("NO ML content found anywhere in context!")
