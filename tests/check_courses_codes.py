import sys
from pathlib import Path
sys.path.insert(0, str(Path("backend")))

from app.core.database import SessionLocal
from app.models.course import Course

db = SessionLocal()
courses = db.query(Course).all()
for c in courses:
    print(f"ID: {c.id} | Code: {c.course_code} | Name: {c.course_name}")
db.close()
