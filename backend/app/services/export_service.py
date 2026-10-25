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


import json
import logging
from app.services.docx_validation_service import validate_docx_file

logger = logging.getLogger(__name__)


def generate_aap_docx(context: Dict[str, Any]) -> str:
    """Generates the official VIT AAP docx using the exact template and validates it."""
    course = context.get("course", {}) or {}
    code = _safe_code(course)
    out_path = EXPORTS_DIR / f"{code}_AAP.docx"
    fill_aap_template(context, out_path)
    valid, err = validate_docx_file(out_path)
    if not valid:
        logger.error(f"AAP validation failed: {err}")
        raise RuntimeError(f"Generated AAP docx failed validation: {err}")
    return str(out_path)


def generate_handbook_docx(context: Dict[str, Any]) -> str:
    """Generates the official VIT Handbook docx using the exact template and validates it."""
    course = context.get("course", {}) or {}
    code = _safe_code(course)
    out_path = EXPORTS_DIR / f"{code}_Handbook.docx"
    fill_handbook_template(context, out_path)
    valid, err = validate_docx_file(out_path)
    if not valid:
        logger.error(f"Handbook validation failed: {err}")
        raise RuntimeError(f"Generated Handbook docx failed validation: {err}")
    return str(out_path)


def generate_detailed_syllabus_docx(context: Dict[str, Any]) -> str:
    """Generates the official VIT Detailed Syllabus docx using the exact template and validates it."""
    course = context.get("course", {}) or {}
    code = _safe_code(course)
    out_path = EXPORTS_DIR / f"{code}_Detailed_Syllabus.docx"
    fill_detailed_syllabus_template(context, out_path)
    valid, err = validate_docx_file(out_path)
    if not valid:
        logger.error(f"Detailed Syllabus validation failed: {err}")
        raise RuntimeError(f"Generated Detailed Syllabus docx failed validation: {err}")
    return str(out_path)


def generate_audit_docx(audit_data: Dict[str, Any]) -> str:
    """Generates the official VIT Question Paper Audit docx using the exact template and validates it."""
    course = audit_data.get("course", {}) or {}
    code = _safe_code(course)
    out_path = EXPORTS_DIR / f"{code}_Question_Paper_Audit.docx"
    fill_audit_template(audit_data, out_path)
    valid, err = validate_docx_file(out_path)
    if not valid:
        logger.error(f"Audit document validation failed: {err}")
        raise RuntimeError(f"Generated Audit docx failed validation: {err}")
    return str(out_path)


def generate_question_paper_docx(paper_data: Dict[str, Any]) -> str:
    """Generates the official VIT Question Paper docx using the exact template and validates it."""
    code = _safe_code(paper_data)
    out_path = EXPORTS_DIR / f"{code}_Question_Paper.docx"
    fill_question_paper_template(paper_data, out_path)
    valid, err = validate_docx_file(out_path)
    if not valid:
        logger.error(f"Question Paper validation failed: {err}")
        raise RuntimeError(f"Generated Question Paper docx failed validation: {err}")
    return str(out_path)


def generate_course_documents_bundle(context: Dict[str, Any], paper_data: Optional[Dict[str, Any]] = None, audit_data: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Generates all 5 course documents with independent fault-tolerance and packages successful ones into a ZIP archive."""
    course = context.get("course", {}) or {}
    code = _safe_code(course)

    qp_data = dict(paper_data or {})
    if not qp_data.get("course_name"):
        qp_data["course_name"] = course.get("course_name", "Course Name")
        qp_data["course_code"] = course.get("course_code", code)
        qp_data["semester"] = course.get("semester", "7")
        qp_data["course_outcomes"] = context.get("course_outcomes", [])

    aud_data = dict(audit_data or {})
    if not aud_data.get("course"):
        aud_data["course"] = course
    if not aud_data.get("course_outcomes"):
        aud_data["course_outcomes"] = context.get("course_outcomes", [])

    # Pre-generate grounded questions from course context if not already provided
    if not qp_data.get("questions"):
        try:
            from app.services.question_paper_service import plan_paper_slots, generate_fallback_question_for_slot
            course_name = qp_data.get("course_name", "Course Name")
            planned_slots = plan_paper_slots(course_name, [], course_context=context)
            gen_qs = []
            for slot in planned_slots:
                q_text = generate_fallback_question_for_slot(course_name, slot)
                gen_qs.append({
                    "question_number": slot["question_number"],
                    "sub_letter": slot["sub_letter"],
                    "choice_rule": slot["choice_rule"],
                    "module_no": slot["module_no"],
                    "question_text": q_text,
                    "co_mapped": slot["co_mapped"],
                    "bloom_level": slot["bloom_level"],
                    "category": slot["category"],
                    "marks": slot["marks"],
                })
            qp_data["questions"] = gen_qs
            if not aud_data.get("question_rows"):
                aud_data["question_rows"] = gen_qs
        except Exception as e:
            logger.warning(f"Could not pre-generate grounded questions: {e}")

    generators = [
        ("aap", f"{code}_1_AAP.docx", lambda: generate_aap_docx(context)),
        ("handbook", f"{code}_2_Lecturer_Handbook.docx", lambda: generate_handbook_docx(context)),
        ("detailed_syllabus", f"{code}_3_Detailed_Syllabus.docx", lambda: generate_detailed_syllabus_docx(context)),
        ("audit", f"{code}_4_Question_Paper_Audit.docx", lambda: generate_audit_docx(aud_data)),
        ("question_paper", f"{code}_5_Question_Paper.docx", lambda: generate_question_paper_docx(qp_data)),
    ]

    successful_files: Dict[str, str] = {}
    errors: Dict[str, str] = {}
    zip_entries: List[Tuple[str, str]] = []

    for doc_key, arcname, gen_func in generators:
        try:
            doc_path = gen_func()
            successful_files[doc_key] = doc_path
            zip_entries.append((doc_path, arcname))
        except Exception as e:
            logger.exception(f"Document generation failed for {doc_key}: {e}")
            errors[doc_key] = str(e)

    # Build ZIP archive from all documents that succeeded
    zip_path = EXPORTS_DIR / f"{code}_VIT_Course_Documents.zip"
    manifest = {
        "course_code": code,
        "course_name": course.get("course_name", "Course Name"),
        "total_requested": len(generators),
        "total_succeeded": len(successful_files),
        "total_failed": len(errors),
        "files": {k: Path(v).name for k, v in successful_files.items()},
        "errors": errors,
    }

    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for file_path, arcname in zip_entries:
            if Path(file_path).exists():
                zf.write(file_path, arcname=arcname)
        zf.writestr("manifest.json", json.dumps(manifest, indent=2))

    return {
        "zip_path": str(zip_path),
        "files": successful_files,
        "successful_files": successful_files,
        "errors": errors,
        "status": "success" if not errors else "partial",
        "bundle_ready": len(successful_files) > 0,
        "manifest": manifest,
    }


def generate_model_answers_docx(paper_data: Dict[str, Any]) -> str:
    """Generates official Faculty Model Answers & Marking Scheme docx."""
    import docx
    from docx.shared import Inches, Pt, RGBColor
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.enum.table import WD_TABLE_ALIGNMENT

    code = _safe_code(paper_data)
    exam_type = str(paper_data.get("exam_type", "MSE-2")).upper()
    out_path = EXPORTS_DIR / f"{code}_{exam_type}_Model_Answers.docx"

    doc = docx.Document()
    for s in doc.sections:
        s.top_margin = Inches(0.8)
        s.bottom_margin = Inches(0.8)
        s.left_margin = Inches(0.8)
        s.right_margin = Inches(0.8)

    course_name = paper_data.get("course_name") or "Course Name"
    course_code = paper_data.get("course_code") or code
    department = paper_data.get("department", "Information Technology")
    exam_date = paper_data.get("exam_date", "05/10/2026")
    duration = paper_data.get("duration", "45 min")
    total_marks = paper_data.get("total_marks", 20)

    # Header Title
    title_p = doc.add_paragraph()
    title_p.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title_p.paragraph_format.space_after = Pt(2)
    r_inst = title_p.add_run("VISHWAKARMA INSTITUTE OF TECHNOLOGY, PUNE")
    r_inst.bold = True
    r_inst.font.size = Pt(13)
    r_inst.font.color.rgb = RGBColor(15, 23, 42)

    dept_p = doc.add_paragraph()
    dept_p.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
    dept_p.paragraph_format.space_after = Pt(4)
    r_dept = dept_p.add_run(f"DEPARTMENT OF {str(department).upper()}")
    r_dept.bold = True
    r_dept.font.size = Pt(10.5)

    badge_p = doc.add_paragraph()
    badge_p.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
    badge_p.paragraph_format.space_after = Pt(14)
    r_badge = badge_p.add_run(f"FACULTY MODEL ANSWERS & MARKING SCHEME ({exam_type})")
    r_badge.bold = True
    r_badge.font.size = Pt(11.5)
    r_badge.font.color.rgb = RGBColor(67, 56, 202)

    # Metadata Grid
    table = doc.add_table(rows=2, cols=4)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    meta = [
        [("Course Name:", course_name), ("Course Code:", course_code)],
        [("Exam Date & Duration:", f"{exam_date} ({duration})"), ("Total Marks:", f"{total_marks} Marks")]
    ]
    for row_idx, row_data in enumerate(meta):
        for col_pair_idx, (label, val) in enumerate(row_data):
            cell_lbl = table.rows[row_idx].cells[col_pair_idx * 2]
            cell_val = table.rows[row_idx].cells[col_pair_idx * 2 + 1]
            p_lbl = cell_lbl.paragraphs[0]
            p_lbl.add_run(label).bold = True
            p_lbl.runs[0].font.size = Pt(9.5)
            p_val = cell_val.paragraphs[0]
            p_val.add_run(str(val))
            p_val.runs[0].font.size = Pt(9.5)

    doc.add_paragraph().paragraph_format.space_after = Pt(8)

    # Confidentiality notice
    notice_p = doc.add_paragraph()
    notice_p.paragraph_format.space_after = Pt(12)
    r_not = notice_p.add_run("NOTICE: This document contains evaluation criteria, answer keys, and point distributions for faculty use only.")
    r_not.italic = True
    r_not.font.size = Pt(9)
    r_not.font.color.rgb = RGBColor(180, 83, 9)

    # Group questions by question number
    questions = paper_data.get("questions", [])
    grouped: Dict[int, List[Dict[str, Any]]] = {}
    for q in questions:
        q_num = q.get("question_number", 1)
        if q_num not in grouped:
            grouped[q_num] = []
        grouped[q_num].append(q)

    for q_num in sorted(grouped.keys()):
        sub_list = grouped[q_num]
        q_head = doc.add_paragraph()
        q_head.paragraph_format.space_before = Pt(12)
        q_head.paragraph_format.space_after = Pt(6)
        r_qh = q_head.add_run(f"QUESTION {q_num}")
        r_qh.bold = True
        r_qh.font.size = Pt(12)
        r_qh.font.color.rgb = RGBColor(30, 41, 59)

        for sq in sub_list:
            sub_letter = sq.get("sub_letter", "A")
            marks = sq.get("marks", 5)
            co = sq.get("co_mapped") or sq.get("co") or "CO1"
            bloom = sq.get("bloom_level") or "Understand"
            q_text = sq.get("question_text") or sq.get("text") or "Question Text"
            model_ans = sq.get("model_answer") or sq.get("answer") or "Model answer / evaluation points to be provided by instructor."

            # Sub-heading
            sq_head = doc.add_paragraph()
            sq_head.paragraph_format.space_before = Pt(6)
            sq_head.paragraph_format.space_after = Pt(2)
            r_sq = sq_head.add_run(f"Q{q_num}({sub_letter}) [{marks} Marks | {co} | Bloom: {bloom}]")
            r_sq.bold = True
            r_sq.font.size = Pt(10.5)
            r_sq.font.color.rgb = RGBColor(79, 70, 229)

            # Statement
            stmt_p = doc.add_paragraph()
            stmt_p.paragraph_format.left_indent = Inches(0.2)
            stmt_p.paragraph_format.space_after = Pt(4)
            r_lbl_stmt = stmt_p.add_run("Question Statement: ")
            r_lbl_stmt.bold = True
            r_lbl_stmt.font.size = Pt(10)
            r_stmt = stmt_p.add_run(q_text)
            r_stmt.font.size = Pt(10)

            # Model Answer
            ans_p = doc.add_paragraph()
            ans_p.paragraph_format.left_indent = Inches(0.2)
            ans_p.paragraph_format.space_after = Pt(8)
            r_lbl_ans = ans_p.add_run("Solution & Model Answer: ")
            r_lbl_ans.bold = True
            r_lbl_ans.font.size = Pt(10)
            r_lbl_ans.font.color.rgb = RGBColor(16, 185, 129)
            r_ans = ans_p.add_run(model_ans)
            r_ans.font.size = Pt(10)

    doc.save(str(out_path))
    return str(out_path)
