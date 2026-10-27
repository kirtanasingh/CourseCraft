import sys
from pathlib import Path
sys.path.insert(0, str(Path("backend")))

from app.core.database import SessionLocal
from app.models.course import Course
from app.models.aap_section import AAPSection

db = SessionLocal()
c = db.query(Course).filter(Course.course_code == "OS003").first()
print(f"OS Course: {c.id}, {c.course_name}")
print(f"Context snapshot keys: {list((c.context_snapshot or {}).keys())}")
if c.context_snapshot:
    print(f"parsed_syllabus keys: {list((c.context_snapshot.get('parsed_syllabus') or {}).keys())}")
    print(f"modules in snapshot: {c.context_snapshot.get('modules')}")

secs = db.query(AAPSection).filter(AAPSection.course_id == c.id).all()
print(f"Sections ({len(secs)}): {[s.section_key for s in secs]}")
for s in secs:
    if "syllabus" in s.section_key or "module" in s.section_key or "table" in s.section_key:
        print(f"  Sec {s.section_key} (doc={s.document_type}): {s.content}")

db.close()
