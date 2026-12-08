"""
Phase 4 Export & Validation Service for Assignment Generator.

Handles:
- Deterministic per-student DOCX generation & version-aware hash/template caching
- Formula-injection-safe 3-sheet Personalisation_Bank.xlsx (openpyxl)
- Temp-file streamed ZIP archives (<CourseCode>_Assignment_Batch.zip + division ZIPs)
  with <= 60-character arcnames and zero-padded student numbers
- Strict full-vs-partial gating (MANIFEST.txt listing excluded items when partial)
- Serialized on-demand PDF rendering with Word COM lock, timeout & orphan WINWORD cleanup
- Strict export validator checking ZIP, DOCX internals, Excel parity & cross-student integrity
"""
from __future__ import annotations

import io
import logging
import os
import re
import subprocess
import tempfile
import threading
import time
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import docx
import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy.orm import Session

from app.core.paths import EXPORTS_DIR
from app.models.assignment import (
    AssignmentBatch,
    AssignmentDivision,
    AssignmentItem,
    AssignmentItemVersion,
)
from app.models.course import Course
from app.models.user import User
from app.services.assignment_content_validator import _norm_text, _value_matches_normalized
from app.services.assignment_docx_service import (
    TEMPLATE_VERSION,
    clean_docx_text,
    render_student_docx_bytes,
)
from app.services.assignment_grounding_service import (
    CourseGroundingPayload,
    extract_course_grounding,
)
from app.services.generators.base_generator import (
    render_docx_to_pdf,
    strip_xml_control_chars,
)

logger = logging.getLogger(__name__)

MAX_ZIP_ARCNAME_CHARS = 60
_WORD_COM_LOCK = threading.Lock()
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
_BANNED_DOCX_STRINGS = ("faculty to enter", "faculty to add", "{{", "todo:", "zero student pii")


class ExportNotReadyError(RuntimeError):
    """Raised with HTTP 409 when a complete export is requested for a partial/unready batch."""


class PdfConverterUnavailableError(RuntimeError):
    """Raised with HTTP 503 when neither LibreOffice nor Microsoft Word COM is available."""


class PdfRenderTimeoutError(RuntimeError):
    """Raised with HTTP 504 when Word COM / PDF conversion exceeds timeout."""


class ExportValidationError(RuntimeError):
    """Raised when built ZIP/Excel fails post-export integrity checks."""


def safe_excel_str(value: Any) -> str:
    """Strip XML control chars and neutralize Excel CSV/formula-injection prefixes."""
    s = strip_xml_control_chars(value)
    s = re.sub(r"\s+", " ", s).strip()
    if s and s[0] in _FORMULA_PREFIXES:
        return "'" + s
    return s


def _safe_course_prefix(course_code: Optional[str]) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9]+", "", str(course_code or "Course")).strip()
    return cleaned[:20] or "Course"


def zip_arcname_for_item(div_index: int, div_student_index: int, div_size: int, unit_label: str = "Student") -> str:
    """
    Build short, zero-padded, sortable DOCX arcname guaranteed <= 60 chars:
      Division_<k>/Division<k>_<Student|Group><pad>_Assignment.docx
    """
    pad_w = max(2, len(str(max(1, int(div_size)))))
    s_num = str(int(div_student_index)).zfill(pad_w)
    name = f"Division_{int(div_index)}/Division{int(div_index)}_{unit_label}{s_num}_Assignment.docx"
    if len(name) > MAX_ZIP_ARCNAME_CHARS:
        short_u = "G" if unit_label.lower() == "group" else "S"
        name = f"D{int(div_index)}/D{int(div_index)}_{short_u}{s_num}.docx"
    return name[:MAX_ZIP_ARCNAME_CHARS]


def _batch_cache_dir(batch_id: Any) -> Path:
    d = EXPORTS_DIR / "assign_cache" / str(batch_id)
    d.mkdir(parents=True, exist_ok=True)
    return d


def _version_row_for_item(
    db: Session,
    item: AssignmentItem,
    version_number: Optional[int] = None,
) -> AssignmentItemVersion:
    ver = int(version_number or item.current_version or 1)
    row = (
        db.query(AssignmentItemVersion)
        .filter(
            AssignmentItemVersion.item_id == item.id,
            AssignmentItemVersion.version == ver,
        )
        .first()
    )
    if not row or not isinstance(row.content, dict):
        if version_number is not None:
            raise LookupError(f"Version v{ver} content not found for {item.student_identifier}.")
        raise LookupError(f"Generated assignment content missing for {item.student_identifier}.")
    return row


def _extract_docx_all_text(doc: docx.Document) -> str:
    """Fast lxml text extraction across all paragraphs, tables, headers, and footers."""
    parts: List[str] = [" ".join(doc.element.body.itertext())]
    for sec in doc.sections:
        parts.append(" ".join(sec.header._element.itertext()))
        parts.append(" ".join(sec.footer._element.itertext()))
    return "\n".join(p for p in parts if p)


def get_or_render_student_docx_path(
    db: Session,
    *,
    batch: AssignmentBatch,
    item: AssignmentItem,
    version_number: Optional[int] = None,
    ver_row: Optional[AssignmentItemVersion] = None,
    owner: Optional[User] = None,
    course: Optional[Course] = None,
    grounding: Optional[CourseGroundingPayload] = None,
    division_name: Optional[str] = None,
    force_rerender: bool = False,
) -> Tuple[Path, int, str]:
    """
    Deterministically render (or load from hash+template cache) one student's DOCX on disk.
    Never calls the LLM. Returns `(docx_path, version_used, content_hash)`.
    """
    if ver_row is None:
        ver_row = _version_row_for_item(db, item, version_number=version_number)
    ver_num = int(ver_row.version)
    c_hash = str(ver_row.content_hash or item.content_hash or uuid.uuid4().hex[:12])[:16]

    cache_dir = _batch_cache_dir(batch.id)
    short_name = f"i{int(item.global_index):04d}_v{ver_num}_{c_hash[:10]}_{TEMPLATE_VERSION}.docx"
    out_path = cache_dir / short_name
    if out_path.exists() and out_path.stat().st_size > 1500 and not force_rerender:
        return out_path, ver_num, c_hash

    if owner is None:
        owner = db.get(User, batch.user_id)
    if course is None:
        course = db.get(Course, batch.course_id)
    if grounding is None and course is not None:
        _ex = dict(getattr(batch, "extra_options", None) or {})
        grounding = extract_course_grounding(
            db,
            course,
            module_scope=batch.module_scope,
            selected_modules=_ex.get("selected_modules"),
            selected_topics=_ex.get("selected_topics"),
        )

    if not division_name:
        div_obj = item.division or db.get(AssignmentDivision, item.division_id)
        division_name = div_obj.division_name if div_obj else item.student_identifier.split(" \u2013 ")[0]

    raw_bytes = render_student_docx_bytes(
        content=dict(ver_row.content),
        student_identifier=item.student_identifier,
        division_name=division_name,
        version_number=ver_num,
        institution_name=getattr(owner, "university_name", None),
        department_name=getattr(course, "department", None) or getattr(owner, "department", None),
        course_outcomes=grounding.course_outcomes if grounding else None,
        learning_outcomes=grounding.learning_outcomes if grounding else None,
        issue_date=batch.issue_date,
        deadline_date=batch.deadline_date,
    )
    tmp_path = cache_dir / f".tmp_{short_name}_{os.getpid()}"
    tmp_path.write_bytes(raw_bytes)
    os.replace(tmp_path, out_path)
    return out_path, ver_num, c_hash


def _list_winword_pids() -> set[int]:
    if os.name != "nt":
        return set()
    try:
        out = subprocess.check_output(
            ["tasklist", "/FI", "IMAGENAME eq WINWORD.EXE", "/FO", "CSV", "/NH"],
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=5,
        )
        pids: set[int] = set()
        for ln in out.splitlines():
            cols = [c.strip().strip('"') for c in ln.split(",")]
            if len(cols) >= 2 and cols[0].lower() == "winword.exe" and cols[1].isdigit():
                pids.add(int(cols[1]))
        return pids
    except Exception:
        return set()


def _kill_orphan_winword_pids(before_pids: set[int]) -> List[int]:
    if os.name != "nt":
        return []
    after = _list_winword_pids()
    spawned = sorted(after - before_pids)
    killed: List[int] = []
    for pid in spawned:
        try:
            subprocess.run(
                ["taskkill", "/F", "/PID", str(pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5,
                check=False,
            )
            killed.append(pid)
        except Exception:
            pass
    return killed


def get_or_render_student_pdf_path(
    db: Session,
    *,
    batch: AssignmentBatch,
    item: AssignmentItem,
    version_number: Optional[int] = None,
    timeout_s: int = 45,
    pdf_convert_fn: Optional[Callable[[Path, Path, int], Optional[Path]]] = None,
) -> Tuple[Path, int, str]:
    """
    Serialize Word COM / LibreOffice conversion to render one student's PDF on demand,
    caching by `(item, version, content_hash, TEMPLATE_VERSION)`.
    """
    docx_path, ver_num, c_hash = get_or_render_student_docx_path(
        db,
        batch=batch,
        item=item,
        version_number=version_number,
    )
    cache_dir = _batch_cache_dir(batch.id)
    pdf_path = cache_dir / f"i{int(item.global_index):04d}_v{ver_num}_{c_hash[:10]}_{TEMPLATE_VERSION}.pdf"
    if pdf_path.exists() and pdf_path.stat().st_size > 500:
        return pdf_path, ver_num, c_hash

    converter = pdf_convert_fn or (lambda src, dst, t: render_docx_to_pdf(src, dst, timeout_s=t))

    with _WORD_COM_LOCK:
        if pdf_path.exists() and pdf_path.stat().st_size > 500:
            return pdf_path, ver_num, c_hash
        before_pids = _list_winword_pids()
        tmp_pdf = cache_dir / f".tmp_pdf_{int(item.global_index):04d}_{ver_num}_{os.getpid()}.pdf"
        if tmp_pdf.exists():
            tmp_pdf.unlink(missing_ok=True)
        try:
            result = converter(docx_path, tmp_pdf, timeout_s)
        except subprocess.TimeoutExpired as exc:
            killed = _kill_orphan_winword_pids(before_pids)
            logger.warning("PDF render timed out for %s (killed WINWORD PIDs: %s)", item.student_identifier, killed)
            raise PdfRenderTimeoutError(
                f"PDF conversion timed out after {timeout_s}s for {item.student_identifier}. Try downloading DOCX instead."
            ) from exc
        except PdfRenderTimeoutError:
            _kill_orphan_winword_pids(before_pids)
            raise
        except Exception as exc:
            _kill_orphan_winword_pids(before_pids)
            raise PdfConverterUnavailableError(f"PDF conversion failed: {exc}") from exc
        finally:
            leftovers = _kill_orphan_winword_pids(before_pids)
            if leftovers:
                logger.info("Cleaned up orphan WINWORD PID(s): %s", leftovers)

        if result is None or not Path(result).exists() or Path(result).stat().st_size < 500:
            raise PdfConverterUnavailableError(
                "No local PDF converter (Microsoft Word or LibreOffice) could render this PDF. Download the DOCX instead."
            )
        os.replace(result, pdf_path)

    return pdf_path, ver_num, c_hash


def _apply_sheet_header_style(ws, ncols: int) -> None:
    hdr_fill = PatternFill("solid", fgColor="1F3864")
    hdr_font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
    for ci in range(1, ncols + 1):
        cell = ws.cell(row=1, column=ci)
        cell.fill = hdr_fill
        cell.font = hdr_font
        cell.alignment = Alignment(vertical="center", horizontal="left", wrap_text=True)
    ws.row_dimensions[1].height = 24
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(ncols)}{max(1, ws.max_row)}"


def _fit_column_widths(ws, min_w: int = 14, max_w: int = 38) -> None:
    for col in ws.columns:
        max_len = 0
        col_letter = get_column_letter(col[0].column)
        for cell in col:
            val = str(cell.value or "")
            max_len = max(max_len, len(val))
        ws.column_dimensions[col_letter].width = max(min_w, min(max_w, max_len + 4))


def _write_safe_cell(ws, row: int, col: int, val: Any, *, bold: bool = False) -> None:
    cell = ws.cell(row=row, column=col)
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        cell.value = val
    else:
        txt = safe_excel_str(val)
        cell.value = txt
        cell.data_type = "s"
        cell.number_format = "@"
    if bold:
        cell.font = Font(name="Calibri", size=10, bold=True)
    else:
        cell.font = Font(name="Calibri", size=10)
    cell.alignment = Alignment(vertical="top", wrap_text=True)


def build_personalisation_bank_excel(
    db: Session,
    *,
    batch: AssignmentBatch,
    items: Sequence[AssignmentItem],
    divisions: Sequence[AssignmentDivision],
    arcname_by_item_id: Dict[str, str],
    out_xlsx_path: Path,
    course: Optional[Course] = None,
    is_partial: bool = False,
) -> Path:
    """
    Build formula-injection-safe 3-sheet Personalisation Bank workbook:
      1. Personalisation Bank (Roll No & Name blank; dimensions; Status; Version; File name)
      2. Batch Summary (metadata, seed, divisions, validation & counts)
      3. Version History (every AssignmentItemVersion snapshot)
    """
    wb = openpyxl.Workbook()
    div_by_id = {d.id: d for d in divisions}
    design = dict(batch.design_json or {})
    dims = [str(d.get("name") or "") for d in (design.get("dimensions") or []) if isinstance(d, dict) and d.get("name")]
    if not dims:
        for it in items:
            if isinstance(it.tuple_json, dict) and it.tuple_json:
                dims = list(it.tuple_json.keys())
                break

    # Sheet 1: Personalisation Bank
    ws1 = wb.active
    ws1.title = "Personalisation Bank"
    headers1 = ["Division", "Student ID", "Roll No", "Name", *dims, "Status", "Version", "File name"]
    for ci, h in enumerate(headers1, start=1):
        ws1.cell(row=1, column=ci, value=safe_excel_str(h))

    for ri, it in enumerate(items, start=2):
        div_obj = div_by_id.get(it.division_id)
        div_name = div_obj.division_name if div_obj else it.student_identifier.split(" \u2013 ")[0]
        tup = dict(it.tuple_json or {})
        arc = arcname_by_item_id.get(str(it.id), "EXCLUDED (see MANIFEST.txt)" if is_partial else "")
        row_vals: List[Any] = [
            div_name,
            it.student_identifier,
            "",  # Blank Roll No (app never stores student PII)
            "",  # Blank Name (app never stores student PII)
            *[tup.get(d, "") for d in dims],
            it.status,
            int(it.current_version or 1),
            arc,
        ]
        for ci, val in enumerate(row_vals, start=1):
            _write_safe_cell(ws1, ri, ci, val)
    _apply_sheet_header_style(ws1, len(headers1))
    _fit_column_widths(ws1)
    ws1.column_dimensions["C"].width = 18
    ws1.column_dimensions["D"].width = 24

    # Sheet 2: Batch Summary
    ws2 = wb.create_sheet("Batch Summary")
    ws2.cell(row=1, column=1, value="Field")
    ws2.cell(row=1, column=2, value="Value")
    if course is None:
        course = db.get(Course, batch.course_id)
    val_rep = dict(batch.content_validation_report or {})
    sum_rep = dict(val_rep.get("summary") or {})
    div_desc = ", ".join(f"{d.division_name}: {d.student_count}" for d in divisions)
    summary_rows = [
        ("Course Code", getattr(course, "course_code", "") or ""),
        ("Course Name", getattr(course, "course_name", "") or ""),
        ("Semester / Program", f"Sem {getattr(course, 'semester', '')} | {getattr(course, 'program', '') or ''}"),
        ("Assignment Title", batch.title),
        ("Mode", batch.mode),
        ("Total Marks", int(batch.total_marks or 0)),
        ("Duration", batch.duration),
        ("Divisions & Counts", div_desc),
        ("Total Students", int(batch.total_students or len(items))),
        ("Allocator Seed", int(batch.allocator_seed)),
        ("Design Version", int(batch.design_version or 1)),
        ("Batch Status", batch.status),
        ("Export Scope", "Partial (ready items only)" if is_partial else "Complete cohort"),
        ("Ready / Needs Attention / Failed", f"{sum_rep.get('ready', 0)} / {sum_rep.get('needs_attention', 0)} / {sum_rep.get('failed', 0)}"),
        ("Content Validation Status", val_rep.get("status_label") or batch.status),
        ("Max Personal Jaccard Similarity", str(sum_rep.get("max_pairwise_similarity") or "—")),
        ("Template Version", TEMPLATE_VERSION),
        ("Exported At (UTC)", datetime.now(timezone.utc).isoformat()),
    ]
    for ri, (k, v) in enumerate(summary_rows, start=2):
        _write_safe_cell(ws2, ri, 1, k, bold=True)
        _write_safe_cell(ws2, ri, 2, v)
    _apply_sheet_header_style(ws2, 2)
    _fit_column_widths(ws2, min_w=24, max_w=64)

    # Sheet 3: Version History
    ws3 = wb.create_sheet("Version History")
    headers3 = ["Student ID", "Version", "Created (UTC)", "Reason", "Tuple", *dims]
    for ci, h in enumerate(headers3, start=1):
        ws3.cell(row=1, column=ci, value=safe_excel_str(h))

    item_ids = [it.id for it in items]
    item_by_id = {it.id: it for it in items}
    ver_rows: List[AssignmentItemVersion] = []
    if item_ids:
        all_vers = (
            db.query(AssignmentItemVersion)
            .filter(AssignmentItemVersion.item_id.in_(item_ids))
            .all()
        )
        ver_rows = sorted(
            all_vers,
            key=lambda v: (int(item_by_id[v.item_id].global_index), int(v.version)),
        )
    for ri, vr in enumerate(ver_rows, start=2):
        it_ref = item_by_id.get(vr.item_id)
        vtup = dict(vr.tuple_json or {})
        created_s = vr.created_at.isoformat() if vr.created_at else ""
        tup_str = "; ".join(f"{k}: {v}" for k, v in vtup.items())
        rvals: List[Any] = [
            it_ref.student_identifier if it_ref else "",
            f"v{int(vr.version)}",
            created_s,
            vr.created_by_action or "initial_allocation",
            tup_str,
            *[vtup.get(d, "") for d in dims],
        ]
        for ci, val in enumerate(rvals, start=1):
            _write_safe_cell(ws3, ri, ci, val)
    _apply_sheet_header_style(ws3, len(headers3))
    _fit_column_widths(ws3)

    out_xlsx_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_xlsx = out_xlsx_path.with_suffix(".xlsx.tmp")
    wb.save(str(tmp_xlsx))
    os.replace(tmp_xlsx, out_xlsx_path)
    return out_xlsx_path


def validate_batch_export(
    *,
    batch: AssignmentBatch,
    zip_path: Path,
    xlsx_path: Path,
    expected_items: Sequence[AssignmentItem],
    all_items: Sequence[AssignmentItem],
    divisions: Sequence[AssignmentDivision],
    arcname_by_item_id: Dict[str, str],
    is_partial: bool,
    excluded_items: Sequence[AssignmentItem],
) -> Dict[str, Any]:
    """
    Strict code-level verification of exported ZIP + DOCX + Excel against PostgreSQL state.
    Verifies filenames, zero-padding, <=60 char paths, per-division counts, DOCX parse + ID + tuple fidelity +
    header/footer + no banned placeholders, and Excel 3-sheet + blank Roll No/Name + DB tuple parity.
    """
    div_by_id = {d.id: d for d in divisions}
    issues: List[str] = []

    if not zip_path.exists():
        raise ExportValidationError(f"ZIP file missing: {zip_path}")
    if not xlsx_path.exists():
        raise ExportValidationError(f"Excel file missing: {xlsx_path}")

    # 1. Inspect ZIP archive structure and entries
    with zipfile.ZipFile(zip_path, "r") as zf:
        bad_crc = zf.testzip()
        if bad_crc:
            issues.append(f"Corrupt ZIP entry CRC failure: {bad_crc}")
        names = zf.namelist()
        if len(names) != len(set(names)):
            issues.append("Duplicate entries inside ZIP archive.")

        expected_docx_set = {arcname_by_item_id[str(it.id)] for it in expected_items}
        expected_all = set(expected_docx_set) | {"Personalisation_Bank.xlsx"}
        if is_partial:
            expected_all.add("MANIFEST.txt")

        actual_set = set(names)
        missing_entries = sorted(expected_all - actual_set)
        extra_entries = sorted(actual_set - expected_all)
        if missing_entries:
            issues.append(f"Missing ZIP entries ({len(missing_entries)}): {missing_entries[:5]}")
        if extra_entries:
            issues.append(f"Unexpected ZIP entries ({len(extra_entries)}): {extra_entries[:5]}")

        long_paths = [n for n in names if len(n) > MAX_ZIP_ARCNAME_CHARS]
        if long_paths:
            issues.append(f"ZIP entry exceeds {MAX_ZIP_ARCNAME_CHARS} chars: {long_paths[:3]}")

        # Check MANIFEST.txt when partial
        if is_partial and "MANIFEST.txt" in actual_set:
            manifest_txt = zf.read("MANIFEST.txt").decode("utf-8", errors="replace")
            for ex in excluded_items:
                if ex.student_identifier not in manifest_txt:
                    issues.append(f"MANIFEST.txt omitted excluded student '{ex.student_identifier}'")

        # Check division counts match expected items per division
        div_expected_cnt: Dict[int, int] = {}
        for it in expected_items:
            d_obj = div_by_id.get(it.division_id)
            d_idx = int(d_obj.division_index if d_obj else 1)
            div_expected_cnt[d_idx] = div_expected_cnt.get(d_idx, 0) + 1
        div_actual_cnt: Dict[int, int] = {}
        for it in expected_items:
            d_obj = div_by_id.get(it.division_id)
            d_idx = int(d_obj.division_index if d_obj else 1)
            arc = arcname_by_item_id[str(it.id)]
            if arc in actual_set:
                div_actual_cnt[d_idx] = div_actual_cnt.get(d_idx, 0) + 1
        if div_actual_cnt != div_expected_cnt:
            issues.append(f"Division counts mismatch: actual={div_actual_cnt} vs expected={div_expected_cnt}")

        # Open EVERY DOCX inside ZIP with python-docx & validate ID, tuple, header/footer & placeholders
        other_sids_norm = {_norm_text(str(it.student_identifier)): str(it.student_identifier) for it in all_items if getattr(it, "student_identifier", None)}
        # Precompile word-bounded alternations (chunks of 250) so N=1000 checks run in O(doc) & 'student 1' never matches 'student 10'
        _ns_list = sorted(other_sids_norm.keys(), key=len, reverse=True)
        _sid_res = [
            re.compile(r"\b(?:" + "|".join(re.escape(ns) for ns in _ns_list[k : k + 250]) + r")\b")
            for k in range(0, len(_ns_list), 250)
            if _ns_list[k : k + 250]
        ]
        for it in expected_items:
            arc = arcname_by_item_id[str(it.id)]
            if arc not in actual_set:
                continue
            try:
                raw_docx = zf.read(arc)
                doc = docx.Document(io.BytesIO(raw_docx))
                full_txt = _extract_docx_all_text(doc)
            except Exception as exc:
                issues.append(f"{arc}: failed python-docx open ({exc})")
                continue

            low_full = full_txt.lower()
            norm_full = _norm_text(full_txt)
            sid = str(it.student_identifier)
            norm_sid = _norm_text(sid)
            if not re.search(rf"\b{re.escape(norm_sid)}\b", norm_full):
                issues.append(f"{arc}: missing student_identifier '{sid}' inside document")

            # Verify header/footer carry student identifier
            hf_blob = " ".join(
                [p.text for s in doc.sections for p in list(s.header.paragraphs) + list(s.footer.paragraphs)]
            )
            if not re.search(rf"\b{re.escape(norm_sid)}\b", _norm_text(hf_blob)):
                issues.append(f"{arc}: student_identifier '{sid}' missing from header/footer")

            # Cross-student leak / swapped-DOCX detection (word-bounded O(doc))
            leaked_osid = None
            for _pat in _sid_res:
                for m_str in _pat.findall(norm_full):
                    if m_str != norm_sid:
                        leaked_osid = other_sids_norm.get(m_str, m_str)
                        break
                if leaked_osid:
                    break
            if leaked_osid:
                issues.append(f"{arc}: contains wrong student identifier '{leaked_osid}' (possible swapped DOCX)")

            # Verify every assigned tuple dimension key+value appears inside DOCX (structured box + narrative)
            for dk, dv in (it.tuple_json or {}).items():
                dv_s = clean_docx_text(dv)
                if not dv_s:
                    continue
                norm_dv = _norm_text(dv_s)
                if norm_dv not in norm_full and not _value_matches_normalized(dv_s, norm_full, low_full):
                    issues.append(f"{arc}: missing tuple dimension '{dk}={dv}'")

            # Check banned placeholder leaks
            for b_pat in _BANNED_DOCX_STRINGS:
                if b_pat in low_full:
                    issues.append(f"{arc}: leaked banned placeholder '{b_pat}'")

    # 2. Validate Excel Personalisation_Bank.xlsx against DB
    try:
        wb = openpyxl.load_workbook(str(xlsx_path), data_only=False)
        req_sheets = ["Personalisation Bank", "Batch Summary", "Version History"]
        for sn in req_sheets:
            if sn not in wb.sheetnames:
                issues.append(f"Excel missing sheet '{sn}'")
        if "Personalisation Bank" in wb.sheetnames:
            ws1 = wb["Personalisation Bank"]
            excel_rows = list(ws1.iter_rows(min_row=2, values_only=True))
            if len(excel_rows) != len(all_items):
                issues.append(f"Excel row count {len(excel_rows)} != DB count {len(all_items)}")
            headers = [str(c or "") for c in next(ws1.iter_rows(min_row=1, max_row=1, values_only=True))]
            col_idx = {h: i for i, h in enumerate(headers)}
            for idx, it in enumerate(all_items):
                if idx >= len(excel_rows):
                    break
                row_t = excel_rows[idx]
                ex_sid = str(row_t[col_idx["Student ID"]] or "")
                if ex_sid != it.student_identifier:
                    issues.append(f"Excel row {idx+2}: Student ID '{ex_sid}' != '{it.student_identifier}'")
                if str(row_t[col_idx["Roll No"]] or "").strip() or str(row_t[col_idx["Name"]] or "").strip():
                    issues.append(f"Excel row {idx+2}: Roll No/Name must stay blank")
                ex_ver = int(row_t[col_idx["Version"]] or 0)
                if ex_ver != int(it.current_version or 1):
                    issues.append(f"Excel row {idx+2}: Version {ex_ver} != DB v{it.current_version}")
                for dk, dv in (it.tuple_json or {}).items():
                    if dk in col_idx:
                        raw_cell = str(row_t[col_idx[dk]] or "")
                        clean_cell = raw_cell[1:] if raw_cell.startswith("'") else raw_cell
                        if _norm_text(clean_cell) != _norm_text(str(dv)):
                            issues.append(f"Excel row {idx+2}: dim '{dk}' mismatch ('{clean_cell}' vs '{dv}')")
                if str(it.id) in arcname_by_item_id:
                    ex_fn = str(row_t[col_idx["File name"]] or "")
                    if ex_fn != arcname_by_item_id[str(it.id)]:
                        issues.append(f"Excel row {idx+2}: File name '{ex_fn}' != '{arcname_by_item_id[str(it.id)]}'")
        if "Version History" in wb.sheetnames:
            ws3 = wb["Version History"]
            ver_rows_x = list(ws3.iter_rows(min_row=2, values_only=True))
            if len(ver_rows_x) < len(all_items):
                issues.append(f"Version History row count {len(ver_rows_x)} < cohort {len(all_items)}")
    except Exception as exc:
        issues.append(f"Excel validation failed: {exc}")

    passed = len(issues) == 0
    return {
        "valid": passed,
        "status": "pass" if passed else "fail",
        "checked_docx_count": len(expected_items),
        "total_cohort_count": len(all_items),
        "is_partial": is_partial,
        "excluded_count": len(excluded_items),
        "issues_count": len(issues),
        "issues": issues[:20],
        "validated_at": datetime.now(timezone.utc).isoformat(),
    }


def build_batch_export_bundle(
    db: Session,
    *,
    batch: AssignmentBatch,
    partial: bool = False,
    progress_cb: Optional[Callable[[int, str], None]] = None,
) -> Dict[str, Any]:
    """
    Build streamed temp-file Batch ZIP + Per-Division ZIPs + Personalisation_Bank.xlsx,
    run strict export validation, and persist `export_validation_report` + `export_metadata` on batch.
    """
    items = (
        db.query(AssignmentItem)
        .filter(AssignmentItem.batch_id == batch.id)
        .order_by(AssignmentItem.global_index.asc())
        .all()
    )
    divisions = (
        db.query(AssignmentDivision)
        .filter(AssignmentDivision.batch_id == batch.id)
        .order_by(AssignmentDivision.division_index.asc())
        .all()
    )
    if not items:
        raise ExportNotReadyError("No allocated items exist for this batch yet.")

    ready_items = [it for it in items if it.status == "ready" and isinstance(it.content_json, dict)]
    excluded_items = [it for it in items if not (it.status == "ready" and isinstance(it.content_json, dict))]

    if excluded_items and not partial:
        raise ExportNotReadyError(
            f"Full batch export blocked: {len(ready_items)}/{len(items)} ready ({len(excluded_items)} incomplete/needs_attention). "
            "Use 'Download ready items only' for a partial export with MANIFEST.txt."
        )
    if not ready_items:
        raise ExportNotReadyError("No ready student assignments exist to export.")

    is_partial_export = bool(excluded_items)
    course = db.get(Course, batch.course_id)
    owner = db.get(User, batch.user_id)
    extra_opts = dict(getattr(batch, "extra_options", None) or {})
    grounding = (
        extract_course_grounding(
            db,
            course,
            module_scope=batch.module_scope,
            selected_modules=extra_opts.get("selected_modules"),
            selected_topics=extra_opts.get("selected_topics"),
        )
        if course
        else None
    )
    div_by_id = {d.id: d for d in divisions}
    unit_lbl = "Group" if bool((batch.design_json or {}).get("is_group_mode") or extra_opts.get("is_group_mode")) else "Student"

    arcname_by_item_id: Dict[str, str] = {}
    for it in ready_items:
        div_obj = div_by_id.get(it.division_id)
        div_idx = int(div_obj.division_index if div_obj else 1)
        div_sz = int(div_obj.student_count if div_obj else len(ready_items))
        arcname_by_item_id[str(it.id)] = zip_arcname_for_item(div_idx, it.division_student_index, div_sz, unit_label=unit_lbl)

    cache_dir = _batch_cache_dir(batch.id)
    scope_tag = "partial" if is_partial_export else "full"
    course_prefix = _safe_course_prefix(getattr(course, "course_code", None))
    zip_download_name = (
        f"{course_prefix}_Assignment_Batch_Partial.zip"
        if is_partial_export
        else f"{course_prefix}_Assignment_Batch.zip"
    )
    xlsx_path = cache_dir / f"Personalisation_Bank_{scope_tag}_v{int(batch.design_version or 1)}.xlsx"
    zip_path = cache_dir / f"batch_{scope_tag}_v{int(batch.design_version or 1)}.zip"

    # Build Excel first cleanly
    build_personalisation_bank_excel(
        db,
        batch=batch,
        items=items,
        divisions=divisions,
        arcname_by_item_id=arcname_by_item_id,
        out_xlsx_path=xlsx_path,
        course=course,
        is_partial=is_partial_export,
    )

    manifest_text = ""
    if is_partial_export:
        mlines = [
            f"PARTIAL ASSIGNMENT EXPORT MANIFEST — {course_prefix} ({batch.title})",
            f"Generated At (UTC): {datetime.now(timezone.utc).isoformat()}",
            f"Included Ready Students: {len(ready_items)} / {len(items)}",
            f"Excluded Students: {len(excluded_items)}",
            "",
            "EXCLUDED STUDENT IDENTIFIERS AND REASONS:",
        ]
        for ex in excluded_items:
            reason = ex.error or f"Status is '{ex.status}'"
            mlines.append(f"- {ex.student_identifier} | status={ex.status} | reason={reason}")
        manifest_text = "\n".join(mlines)

    # Stream DOCXs directly into temp ZIPs (main cohort ZIP + per-division ZIPs)
    div_zip_handles: Dict[int, Tuple[Path, Path, zipfile.ZipFile]] = {}
    tmp_main = cache_dir / f".tmp_main_{os.getpid()}_{time.time_ns()}.zip"
    try:
        for d in divisions:
            d_idx = int(d.division_index)
            final_dzip = cache_dir / f"div_{d_idx}_{scope_tag}_v{int(batch.design_version or 1)}.zip"
            tmp_dzip = cache_dir / f".tmp_d{d_idx}_{os.getpid()}_{time.time_ns()}.zip"
            dzf = zipfile.ZipFile(tmp_dzip, "w", compression=zipfile.ZIP_DEFLATED)
            dzf.write(xlsx_path, arcname="Personalisation_Bank.xlsx")
            if is_partial_export:
                dzf.writestr("MANIFEST.txt", manifest_text)
            div_zip_handles[d_idx] = (final_dzip, tmp_dzip, dzf)

        with zipfile.ZipFile(tmp_main, "w", compression=zipfile.ZIP_DEFLATED) as main_zf:
            main_zf.write(xlsx_path, arcname="Personalisation_Bank.xlsx")
            if is_partial_export:
                main_zf.writestr("MANIFEST.txt", manifest_text)

            # Bulk-load latest AssignmentItemVersion rows to avoid N SQL round-trips during N=1000 packaging
            ver_by_key: Dict[Tuple[Any, int], AssignmentItemVersion] = {}
            ready_ids = [it.id for it in ready_items]
            if ready_ids:
                for vr in db.query(AssignmentItemVersion).filter(AssignmentItemVersion.item_id.in_(ready_ids)).all():
                    ver_by_key[(vr.item_id, int(vr.version))] = vr

            total_r = len(ready_items)
            for idx, it in enumerate(ready_items, start=1):
                div_obj = div_by_id.get(it.division_id)
                cur_v = int(it.current_version or 1)
                docx_path, _, _ = get_or_render_student_docx_path(
                    db,
                    batch=batch,
                    item=it,
                    ver_row=ver_by_key.get((it.id, cur_v)),
                    owner=owner,
                    course=course,
                    grounding=grounding,
                    division_name=div_obj.division_name if div_obj else None,
                )
                arc = arcname_by_item_id[str(it.id)]
                main_zf.write(docx_path, arcname=arc)
                d_idx = int(div_obj.division_index if div_obj else 1)
                if d_idx in div_zip_handles:
                    div_zip_handles[d_idx][2].write(docx_path, arcname=arc)
                if progress_cb and (idx % 10 == 0 or idx == total_r):
                    pct = 15 + int(70 * idx / max(1, total_r))
                    progress_cb(pct, f"Packaging DOCX {idx}/{total_r} into streamed ZIP...")

        for _, tmp_dzip, dzf in div_zip_handles.values():
            dzf.close()
        os.replace(tmp_main, zip_path)
        for final_dzip, tmp_dzip, _ in div_zip_handles.values():
            os.replace(tmp_dzip, final_dzip)
    finally:
        for _, tmp_dzip, dzf in div_zip_handles.values():
            try:
                dzf.close()
            except Exception:
                pass
            if tmp_dzip.exists():
                tmp_dzip.unlink(missing_ok=True)
        if tmp_main.exists():
            tmp_main.unlink(missing_ok=True)

    if progress_cb:
        progress_cb(90, "Validating exported ZIP, DOCX internals & Excel parity...")

    export_val = validate_batch_export(
        batch=batch,
        zip_path=zip_path,
        xlsx_path=xlsx_path,
        expected_items=ready_items,
        all_items=items,
        divisions=divisions,
        arcname_by_item_id=arcname_by_item_id,
        is_partial=is_partial_export,
        excluded_items=excluded_items,
    )
    if not export_val["valid"]:
        batch.export_validation_report = export_val
        db.commit()
        raise ExportValidationError(f"Export validation failed: {'; '.join(export_val['issues'][:3])}")

    if progress_cb:
        progress_cb(95, "Building & validating DAV-style cohort Assignment Sheet...")

    from app.services.assignment_sheet_service import get_or_build_assignment_sheet

    sheet_res = get_or_build_assignment_sheet(db, batch=batch)
    export_val["sheet_validation"] = sheet_res["sheet_validation"]
    batch.export_validation_report = export_val

    div_meta = []
    for d in divisions:
        d_idx = int(d.division_index)
        d_path = cache_dir / f"div_{d_idx}_{scope_tag}_v{int(batch.design_version or 1)}.zip"
        d_ready = sum(
            1 for it in ready_items if div_by_id.get(it.division_id) and div_by_id[it.division_id].division_index == d_idx
        )
        d_name_dl = (
            f"{course_prefix}_Division_{d_idx}_Assignments_Partial.zip"
            if is_partial_export
            else f"{course_prefix}_Division_{d_idx}_Assignments.zip"
        )
        div_meta.append(
            {
                "division_index": d_idx,
                "division_name": d.division_name,
                "student_count": d.student_count,
                "ready_count": d_ready,
                "filename": d_name_dl,
                "path": str(d_path),
                "size_bytes": d_path.stat().st_size if d_path.exists() else 0,
            }
        )

    meta = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "template_version": TEMPLATE_VERSION,
        "design_version": int(batch.design_version or 1),
        "is_partial": is_partial_export,
        "included_count": len(ready_items),
        "excluded_count": len(excluded_items),
        "excluded_students": [
            {"student_identifier": ex.student_identifier, "status": ex.status, "reason": ex.error or ""}
            for ex in excluded_items
        ],
        "zip_filename": zip_download_name,
        "zip_path": str(zip_path),
        "zip_size_bytes": zip_path.stat().st_size,
        "excel_filename": f"{course_prefix}_Personalisation_Bank.xlsx",
        "excel_path": str(xlsx_path),
        "excel_size_bytes": xlsx_path.stat().st_size,
        "sheet_download_name": sheet_res["sheet_download_name"],
        "sheet_path": sheet_res["sheet_path"],
        "sheet_size_bytes": sheet_res["sheet_size_bytes"],
        "divisions": div_meta,
        "pdf_converter_available": bool(_has_pdf_converter()),
    }
    batch.export_metadata = meta
    db.commit()
    db.refresh(batch)
    return meta


def _has_pdf_converter() -> bool:
    import shutil
    if shutil.which("soffice") or shutil.which("libreoffice"):
        return True
    if os.name == "nt":
        for cand in (
            r"C:\Program Files\Microsoft Office\root\Office16\WINWORD.EXE",
            r"C:\Program Files (x86)\Microsoft Office\root\Office16\WINWORD.EXE",
            r"C:\Program Files\LibreOffice\program\soffice.exe",
            r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
        ):
            if os.path.exists(cand):
                return True
        if shutil.which("winword"):
            return True
    return False


def build_division_pdf_zip(
    db: Session,
    *,
    batch: AssignmentBatch,
    division_index: int,
    partial: bool = False,
    progress_cb: Optional[Callable[[int, str], None]] = None,
) -> Dict[str, Any]:
    """Optional slow background job rendering one division's PDFs cleanly via serialized converter."""
    if not _has_pdf_converter():
        raise PdfConverterUnavailableError("No local PDF converter (Word COM / LibreOffice) is available.")

    divisions = (
        db.query(AssignmentDivision)
        .filter(AssignmentDivision.batch_id == batch.id)
        .order_by(AssignmentDivision.division_index.asc())
        .all()
    )
    div_obj = next((d for d in divisions if int(d.division_index) == int(division_index)), None)
    if not div_obj:
        raise LookupError(f"Division {division_index} not found.")

    items = (
        db.query(AssignmentItem)
        .filter(AssignmentItem.batch_id == batch.id, AssignmentItem.division_id == div_obj.id)
        .order_by(AssignmentItem.division_student_index.asc())
        .all()
    )
    ready = [it for it in items if it.status == "ready" and isinstance(it.content_json, dict)]
    if len(ready) < len(items) and not partial:
        raise ExportNotReadyError("Division contains unready students; pass partial=true to export ready PDFs only.")
    if not ready:
        raise ExportNotReadyError("No ready items in this division.")

    course = db.get(Course, batch.course_id)
    prefix = _safe_course_prefix(getattr(course, "course_code", None))
    cache_dir = _batch_cache_dir(batch.id)
    out_zip = cache_dir / f"div_{division_index}_pdf_v{int(batch.design_version or 1)}.zip"
    tmp_zip = out_zip.with_suffix(".zip.tmp")

    pad_w = max(2, len(str(max(1, div_obj.student_count))))
    with zipfile.ZipFile(tmp_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for i, it in enumerate(ready, start=1):
            pdf_p, _, _ = get_or_render_student_pdf_path(db, batch=batch, item=it)
            arc = f"Division_{division_index}/Division{division_index}_Student{str(it.division_student_index).zfill(pad_w)}.pdf"
            zf.write(pdf_p, arcname=arc[:MAX_ZIP_ARCNAME_CHARS])
            if progress_cb:
                progress_cb(10 + int(85 * i / len(ready)), f"Rendered PDF {i}/{len(ready)} ({it.student_identifier})...")
    os.replace(tmp_zip, out_zip)
    return {
        "division_index": division_index,
        "filename": f"{prefix}_Division_{division_index}_PDFs.zip",
        "path": str(out_zip),
        "size_bytes": out_zip.stat().st_size,
        "pdf_count": len(ready),
    }
