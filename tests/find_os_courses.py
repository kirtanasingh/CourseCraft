import sys
from pathlib import Path
sys.path.insert(0, str(Path("backend")))

from app.core.database import SessionLocal
from app.models.course import Course

db = SessionLocal()
courses = db.query(Course).all()
for c in courses:
    if "operat" in c.course_name.lower() or "os" in (c.course_code or "").lower():
        snap = c.context_snapshot or {}
        print(f"ID: {c.id} | Code: {c.course_code} | Name: {c.course_name} | Snap keys: {list(snap.keys())}")
        if "parsed_syllabus" in snap:
            print("  parsed_syllabus raw_units:", len(snap["parsed_syllabus"].get("raw_units", [])))
db.close()
