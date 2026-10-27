import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = PROJECT_ROOT / "backend"
BASELINE_GEN_DIR = PROJECT_ROOT / "tests" / "baseline_generators"
BEFORE_DIR = PROJECT_ROOT / "tests" / "before_ml"
BEFORE_DIR.mkdir(exist_ok=True)

# Prepend BASELINE_GEN_DIR so imports of base_generator, etc. resolve to the baseline versions
sys.path.insert(0, str(BASELINE_GEN_DIR))
sys.path.insert(1, str(BACKEND_DIR))

os.environ["TESTING"] = "1"
os.environ["SKIP_LLM_HANDBOOK"] = "1"
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

from app.core.database import SessionLocal
from app.models.course import Course
from app.services.assembly_service import build_bundle_inputs

import aap_generator
import handbook_generator
import detailed_syllabus_generator
import audit_generator
import question_paper_generator

db = SessionLocal()
c = db.query(Course).filter(Course.course_code == "ML005").first()
if not c:
    c = db.query(Course).filter(Course.id == "74026f46-2492-4c27-82fc-638b9d32d58d").first()
context, paper_dict, audit_dict = build_bundle_inputs(db, c)
db.close()

p_aap = aap_generator.fill_aap_template(context, BEFORE_DIR / "aap.docx")
p_hb = handbook_generator.fill_handbook_template(context, BEFORE_DIR / "handbook.docx")
p_ds = detailed_syllabus_generator.fill_detailed_syllabus_template(context, BEFORE_DIR / "detailed_syllabus.docx")
p_aud = audit_generator.fill_audit_template(audit_dict, BEFORE_DIR / "audit.docx")
p_qp = question_paper_generator.fill_question_paper_template(paper_dict, BEFORE_DIR / "question_paper.docx")

print("[Before Docs Subprocess] Successfully generated baseline documents in", BEFORE_DIR)
