import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from app.core.database import SessionLocal
from app.models.course import Course
import json

db = SessionLocal()
c = db.query(Course).filter(Course.id == '06a01f26-de0c-48a7-814e-e4358c6d4b86').first()
if not c:
    c = db.query(Course).filter(Course.course_code == 'ML005').first()

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

print(f"Course: {c.id} {c.course_code} {c.course_name}")
ps = c.context_snapshot.get('parsed_syllabus', {})
units = ps.get('raw_units', [])
print(f"Total raw_units: {len(units)}")
for i, u in enumerate(units):
    print(f"Unit {i+1}: keys={list(u.keys())}, hours={u.get('hours')}")
    print(f"   unit_title: {u.get('unit_title')}")
    print(f"   topics count: {len(u.get('topics', []))}")
    for t in u.get('topics', [])[:4]:
        print(f"      - {t}")

print("\n--- Check other context_snapshot keys ---")
for k in c.context_snapshot:
    if k not in ['parsed_syllabus']:
        val = c.context_snapshot[k]
        if isinstance(val, list):
            print(f"{k}: list of length {len(val)}")
        elif isinstance(val, dict):
            print(f"{k}: dict with keys {list(val.keys())}")
        else:
            print(f"{k}: {type(val)}")

db.close()
