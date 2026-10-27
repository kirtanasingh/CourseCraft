import sys
from pathlib import Path
sys.path.insert(0, str(Path("backend")))

from app.core.database import SessionLocal
from app.models.course import Course

db = SessionLocal()
c = db.query(Course).filter(Course.id == "f8f5715e-46ae-42f0-9312-6617c7594509").first()
print("PE course snapshot keys:", list(c.context_snapshot.keys()))
ps = c.context_snapshot.get("parsed_syllabus") or {}
print("parsed_syllabus keys:", list(ps.keys()))
if "raw_units" in ps:
    print("PE raw_units count:", len(ps["raw_units"]))
    for u in ps["raw_units"]:
        print(" ", u.get("unit_title"), "| hrs:", u.get("hours"))
elif "modules" in ps:
    print("PE modules count:", len(ps["modules"]))
    for m in ps["modules"]:
        print(" ", m.get("title") or m.get("name"), "| hrs:", m.get("hours"))

db.close()
