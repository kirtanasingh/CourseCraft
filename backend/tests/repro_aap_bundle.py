"""Repro / verification harness: builds the bundle for given course codes from the real DB."""
import sys, traceback, logging
sys.path.insert(0, ".")
logging.basicConfig(level=logging.WARNING)
from app.core.database import SessionLocal
from app.models.course import Course
from app.models.aap_section import AAPSection
from app.services.assembly_service import build_context_from_db
from app.services.export_service import generate_aap_docx

db = SessionLocal()
for c in db.query(Course).all():
    print("COURSE", c.course_code, "|", c.course_name, "|", c.id)
code = sys.argv[1] if len(sys.argv) > 1 else "PE090"
course = db.query(Course).filter(Course.course_code == code).first()
if not course:
    print("no such course", code); sys.exit(1)
sections = db.query(AAPSection).filter(AAPSection.course_id == course.id).all()
print("sections:", len(sections))
ctx = build_context_from_db(course, sections)
try:
    print(generate_aap_docx(ctx))
except Exception:
    traceback.print_exc()
