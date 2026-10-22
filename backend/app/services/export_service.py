import os
import re
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from app.services.generators.aap_generator import fill_aap_template
from app.services.generators.handbook_generator import fill_handbook_template
from app.services.generators.detailed_syllabus_generator import fill_detailed_syllabus_template
from app.services.generators.audit_generator import fill_audit_template
from app.services.generators.question_paper_generator import fill_question_paper_template

EXPORTS_DIR = Path("storage") / "exports"
EXPORTS_DIR.mkdir(parents=True, exist_ok=True)


def _safe_code(course_dict: dict) -> str:
    code = course_dict.get("course_code") or course_dict.get("code") or "course"
    return re.sub(r"[^A-Za-z0-9_-]", "_", str(code))


def get_missing_data_report(context: Dict[str, Any]) -> Dict[str, Any]:
    """Inspects course data across templates and returns a checklist of missing fields."""
    course = context.get("course", {}) or {}
    missing_items = []
    warnings = []

    # Essential fields
    if not course.get("course_name"):
        missing_items.append("Course Name")
    if not course.get("course_code"):
        missing_items.append("Course Code")
    if not course.get("semester"):
        missing_items.append("Semester")
    if not course.get("faculty_list") and not course.get("faculty_name"):
        warnings.append("Faculty Name / List (defaulting to placeholder)")

    # Curriculum items
    cos = context.get("course_outcomes", [])
    if not cos:
        missing_items.append("Course Outcomes (CO statements)")
    elif len(cos) < 4:
        warnings.append(f"Only {len(cos)} Course Outcomes available (standard is 5–6)")

    modules = context.get("modules") or (context.get("parsed_syllabus") or {}).get("modules") or []
    if not modules:
        missing_items.append("Module-wise Syllabus")

    papers = context.get("research_papers", [])
    if not papers or len(papers) < 5:
        warnings.append(f"Research papers count is {len(papers)} (minimum recommended is 5)")

    textbooks = context.get("textbooks") or (context.get("parsed_syllabus") or {}).get("textbooks") or []
    if not textbooks:
        warnings.append("List of Textbooks is empty")

    practicals = context.get("lab_practicals") or context.get("practicals") or []
    if not practicals:
        warnings.append("Suggested List of Practicals is empty")

    is_ready = len(missing_items) == 0

    return {
        "ready": is_ready,
        "missing_critical": missing_items,
        "warnings": warnings,
        "summary": "Ready to generate" if is_ready else f"Missing {len(missing_items)} critical fields",
    }


def generate_aap_docx(context: Dict[str, Any]) -> str:
    """Generates the official VIT AAP docx using the exact template."""
    course = context.get("course", {}) or {}
    code = _safe_code(course)
    out_path = EXPORTS_DIR / f"{code}_AAP.docx"
    fill_aap_template(context, out_path)
    return str(out_path)


def generate_handbook_docx(context: Dict[str, Any]) -> str:
    """Generates the official VIT Handbook docx using the exact template."""
    course = context.get("course", {}) or {}
    code = _safe_code(course)
    out_path = EXPORTS_DIR / f"{code}_Handbook.docx"
    fill_handbook_template(context, out_path)
    return str(out_path)


def generate_detailed_syllabus_docx(context: Dict[str, Any]) -> str:
    """Generates the official VIT Detailed Syllabus docx using the exact template."""
    course = context.get("course", {}) or {}
    code = _safe_code(course)
    out_path = EXPORTS_DIR / f"{code}_Detailed_Syllabus.docx"
    fill_detailed_syllabus_template(context, out_path)
    return str(out_path)


def generate_audit_docx(audit_data: Dict[str, Any]) -> str:
    """Generates the official VIT Question Paper Audit docx using the exact template."""
    course = audit_data.get("course", {}) or {}
    code = _safe_code(course)
    out_path = EXPORTS_DIR / f"{code}_Question_Paper_Audit.docx"
    fill_audit_template(audit_data, out_path)
    return str(out_path)


def generate_question_paper_docx(paper_data: Dict[str, Any]) -> str:
    """Generates the official VIT Question Paper docx using the exact template."""
    code = _safe_code(paper_data)
    out_path = EXPORTS_DIR / f"{code}_Question_Paper.docx"
    fill_question_paper_template(paper_data, out_path)
    return str(out_path)


def generate_course_documents_bundle(context: Dict[str, Any], paper_data: Optional[Dict[str, Any]] = None, audit_data: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Generates all 5 course documents and packages them into a single ZIP archive."""
    course = context.get("course", {}) or {}
    code = _safe_code(course)
    
    # 1. AAP
    aap_path = generate_aap_docx(context)
    
    # 2. Handbook
    handbook_path = generate_handbook_docx(context)
    
    # 3. Detailed Syllabus
    syllabus_path = generate_detailed_syllabus_docx(context)
    
    # 4. Question Paper
    qp_data = dict(paper_data or {})
    if not qp_data.get("course_name"):
        qp_data["course_name"] = course.get("course_name", "Text, Web & Social Media Analytics")
        qp_data["course_code"] = course.get("course_code", code)
        qp_data["semester"] = course.get("semester", "7")
        qp_data["course_outcomes"] = context.get("course_outcomes", [])
    qp_path = generate_question_paper_docx(qp_data)
    
    # 5. Audit
    aud_data = dict(audit_data or {})
    if not aud_data.get("course"):
        aud_data["course"] = course
    if not aud_data.get("course_outcomes"):
        aud_data["course_outcomes"] = context.get("course_outcomes", [])
    audit_path = generate_audit_docx(aud_data)

    # Build ZIP archive
    zip_path = EXPORTS_DIR / f"{code}_VIT_Course_Documents.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.write(aap_path, arcname=f"{code}_1_AAP.docx")
        zf.write(handbook_path, arcname=f"{code}_2_Lecturer_Handbook.docx")
        zf.write(syllabus_path, arcname=f"{code}_3_Detailed_Syllabus.docx")
        zf.write(audit_path, arcname=f"{code}_4_Question_Paper_Audit.docx")
        zf.write(qp_path, arcname=f"{code}_5_Question_Paper.docx")

    return {
        "zip_path": str(zip_path),
        "files": {
            "aap": aap_path,
            "handbook": handbook_path,
            "detailed_syllabus": syllabus_path,
            "audit": audit_path,
            "question_paper": qp_path,
        }
    }
