import sys, os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend")))
from app.core.database import SessionLocal
from app.models.course import Course

target_ids = [
    "3ff5308f-98b8-44ea-a2ad-8b216c163973", # PE1011
    "dccc2081-6861-4cb1-bbd3-ef3dcadcb658", # OS003
    "51886c53-f2ef-4a18-9a0d-1e41f2ce6a18", # ML005
]

db = SessionLocal()
for cid in target_ids:
    c = db.get(Course, cid)
    print(f"=== Course {c.course_code}: {c.course_name} ===")
    print(f"Program: {c.program}, Faculty: {c.faculty_name}")
    print(f"Modules: {len(c.modules) if c.modules else 0}")
    print(f"Textbooks: {len(c.textbooks) if c.textbooks else 0}")
    print(f"References: {len(c.reference_books) if c.reference_books else 0}")
    print(f"Course Outcomes: {len(c.course_outcomes) if c.course_outcomes else 0}")
    ep = c.evaluation_plan or {}
    print(f"Practicals: {len(ep.get('practicals', []))}")
    print(f"Assignments: {len(ep.get('assignments', []))}")
db.close()
