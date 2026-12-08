from concurrent.futures import ThreadPoolExecutor, as_completed
import copy
import io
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
from app.services.question_paper_naming import (
    clean_course_code,
    map_exam_type_to_short_tag,
    get_question_paper_file_stem,
    get_question_paper_filename,
    get_model_answers_filename,
)

from app.core.paths import EXPORTS_DIR
EXPORTS_DIR.mkdir(parents=True, exist_ok=True)


def _safe_code(course_dict: dict) -> str:
    code = course_dict.get("course_code") or course_dict.get("code") or "course"
    return re.sub(r"[^A-Za-z0-9_-]", "_", str(code))


def get_missing_data_report(context: Dict[str, Any]) -> Dict[str, Any]:
    """Inspects course data across templates and returns missing fields, warnings,
    and a deduplicated list of faculty-only '--' fields with (field, section, ui_location).
    """
    course = context.get("course", {}) or {}
    missing_items = []
    warnings = []
    faculty_fields: List[Dict[str, str]] = []

    def _add_faculty_field(field: str, section: str, ui_location: str) -> None:
        faculty_fields.append({"field": field, "section": section, "ui_location": ui_location})

    def _is_unset(v: Any) -> bool:
        s = str(v or "").strip()
        return not s or s in ("--", "-", "NA", "na") or s.lower().startswith("faculty to")

    # Essential fields
    if not course.get("course_name"):
        missing_items.append("Course Name")
    if not course.get("course_code"):
        missing_items.append("Course Code")
    if not course.get("semester"):
        missing_items.append("Semester")

    # Faculty-only metadata (rendered as '--' in docx, listed once here)
    if _is_unset(course.get("faculty_list") or course.get("faculty_name") or context.get("faculty_name")):
        warnings.append("Faculty Name / List missing (shown as '--' in DOCX)")
        _add_faculty_field("Theory / Practical Faculty Name", "Header / 1.g / Signatures", "Review Hub -> Course Details & Faculty Profile")
    if _is_unset(course.get("cluster_mentor") or context.get("cluster_mentor")):
        _add_faculty_field("Cluster Mentor", "Title Block", "Upload Form -> Faculty Details -> Cluster Mentor")
    if _is_unset(course.get("vrefer_link") or course.get("v_refer_link")):
        _add_faculty_field("v-Refer Portal Link", "Header / 4.j / Sections 11–12", "Review Hub -> Course Details -> vrefer_link")
    if _is_unset(course.get("teams_link") or course.get("microsite_link")):
        _add_faculty_field("Microsite / Microsoft Teams Division Link", "Header", "Review Hub -> Course Details -> teams_link")

    oh = context.get("office_hours") or course.get("office_hours") or []
    if not oh:
        _add_faculty_field("Division Office Hours (Day, Time, Venue)", "1.h Office Hours", "Upload Form -> Faculty Details -> Office Hours")

    pr = context.get("past_results") or course.get("past_results") or {}
    if not isinstance(pr, dict) or not (pr.get("target_pass_pct") or pr.get("history") or pr.get("previous_year") or pr.get("pass_percentage")):
        _add_faculty_field("Past Academic Results & Target Pass %", "3. Past Results", "Upload Form -> Faculty Details -> Past Results")

    sem_dur = context.get("semester_duration") or {}
    if _is_unset(sem_dur.get("from_date")) or _is_unset(sem_dur.get("to_date")):
        _add_faculty_field("Semester Start & End Dates", "5. Consolidated Lesson Plan", "Upload Form -> Faculty Details -> Semester Dates")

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
        warnings.append(f"Verified research papers count is {len(papers)} (target up to 5)")

    textbooks = context.get("textbooks") or (context.get("parsed_syllabus") or {}).get("textbooks") or []
    if not textbooks:
        warnings.append("List of Textbooks is empty")
    else:
        _add_faculty_field("Institutional Library Availability Status", "4.a / 4.b / 4.c Books", "Review Hub -> Textbooks & References")

    if not context.get("certifications"):
        _add_faculty_field("Faculty / Student Certification Completions", "4.l Certifications", "Review Hub -> Certifications & Training")

    practicals = context.get("lab_practicals") or context.get("practicals") or []
    if not practicals and (course.get("paired_lab_course") or course.get("practical_hours_per_week")):
        warnings.append("Suggested List of Practicals is empty")

    is_ready = len(missing_items) == 0

    return {
        "ready": is_ready,
        "missing_critical": missing_items,
        "warnings": warnings,
        "faculty_fields": faculty_fields,
        "summary": "Ready to generate" if is_ready else f"Missing {len(missing_items)} critical fields",
    }


import json
import logging
import traceback
from app.services.docx_validation_service import validate_docx_file

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Single source of truth for document order, numbering and file names.
# ---------------------------------------------------------------------------
DOCUMENT_SPECS: List[Tuple[str, int, str, str]] = [
    # (key, number, filename suffix, human label)
    ("aap", 1, "AAP", "Academic Administration Plan (AAP)"),
    ("handbook", 2, "Lecturer_Handbook", "Lecturer Handbook"),
    ("detailed_syllabus", 3, "Detailed_Syllabus", "Detailed Syllabus"),
    ("audit", 4, "Question_Paper_Audit", "Question Paper Audit"),
    ("question_paper", 5, "Question_Paper", "Question Paper"),
]
_SPEC_BY_KEY = {s[0]: s for s in DOCUMENT_SPECS}
NOTES_FILENAME = "GENERATION_NOTES.txt"


def document_filename(
    course_or_code: Any,
    doc_key: str,
    exam_type: Optional[str] = None,
    version: Optional[int] = None,
) -> str:
    """The one naming function:
    - For AAP, Handbook, Detailed Syllabus, Audit: <CourseCode>_<n>_<Name>.docx (e.g. PE090_2_Lecturer_Handbook.docx).
    - For Question Paper: <CourseCode>_<ExamType>.docx (e.g. OS003_MSE2.docx). If version > 1: OS003_MSE2_v2.docx.
    """
    if doc_key == "question_paper":
        if isinstance(course_or_code, dict):
            raw_code = course_or_code.get("course_code") or course_or_code.get("code")
            raw_exam = exam_type or course_or_code.get("exam_type")
            raw_version = version or course_or_code.get("version")
        else:
            raw_code = str(course_or_code or "")
            raw_exam = exam_type
            raw_version = version
        return get_question_paper_filename(raw_code, raw_exam or "MSE2", version=raw_version)

    code = _safe_code(course_or_code) if isinstance(course_or_code, dict) else re.sub(r"[^A-Za-z0-9_-]", "_", str(course_or_code or "course"))
    _, number, suffix, _ = _SPEC_BY_KEY[doc_key]
    return f"{code}_{number}_{suffix}.docx"


def document_label(doc_key: str) -> str:
    return _SPEC_BY_KEY[doc_key][3]


def describe_generation_error(doc_key: str, exc: BaseException) -> Dict[str, str]:
    """Returns {type, message, reason}. `reason` is a human-readable sentence; never just str(exc)."""
    etype = type(exc).__name__
    message = str(exc) or repr(exc)
    label = document_label(doc_key)
    if isinstance(exc, (KeyError, IndexError)):
        reason = (
            f"The {label} could not be generated because a required piece of course data was "
            f"missing or in an unexpected format (internal detail: {etype} {message})."
        )
    elif isinstance(exc, FileNotFoundError):
        reason = f"The {label} could not be generated because a required template or file was not found ({message})."
    elif isinstance(exc, RuntimeError) and "validation" in message.lower():
        reason = f"The {label} was generated but the resulting Word file failed validation ({message})."
    else:
        reason = f"The {label} could not be generated ({etype}: {message})."
    return {"type": etype, "message": message, "reason": reason}


def _log_generation_failure(doc_key: str, exc: BaseException) -> None:
    logger.error(
        "Document generation failed for %s: %s: %s\n%s",
        doc_key, type(exc).__name__, str(exc) or repr(exc),
        "".join(traceback.format_exception(type(exc), exc, exc.__traceback__)),
    )


def generate_aap_docx(context: Dict[str, Any]) -> str:
    """Generates the official VIT AAP docx using the exact template and validates it."""
    course = context.get("course", {}) or {}
    out_path = EXPORTS_DIR / document_filename(course, "aap")
    fill_aap_template(context, out_path)
    valid, err = validate_docx_file(out_path)
    if not valid:
        logger.error(f"AAP validation failed: {err}")
        raise RuntimeError(f"Generated AAP docx failed validation: {err}")
    return str(out_path)


def generate_handbook_docx(context: Dict[str, Any]) -> str:
    """Generates the official VIT Handbook docx using the exact template and validates it."""
    course = context.get("course", {}) or {}
    out_path = EXPORTS_DIR / document_filename(course, "handbook")
    fill_handbook_template(context, out_path)
    valid, err = validate_docx_file(out_path)
    if not valid:
        logger.error(f"Handbook validation failed: {err}")
        raise RuntimeError(f"Generated Handbook docx failed validation: {err}")
    return str(out_path)


def generate_detailed_syllabus_docx(context: Dict[str, Any]) -> str:
    """Generates the official VIT Detailed Syllabus docx (using the approved Studio version when present)."""
    course = context.get("course", {}) or {}
    out_path = EXPORTS_DIR / document_filename(course, "detailed_syllabus")
    approved_ds = context.get("approved_detailed_syllabus")
    if isinstance(approved_ds, dict) and approved_ds.get("modules"):
        from app.services.generators.detailed_syllabus_studio_docx import build_studio_detailed_syllabus_docx
        build_studio_detailed_syllabus_docx(approved_ds, out_path)
    else:
        fill_detailed_syllabus_template(context, out_path)
    valid, err = validate_docx_file(out_path)
    if not valid:
        logger.error(f"Detailed Syllabus validation failed: {err}")
        raise RuntimeError(f"Generated Detailed Syllabus docx failed validation: {err}")
    return str(out_path)


def generate_audit_docx(audit_data: Dict[str, Any], output_path: Optional[Path] = None) -> str:
    """Generates the official VIT Question Paper Audit docx using the exact template and validates it."""
    course = audit_data.get("course", {}) or {}
    out_path = Path(output_path) if output_path is not None else (EXPORTS_DIR / document_filename(course, "audit"))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fill_audit_template(audit_data, out_path)
    valid, err = validate_docx_file(out_path)
    if not valid:
        logger.error(f"Audit document validation failed: {err}")
        raise RuntimeError(f"Generated Audit docx failed validation: {err}")
    return str(out_path)


def generate_question_paper_docx(paper_data: Dict[str, Any], output_path: Optional[Path] = None) -> str:
    """Generates the official VIT Question Paper docx using the exact template and validates it."""
    out_path = Path(output_path) if output_path is not None else (EXPORTS_DIR / document_filename(paper_data, "question_paper"))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fill_question_paper_template(paper_data, out_path)
    valid, err = validate_docx_file(out_path)
    if not valid:
        logger.error(f"Question Paper validation failed: {err}")
        raise RuntimeError(f"Generated Question Paper docx failed validation: {err}")
    return str(out_path)


def generate_question_paper_docx_bytes(paper_data: Dict[str, Any]) -> bytes:
    """Generates the official VIT Question Paper DOCX purely in memory (BytesIO)."""
    buf = io.BytesIO()
    fill_question_paper_template(paper_data, buf)
    data = buf.getvalue()
    if len(data) < 2000:
        raise RuntimeError("Generated Question Paper DOCX in-memory output is invalid/empty.")
    return data


def generate_audit_docx_bytes(audit_data: Dict[str, Any]) -> bytes:
    """Generates the official VIT Question Paper Audit DOCX purely in memory (BytesIO)."""
    buf = io.BytesIO()
    fill_audit_template(audit_data, buf)
    data = buf.getvalue()
    if len(data) < 2000:
        raise RuntimeError("Generated Audit DOCX in-memory output is invalid/empty.")
    return data


def build_paper_and_audit_zip_bytes(
    paper_payload: Dict[str, Any],
    audit_payload: Dict[str, Any],
    paper_filename: str,
    audit_filename: str,
) -> bytes:
    """Builds the Question Paper DOCX + live Audit DOCX ZIP entirely in memory with no disk temp folders."""
    paper_bytes = generate_question_paper_docx_bytes(paper_payload)
    audit_bytes = generate_audit_docx_bytes(audit_payload)
    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(paper_filename, paper_bytes)
        zf.writestr(audit_filename, audit_bytes)
    zip_buf.seek(0)
    return zip_buf.getvalue()


def generate_paper_and_audit_bundle_zip(
    paper_payload: Dict[str, Any],
    audit_payload: Dict[str, Any],
    paper_filename: str,
    audit_filename: str,
    zip_path: Path,
) -> Path:
    """Writes in-memory Paper + Audit ZIP to zip_path if a caller passes a Path."""
    zip_bytes = build_paper_and_audit_zip_bytes(
        paper_payload=paper_payload,
        audit_payload=audit_payload,
        paper_filename=paper_filename,
        audit_filename=audit_filename,
    )
    zip_target = Path(zip_path)
    zip_target.parent.mkdir(parents=True, exist_ok=True)
    zip_target.write_bytes(zip_bytes)
    return zip_target


def _summary_path(code: str) -> Path:
    return EXPORTS_DIR / f"{code}_generation_summary.json"


def _load_previous_summary(code: str) -> Dict[str, Dict[str, Any]]:
    try:
        data = json.loads(_summary_path(code).read_text(encoding="utf-8"))
        return {d["key"]: d for d in data.get("documents", [])}
    except Exception:
        return {}


def build_generation_notes(course_code: str, course_name: str, documents: List[Dict[str, Any]]) -> str:
    """Plain-sentence description of which documents are missing and why."""
    missing = [d for d in documents if d["status"] != "generated"]
    lines = [
        f"Generation notes for {course_code} ({course_name})",
        "",
        f"{len(documents) - len(missing)} of {len(documents)} documents were generated. "
        f"The following {'document is' if len(missing) == 1 else 'documents are'} missing from this package:",
        "",
    ]
    for d in missing:
        lines.append(f"- {d['filename']}: {d['reason']}")
    lines += [
        "",
        "The numbering in the file names is kept on purpose, so a gap in the numbers shows which document is absent.",
        "You can retry the missing documents from the Output screen once the problem has been fixed.",
        "",
    ]
    return "\n".join(lines)


def format_file_size(size_bytes: Optional[int]) -> str:
    if not size_bytes or size_bytes <= 0:
        return "—"
    if size_bytes < 1024:
        return f"{size_bytes} B"
    if size_bytes < 1024 * 1024:
        return f"{round(size_bytes / 1024)} KB"
    return f"{size_bytes / (1024 * 1024):.1f} MB"


def _file_size_info(path: Path) -> Tuple[Optional[int], str]:
    try:
        if path.exists() and path.is_file():
            sz = int(path.stat().st_size)
            return sz, format_file_size(sz)
    except OSError:
        pass
    return None, "—"


def generate_course_documents_bundle(
    context: Dict[str, Any],
    paper_data: Optional[Dict[str, Any]] = None,
    audit_data: Optional[Dict[str, Any]] = None,
    only: Optional[List[str]] = None,
    progress_callback: Optional[Any] = None,
) -> Dict[str, Any]:
    """Generates the 5 course documents with independent fault-tolerance and packages the
    successful ones into a ZIP (plus GENERATION_NOTES.txt only when something failed).

    `only`: regenerate just these document keys (retry); the others keep their previous result.
    """
    course = context.get("course", {}) or {}
    code = _safe_code(course)
    course_name = course.get("course_name", "Course Name")

    qp_data = dict(paper_data or {})
    if not qp_data.get("course_name"):
        qp_data["course_name"] = course.get("course_name", "Course Name")
        qp_data["semester"] = str(course.get("semester")) if course.get("semester") is not None else ""
        qp_data["course_outcomes"] = context.get("course_outcomes", [])
    qp_data["course_code"] = qp_data.get("course_code") or course.get("course_code") or code

    aud_data = dict(audit_data or {})
    if not aud_data.get("course"):
        aud_data["course"] = course
    if not aud_data.get("course_outcomes"):
        aud_data["course_outcomes"] = context.get("course_outcomes", [])

    # Rule: the bundle's Question Paper and Audit Part B use ONLY the approved paper
    # from the Question Paper Studio for this course and version. If no approved paper exists,
    # the Question Paper is not generated (status "Not created: create and approve a paper in Question Paper Studio")
    # and the Audit is generated with Part B and the numeric tables left blank/NA. No dummy questions, ever.
    has_approved_paper = False
    if qp_data and qp_data.get("questions"):
        if qp_data.get("is_approved"):
            has_approved_paper = True
        else:
            qs = qp_data.get("questions", [])
            has_flagged = any(
                q.get("needs_faculty_edit")
                or q.get("status") == "flagged"
                or "[Needs Faculty" in str(q.get("question_text", ""))
                or "INSUFFICIENT" in str(q.get("question_text", "")).upper()
                for q in qs if isinstance(q, dict)
            )
            if not has_flagged and qs and all(q.get("status") == "approved" for q in qs if isinstance(q, dict)):
                has_approved_paper = True

    qp_data["is_approved"] = has_approved_paper
    aud_data["has_approved_paper"] = has_approved_paper

    if not has_approved_paper:
        qp_data["questions"] = []
        aud_data["question_rows"] = []
        aud_data["module_weights"] = []
        aud_data["bloom_weights"] = {}
        aud_data["total_marks"] = ""

    # Lambdas look the generator up at call time (module globals), so it can be patched/mocked.
    runners = {
        "aap": lambda: generate_aap_docx(copy.deepcopy(context)),
        "handbook": lambda: generate_handbook_docx(copy.deepcopy(context)),
        "detailed_syllabus": lambda: generate_detailed_syllabus_docx(copy.deepcopy(context)),
        "audit": lambda: generate_audit_docx(copy.deepcopy(aud_data)),
        "question_paper": lambda: generate_question_paper_docx(copy.deepcopy(qp_data)),
    }

    selected = set(only) if only else set(runners)
    previous = _load_previous_summary(code) if only else {}

    documents_by_key: Dict[str, Dict[str, Any]] = {}
    successful_files: Dict[str, str] = {}
    errors: Dict[str, str] = {}
    to_run: List[Tuple[str, Dict[str, Any], Path]] = []

    for key, number, _suffix, label in DOCUMENT_SPECS:
        filename = document_filename(
            code,
            key,
            exam_type=qp_data.get("exam_type"),
            version=qp_data.get("version"),
        )
        target = EXPORTS_DIR / filename
        entry: Dict[str, Any] = {
            "key": key, "number": number, "label": label, "filename": filename,
            "status": "failed", "reason": "", "error_type": None,
            "size_bytes": None, "size_label": "—",
        }

        if key == "question_paper" and not has_approved_paper:
            entry["status"] = "Not created: create and approve a paper in Question Paper Studio"
            entry["reason"] = "Question paper not created yet. Create and approve one in Question Paper Studio."
            entry["error_type"] = None
            if target.exists():
                try:
                    target.unlink()
                except OSError:
                    pass
            documents_by_key[key] = entry
            if progress_callback:
                try:
                    progress_callback(key, "failed", dict(entry))
                except Exception:
                    pass
            continue

        if key in selected:
            if target.exists():
                try:
                    target.unlink()  # never let a stale file masquerade as a fresh result
                except OSError:
                    pass
            to_run.append((key, entry, target))
        else:
            prev = previous.get(key)
            if target.exists() and (not prev or prev.get("status") == "generated"):
                entry["status"] = "generated"
                sz_b, sz_lbl = _file_size_info(target)
                entry["size_bytes"] = sz_b
                entry["size_label"] = sz_lbl
                successful_files[key] = str(target)
            else:
                entry["reason"] = (prev or {}).get("reason") or f"The {label} has not been generated yet."
                entry["error_type"] = (prev or {}).get("error_type")
                errors[key] = entry["reason"]
            documents_by_key[key] = entry
            if progress_callback:
                try:
                    progress_callback(key, "completed" if entry["status"] == "generated" else "failed", dict(entry))
                except Exception:
                    pass

    def _run_doc_task(task_key: str, task_entry: Dict[str, Any]) -> Tuple[str, Dict[str, Any], Optional[str], Optional[str]]:
        if progress_callback:
            try:
                progress_callback(task_key, "active", dict(task_entry))
            except Exception:
                pass
        try:
            doc_path = runners[task_key]()
            task_entry["status"] = "generated"
            sz_b, sz_lbl = _file_size_info(Path(doc_path))
            task_entry["size_bytes"] = sz_b
            task_entry["size_label"] = sz_lbl
            return task_key, task_entry, doc_path, None
        except Exception as e:
            _log_generation_failure(task_key, e)
            info = describe_generation_error(task_key, e)
            task_entry["reason"] = info["reason"]
            task_entry["error_type"] = info["type"]
            return task_key, task_entry, None, info["reason"]

    if len(to_run) > 1:
        with ThreadPoolExecutor(max_workers=min(5, len(to_run))) as pool:
            futures = {pool.submit(_run_doc_task, k, ent): k for k, ent, _t in to_run}
            for fut in as_completed(futures):
                r_key, r_entry, doc_path, err_reason = fut.result()
                documents_by_key[r_key] = r_entry
                if doc_path:
                    successful_files[r_key] = doc_path
                elif err_reason:
                    errors[r_key] = err_reason
                if progress_callback:
                    try:
                        progress_callback(r_key, "completed" if r_entry["status"] == "generated" else "failed", dict(r_entry))
                    except Exception:
                        pass
    elif len(to_run) == 1:
        k, ent, _t = to_run[0]
        r_key, r_entry, doc_path, err_reason = _run_doc_task(k, ent)
        documents_by_key[r_key] = r_entry
        if doc_path:
            successful_files[r_key] = doc_path
        elif err_reason:
            errors[r_key] = err_reason
        if progress_callback:
            try:
                progress_callback(r_key, "completed" if r_entry["status"] == "generated" else "failed", dict(r_entry))
            except Exception:
                pass

    documents = [documents_by_key[key] for key, _n, _s, _l in DOCUMENT_SPECS]

    if progress_callback:
        try:
            progress_callback("zip", "active", {"filename": f"{code}_VIT_Course_Documents.zip"})
        except Exception:
            pass

    zip_path = EXPORTS_DIR / f"{code}_VIT_Course_Documents.zip"
    failed_docs = [d for d in documents if d["status"] != "generated"]

    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for d in documents:
            if d["status"] == "generated" and Path(successful_files[d["key"]]).exists():
                zf.write(successful_files[d["key"]], arcname=d["filename"])
        if failed_docs:
            zf.writestr(NOTES_FILENAME, build_generation_notes(code, course_name, documents))

    zip_size_bytes, zip_size_label = _file_size_info(zip_path)
    if progress_callback:
        try:
            progress_callback(
                "zip",
                "completed" if successful_files else "failed",
                {"filename": zip_path.name, "size_bytes": zip_size_bytes, "size_label": zip_size_label},
            )
        except Exception:
            pass

    summary = {
        "course_code": code,
        "course_name": course_name,
        "total_requested": len(documents),
        "total_succeeded": len(successful_files),
        "total_failed": len(failed_docs),
        "zip_filename": zip_path.name,
        "zip_size_bytes": zip_size_bytes,
        "zip_size_label": zip_size_label,
    }
    try:
        _summary_path(code).write_text(json.dumps({"documents": documents, **summary}, indent=2), encoding="utf-8")
    except OSError as e:
        logger.warning(f"Could not persist generation summary for {code}: {e}")

    return {
        "zip_path": str(zip_path),
        "zip_filename": zip_path.name,
        "zip_size_bytes": zip_size_bytes or 0,
        "zip_size_label": zip_size_label,
        "files": successful_files,
        "successful_files": successful_files,
        "errors": errors,
        "documents": documents,
        "summary": summary,
        "status": "success" if not failed_docs else "partial",
        "bundle_ready": len(successful_files) > 0,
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
