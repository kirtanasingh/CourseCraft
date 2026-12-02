import copy
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import docx
from docx.table import Table

from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from app.services.generators.base_generator import (
    prepare_document_from_template,
    set_cell_text,
    set_cell_hyperlink,
    add_hyperlink,
    is_valid_http_url,
    extract_first_url,
    friendly_link_label,
    clone_table_row,
    insert_cloned_row_after,
    remove_row,
    trim_table_columns,
    unique_cells,
    replace_in_paragraph,
    scrub_template_residuals,
    get_canonical_modules,
    parse_textbook_citation,
    is_uploaded_notes_or_test_file,
    deduplicate_course_code,
    get_shared_mapping_data,
    get_shared_co_matrices,
    sanitize_document_text,
    get_canonical_course_books,
    generate_consolidated_lesson_plan_data,
    generate_annexure_lo_data,
    generate_rubrics_data,
    generate_mse_ese_tables_data,
    generate_assignments_data,
    generate_practicals_data,
    generate_tests_data,
    generate_module_real_life_scenarios,
    format_course_code_name_list,
)
from app.services.external_verifier_service import enrich_research_paper


def _resize_simple_rubric_table(table: Table, target_cols: int) -> None:
    """Cleanly adjusts a rubric table (e.g. Theory ISA 3x13 -> 3x8, Practical ISA 3x13 -> 3x12)
    by removing trailing cells beyond `target_cols`, updating <w:tblGrid>, and setting
    Row 0's horizontal merge (`gridSpan`) cleanly so Word/LibreOffice render zero orphan columns.
    """
    tbl = table._tbl
    # Trim tblGrid columns
    tbl_grid = tbl.find(qn("w:tblGrid"))
    if tbl_grid is not None:
        grid_cols = tbl_grid.findall(qn("w:gridCol"))
        for extra_gc in grid_cols[target_cols:]:
            tbl_grid.remove(extra_gc)

    for r_idx, tr in enumerate(tbl.findall(qn("w:tr"))):
        tcs = tr.findall(qn("w:tc"))
        if r_idx == 0:
            # Keep single merged header banner spanning all target_cols
            for extra_tc in tcs[1:]:
                tr.remove(extra_tc)
            if tcs:
                tcPr = tcs[0].find(qn("w:tcPr"))
                if tcPr is None:
                    tcPr = OxmlElement("w:tcPr")
                    tcs[0].insert(0, tcPr)
                gs = tcPr.find(qn("w:gridSpan"))
                if gs is None:
                    gs = OxmlElement("w:gridSpan")
                    tcPr.append(gs)
                gs.set(qn("w:val"), str(target_cols))
        else:
            # Strip any horizontal spans and keep exactly target_cols independent cells
            for extra_tc in tcs[target_cols:]:
                tr.remove(extra_tc)
            for tc in tr.findall(qn("w:tc")):
                tcPr = tc.find(qn("w:tcPr"))
                if tcPr is not None:
                    gs = tcPr.find(qn("w:gridSpan"))
                    if gs is not None:
                        tcPr.remove(gs)


def _allow_row_auto_height(row: Any) -> None:
    """Ensures a table row grows vertically for detailed multi-line text without clipping."""
    trPr = row._tr.find(qn("w:trPr"))
    if trPr is not None:
        for tr_h in trPr.findall(qn("w:trHeight")):
            if tr_h.get(qn("w:hRule")) == "exact":
                tr_h.set(qn("w:hRule"), "atLeast")


def _clean_faculty_name(course: Dict[str, Any], context: Dict[str, Any]) -> str:
    """Returns real faculty name when available, or '' when missing (never invents sample names)."""
    raw = (
        course.get("faculty_name")
        or course.get("faculty_list")
        or context.get("faculty_name")
        or ""
    )
    s = str(raw).strip()
    if s.lower() in ("", "course faculty", "faculty member", "na", "none", "n/a"):
        return ""
    return s


def _normalize_office_hours_list(raw: Any) -> List[Dict[str, str]]:
    """Normalizes office hours into a list of non-empty {division, day, time, venue} dicts."""
    if not raw:
        return []
    items = [raw] if isinstance(raw, dict) else (raw if isinstance(raw, list) else [])
    out: List[Dict[str, str]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        div = str(item.get("division") or "").strip()
        day = str(item.get("day") or "").strip()
        tm = str(item.get("time") or "").strip()
        ven = str(item.get("venue") or "").strip()
        if any((div, day, tm, ven)):
            out.append({
                "division": div or "-",
                "day": day or "-",
                "time": tm or "-",
                "venue": ven or "NA",
            })
    return out


def _safe_str(val: Any, default: str = "NA") -> str:
    if val is None:
        return default
    s = str(val).strip()
    return s if s else default


_LIST_KEYS = (
    "textbooks", "references", "reference_books", "research_papers", "lesson_plan",
    "assignments", "lab_practicals", "practicals", "industry_map", "companies",
    "mooc_recommendations", "mooc_courses", "future_courses", "real_life_scenarios",
    "guest_speakers", "technical_competitions", "co_po_mapping", "co_pso_mapping",
    "course_outcomes", "modules", "learning_outcomes_criteria", "annexure",
    "pedagogical_activities",
)


def _as_list(value: Any, key: str = "") -> list:
    """Coerces section content to a list. Accepts a list, a dict wrapping a list
    (e.g. {"textbooks": [...]}) or anything else (-> empty list, rendered as NA)."""
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        if isinstance(value.get(key), list):
            return value[key]
        lists = [v for v in value.values() if isinstance(v, list)]
        if len(lists) == 1:
            return lists[0]
    return []


def _normalise_list_inputs(context: Dict[str, Any]) -> Dict[str, Any]:
    ctx = dict(context)
    for key in _LIST_KEYS:
        if ctx.get(key) is not None:
            ctx[key] = _as_list(ctx[key], key)
    parsed = ctx.get("parsed_syllabus")
    if isinstance(parsed, dict):
        parsed = dict(parsed)
        for key in ("modules", "textbooks", "references"):
            if parsed.get(key) is not None:
                parsed[key] = _as_list(parsed[key], key)
        ctx["parsed_syllabus"] = parsed
    return ctx


def fill_aap_template(context: Dict[str, Any], output_path: Path) -> Path:
    """Fills AAP template.docx in place with exact VIT styling and blank-by-default strategy.
    Zero template sample data survives: all cells are filled from real course data or set to 'NA' / '-'.
    """
    doc = prepare_document_from_template("aap", output_path)
    context = _normalise_list_inputs(context)

    course = context.get("course", {}) or {}
    course_name = _safe_str(course.get("course_name"), "Course Name")
    course_code = deduplicate_course_code(_safe_str(course.get("course_code"), "CS101"))
    semester = _safe_str(course.get("semester"), "V")
    program = _safe_str(course.get("program"), course.get("department") or "Engineering")
    academic_year = _safe_str(course.get("academic_year"), "2026-27")
    faculty_name = _clean_faculty_name(course, context)
    faculty_display = faculty_name if faculty_name else "Faculty to enter: Theory Faculty"
    cluster_mentor = str(course.get("cluster_mentor") or context.get("cluster_mentor") or "").strip()
    if cluster_mentor.lower() in ("", "na", "none"):
        cluster_mentor = "Faculty to enter: Cluster Mentor"

    # Roman numeral semester if integer string
    roman_map = {"1": "I", "2": "II", "3": "III", "4": "IV", "5": "V", "6": "VI", "7": "VII", "8": "VIII"}
    sem_roman = roman_map.get(str(semester).strip(), str(semester))

    modules = get_canonical_modules(context)
    total_teaching_hours = sum(m["hours"] for m in modules) or 45
    cos = context.get("course_outcomes", []) or []
    # Preserve all real extracted COs without truncating at 6
    cos = [c for c in cos if isinstance(c, (dict, str))]

    # Scheme & assessment metadata (distinguishes Theory vs Practical courses accurately)
    rubrics = generate_rubrics_data(context)
    mse_ese_spec = generate_mse_ese_tables_data(context)
    scheme = rubrics["scheme"]
    has_theory = scheme["has_theory"]
    has_practicals = scheme["has_practical"]

    # ==========================================
    # Header & Footer update
    # ==========================================
    footer_text = f"Course Academic Administration Plan – Course {course_name} – Semester {sem_roman}- Program {program}\tPage | 3"
    for sec in doc.sections:
        for f in [sec.footer, getattr(sec, 'first_page_footer', None), getattr(sec, 'even_page_footer', None)]:
            if f:
                for p in f.paragraphs:
                    if p.text.strip():
                        p.text = footer_text

    # ==========================================
    # Paragraph 6 (v-Refer Link) & Paragraph 7 (Teams Link) — clickable when valid URL supplied
    # ==========================================
    if len(doc.paragraphs) > 6:
        v_refer = str(course.get("vrefer_link") or course.get("v_refer_link") or "").strip()
        p6 = doc.paragraphs[6]
        if is_valid_http_url(v_refer):
            p6.text = ""
            p6.add_run("The v-Refer Link: ")
            add_hyperlink(p6, v_refer, f"{course_code} v-Refer Portal")
        else:
            p6.text = f"The v-Refer Link: {v_refer or 'Faculty to enter: v-Refer link'}"
    if len(doc.paragraphs) > 7:
        teams_link = str(course.get("teams_link") or course.get("microsite_link") or "").strip()
        p7 = doc.paragraphs[7]
        if is_valid_http_url(teams_link):
            p7.text = ""
            p7.add_run("Creation of microsite or teams link – (Division wise): ")
            add_hyperlink(p7, teams_link, f"{course_code} Microsoft Teams / Microsite")
        else:
            p7.text = f"Creation of microsite or teams link – (Division wise): {teams_link or 'Faculty to enter: Teams / microsite link'}"

    # ==========================================
    # Table 0: Title Block (cell 0,1) — Course, Semester, Programme, Theory Faculty, Cluster Mentor
    # ==========================================
    t0 = doc.tables[0]
    title_cell = t0.rows[0].cells[1]
    title_text = (
        f"Consolidated Academic Administration Plan for the Course {course_name} "
        f"({course_code}) Sem. {sem_roman} - Program {program}  {academic_year}\n"
        f"Theory Faculty: {faculty_display} | Cluster Mentor: {cluster_mentor}"
    )
    set_cell_text(title_cell, title_text)

    # ==========================================
    # 1.a Course Objectives (Table 3)
    # ==========================================
    objectives = context.get("course_objectives", {}) or {}
    t3 = doc.tables[3]
    if isinstance(objectives, dict):
        set_cell_text(t3.rows[0].cells[2], objectives.get("cognitive", f"Basics and foundations of {course_name}"))
        set_cell_text(t3.rows[1].cells[2], objectives.get("affective", f"Appreciation and real-world significance of {course_name}"))
        set_cell_text(t3.rows[2].cells[2], objectives.get("behavioural", f"Application and problem-solving using {course_name} techniques"))
    elif isinstance(objectives, list):
        cog = objectives[0] if len(objectives) > 0 else f"Foundations of {course_name}"
        aff = objectives[1] if len(objectives) > 1 else f"Significance of {course_name}"
        beh = objectives[2] if len(objectives) > 2 else f"Applications of {course_name}"
        set_cell_text(t3.rows[0].cells[2], cog)
        set_cell_text(t3.rows[1].cells[2], aff)
        set_cell_text(t3.rows[2].cells[2], beh)

    # ==========================================
    # 1.b Course Outcomes Statements (Table 5) & 1.c CO mapped to LOs (Table 7)
    # Read strictly from single shared curriculum mapping evidence chain
    # ==========================================
    derived = get_shared_mapping_data(context)

    co_to_mods = derived.get("co_to_modules", {}) if derived else {}
    co_to_los = derived.get("co_to_los", {}) if derived else {}
    co_keys = (derived.get("co_keys") if derived else None) or [
        (c.get("co_id") or c.get("no") or f"CO{idx+1}").strip().upper() if isinstance(c, dict) else f"CO{idx+1}"
        for idx, c in enumerate(cos)
    ]

    # Map CO statements by canonical CO id
    co_stmt_by_id: Dict[str, str] = {}
    co_raw_by_id: Dict[str, Any] = {}
    for idx, co in enumerate(cos):
        if isinstance(co, dict):
            cid = str(co.get("co_id") or co.get("code") or co.get("no") or f"CO{idx+1}").strip().upper()
            co_stmt_by_id[cid] = str(co.get("statement") or co.get("text") or "").strip()
            co_raw_by_id[cid] = co
        elif isinstance(co, str) and co.strip():
            cid = f"CO{idx+1}"
            co_stmt_by_id[cid] = co.strip()

    # Table 5 (1.b CO Statements & Related Modules): 1 header row + dynamic CO rows
    t5 = doc.tables[5]
    target_co_rows = max(1, len(co_keys))
    while len(t5.rows) - 1 < target_co_rows:
        clone_table_row(t5, len(t5.rows) - 1)
    while len(t5.rows) - 1 > target_co_rows and len(t5.rows) > 2:
        remove_row(t5, len(t5.rows) - 1)

    if co_keys:
        for idx, co_id in enumerate(co_keys):
            r = t5.rows[idx + 1]
            stmt = co_stmt_by_id.get(co_id, "NA") or "NA"
            co_raw = co_raw_by_id.get(co_id) or {}
            mods = (
                co_to_mods.get(co_id)
                or (", ".join(str(m) for m in co_raw.get("related_modules")) if isinstance(co_raw.get("related_modules"), list) else co_raw.get("related_modules"))
                or "-"
            )
            set_cell_text(r.cells[0], co_id)
            set_cell_text(r.cells[1], stmt)
            set_cell_text(r.cells[2], str(mods))
    else:
        set_cell_text(t5.rows[1].cells[0], "-")
        set_cell_text(t5.rows[1].cells[1], "NA")
        set_cell_text(t5.rows[1].cells[2], "-")

    # Table 7 (1.c CO mapped to Learning Outcomes with PI codes): 1 header row + dynamic CO rows
    t7 = doc.tables[7]
    if len(t7.rows) > 0 and len(t7.rows[0].cells) >= 2:
        set_cell_text(t7.rows[0].cells[0], "CO")
        set_cell_text(t7.rows[0].cells[1], "Mapped to Learning Outcomes")
    co_lo_pi_text = derived.get("co_lo_pi_text", {}) if derived else {}
    while len(t7.rows) - 1 < target_co_rows:
        clone_table_row(t7, len(t7.rows) - 1)
    while len(t7.rows) - 1 > target_co_rows and len(t7.rows) > 2:
        remove_row(t7, len(t7.rows) - 1)

    if co_keys:
        for idx, co_id in enumerate(co_keys):
            r = t7.rows[idx + 1]
            co_raw = co_raw_by_id.get(co_id) or {}
            los_str = (
                co_lo_pi_text.get(co_id)
                or co_to_los.get(co_id)
                or (", ".join(str(x) for x in co_raw.get("mapped_los")) if isinstance(co_raw.get("mapped_los"), list) else co_raw.get("mapped_los"))
                or ""
            )
            set_cell_text(r.cells[0], co_id)
            set_cell_text(r.cells[1], str(los_str))
    else:
        set_cell_text(t7.rows[1].cells[0], "")
        set_cell_text(t7.rows[1].cells[1], "")

    # ==========================================
    # 1.d CO to PO Matrix (Table 9) & 1.e CO to PSO Matrix (Table 11) - Shared Canonical Function
    # Empty cells stay blank "" (NEVER "-" or "0/N"); CO-PSO has 3 PSO columns only.
    # ==========================================
    po_map_dict, pso_map_dict = get_shared_co_matrices(context)

    # Table 9 (1.d CO-PO): 2 header rows (rows 0..1) + dynamic CO rows starting at row 2
    t9 = doc.tables[9]
    while len(t9.rows) - 2 < target_co_rows:
        clone_table_row(t9, len(t9.rows) - 1)
    while len(t9.rows) - 2 > target_co_rows and len(t9.rows) > 3:
        remove_row(t9, len(t9.rows) - 1)

    if co_keys:
        for idx, co_key in enumerate(co_keys):
            r_idx = idx + 2
            set_cell_text(t9.rows[r_idx].cells[0], co_key)
            m = po_map_dict.get(co_key, {})
            for po_num in range(1, 13):
                val = m.get(f"PO{po_num}")
                s_val = "" if val is None else str(val).strip()
                if s_val not in ("", "-", "NA", "None", "0") and not s_val.startswith("0/"):
                    set_cell_text(t9.rows[r_idx].cells[po_num], s_val)
                else:
                    set_cell_text(t9.rows[r_idx].cells[po_num], "")
    else:
        set_cell_text(t9.rows[2].cells[0], "")
        for po_num in range(1, 13):
            set_cell_text(t9.rows[2].cells[po_num], "")

    # Table 11 (1.e CO-PSO): trim to exactly 3 PSO columns (4 total cols: '', PSO 1, PSO 2, PSO 3)
    t11 = doc.tables[11]
    trim_table_columns(t11, 4)
    if len(t11.rows) > 0 and len(t11.rows[0].cells) >= 4:
        set_cell_text(t11.rows[0].cells[0], "")
        set_cell_text(t11.rows[0].cells[1], "PSO 1")
        set_cell_text(t11.rows[0].cells[2], "PSO 2")
        set_cell_text(t11.rows[0].cells[3], "PSO 3")
    while len(t11.rows) - 1 < target_co_rows:
        clone_table_row(t11, len(t11.rows) - 1)
    while len(t11.rows) - 1 > target_co_rows and len(t11.rows) > 2:
        remove_row(t11, len(t11.rows) - 1)

    t11_pso_cols = min(3, max(0, len(t11.rows[0].cells) - 1))
    if co_keys:
        for idx, co_key in enumerate(co_keys):
            r_idx = idx + 1
            set_cell_text(t11.rows[r_idx].cells[0], co_key)
            m = pso_map_dict.get(co_key, {})
            for pso_num in range(1, t11_pso_cols + 1):
                val = m.get(f"PSO{pso_num}")
                s_val = "" if val is None else str(val).strip()
                if s_val not in ("", "-", "NA", "None", "0") and not s_val.startswith("0/"):
                    set_cell_text(t11.rows[r_idx].cells[pso_num], s_val)
                else:
                    set_cell_text(t11.rows[r_idx].cells[pso_num], "")
    else:
        set_cell_text(t11.rows[1].cells[0], "")
        for pso_num in range(1, t11_pso_cols + 1):
            set_cell_text(t11.rows[1].cells[pso_num], "")

    # ==========================================
    # 1.f Teaching & Exam Schemes (Tables 14, 15, 16, 17, 18)
    # ==========================================
    t14 = doc.tables[14]
    t_hrs_wk_num = int(course.get("theory_hours_per_week")) if course.get("theory_hours_per_week") else (max(1, round(total_teaching_hours / 15)) if total_teaching_hours else 2)
    t_credits_num = int(course.get("theory_credits") or course.get("credits")) if (course.get("theory_credits") or course.get("credits")) else t_hrs_wk_num
    p_hrs_wk_str = str(course.get("practical_hours_per_week") or "02")
    p_credits_str = str(course.get("practical_credits") or "01")
    if has_theory:
        set_cell_text(t14.rows[2].cells[0], course_code)
        set_cell_text(t14.rows[2].cells[1], course_name)
        t_hrs_wk = str(t_hrs_wk_num)
        t_credits = str(t_credits_num)
        if len(t14.rows[2].cells) >= 9:
            set_cell_text(t14.rows[2].cells[2], t_hrs_wk)
            set_cell_text(t14.rows[2].cells[3], "-")
            set_cell_text(t14.rows[2].cells[4], "-")
            set_cell_text(t14.rows[2].cells[5], t_credits)
            set_cell_text(t14.rows[2].cells[6], "-")
            set_cell_text(t14.rows[2].cells[7], "-")
            set_cell_text(t14.rows[2].cells[8], t_credits)
    else:
        for c_i in range(len(t14.rows[2].cells)):
            set_cell_text(t14.rows[2].cells[c_i], "NA" if c_i == 1 else "-")

    if has_practicals:
        lab_code = f"{course_code}P" if not course_code.endswith("P") else course_code
        set_cell_text(t14.rows[3].cells[0], lab_code)
        set_cell_text(t14.rows[3].cells[1], f"{course_name} Laboratory" if "lab" not in course_name.lower() else course_name)
        if len(t14.rows[3].cells) >= 9:
            set_cell_text(t14.rows[3].cells[2], "-")
            set_cell_text(t14.rows[3].cells[3], p_hrs_wk_str)
            set_cell_text(t14.rows[3].cells[4], "-")
            set_cell_text(t14.rows[3].cells[5], "-")
            set_cell_text(t14.rows[3].cells[6], p_credits_str)
            set_cell_text(t14.rows[3].cells[7], "-")
            set_cell_text(t14.rows[3].cells[8], p_credits_str)
    else:
        set_cell_text(t14.rows[3].cells[0], "-")
        set_cell_text(t14.rows[3].cells[1], "NA")
        for c_i in range(2, len(t14.rows[3].cells)):
            set_cell_text(t14.rows[3].cells[c_i], "-")

    # Table 15 (Examination Scheme) — strictly respects actual course marking scheme
    t15 = doc.tables[15]
    if has_theory:
        set_cell_text(t15.rows[3].cells[0], course_code)
        set_cell_text(t15.rows[3].cells[1], course_name)
        if len(t15.rows[3].cells) >= 10:
            set_cell_text(t15.rows[3].cells[2], str(scheme["theory_isa_marks"] if scheme["theory_isa_marks"] is not None else "-"))
            set_cell_text(t15.rows[3].cells[3], str(scheme["mse_effective_marks"] if scheme["mse_effective_marks"] is not None else "-"))
            set_cell_text(t15.rows[3].cells[4], str(scheme["ese_marks"] if scheme["ese_marks"] is not None else "-"))
            set_cell_text(t15.rows[3].cells[5], str(scheme["theory_total_marks"] if scheme["theory_total_marks"] is not None else "-"))
            for c_i in range(6, 10):
                set_cell_text(t15.rows[3].cells[c_i], "-")
    else:
        for c_i in range(len(t15.rows[3].cells)):
            set_cell_text(t15.rows[3].cells[c_i], "NA" if c_i == 1 else "-")

    if has_practicals:
        lab_code = f"{course_code}P" if not course_code.endswith("P") else course_code
        set_cell_text(t15.rows[4].cells[0], lab_code)
        set_cell_text(t15.rows[4].cells[1], f"{course_name} Laboratory" if "lab" not in course_name.lower() else course_name)
        if len(t15.rows[4].cells) >= 10:
            for c_i in range(2, 6):
                set_cell_text(t15.rows[4].cells[c_i], "-")
            set_cell_text(t15.rows[4].cells[6], str(scheme["practical_isa_marks"] if scheme["practical_isa_marks"] is not None else "-"))
            set_cell_text(t15.rows[4].cells[7], str(scheme["ese_marks"] if (not has_theory and scheme["ese_marks"] is not None) else "-"))
            set_cell_text(t15.rows[4].cells[8], str(scheme["practical_oral_marks"] if scheme["practical_oral_marks"] is not None else "-"))
            set_cell_text(t15.rows[4].cells[9], str(scheme["practical_total_marks"] if scheme["practical_total_marks"] is not None else "-"))
    else:
        set_cell_text(t15.rows[4].cells[0], "-")
        set_cell_text(t15.rows[4].cells[1], "NA")
        for c_i in range(2, len(t15.rows[4].cells)):
            set_cell_text(t15.rows[4].cells[c_i], "-")

    # Tables 16 (MSE-1*), 17 (MSE-2*), 18 (ESE#) — syllabus-grounded module % & Bloom's & 30:40:30 difficulty
    for tbl_idx, key_name in [(16, "mse1"), (17, "mse2"), (18, "ese")]:
        tbl = doc.tables[tbl_idx]
        spec_block = mse_ese_spec.get(key_name)
        q_rows = (spec_block.get("questions") if isinstance(spec_block, dict) else None) or []
        data_rows = tbl.rows[2:]
        for r_i, r in enumerate(data_rows):
            cells = unique_cells(r)
            if not cells:
                continue
            if spec_block and r_i < len(q_rows):
                q_no, dist_txt, bloom_txt = q_rows[r_i]
                set_cell_text(cells[0], course_code if r_i == 0 else "")
                if len(cells) > 1:
                    set_cell_text(cells[1], course_name if r_i == 0 else "")
                if len(cells) > 2:
                    set_cell_text(cells[2], q_no)
                if len(cells) > 3:
                    set_cell_text(cells[3], dist_txt)
                if len(cells) > 4:
                    set_cell_text(cells[4], bloom_txt)
            else:
                set_cell_text(cells[0], course_code if (r_i == 0 and has_theory) else "-")
                for c_i in range(1, len(cells)):
                    set_cell_text(cells[c_i], "NA" if (r_i == 0 and not spec_block and c_i == 1) else "-")

    # ==========================================
    # 1.g Faculty distribution (Table 20) & 1.h Office hours (Table 22)
    # ==========================================
    t20 = doc.tables[20]
    oh_entries = _normalize_office_hours_list(
        context.get("office_hours") if context.get("office_hours") is not None else course.get("office_hours")
    )
    divs_from_oh = [e["division"] for e in oh_entries if e["division"] not in ("", "-")]
    unique_divs = list(dict.fromkeys(divs_from_oh))
    if not unique_divs:
        unique_divs = ["Faculty to enter: Division"]

    while len(t20.rows) - 2 < len(unique_divs):
        clone_table_row(t20, len(t20.rows) - 1)
    while len(t20.rows) - 2 > len(unique_divs) and len(t20.rows) > 3:
        remove_row(t20, len(t20.rows) - 1)

    lect_fac_cell = f"{t_hrs_wk_num} ({faculty_name})" if faculty_name else "Faculty to enter: Theory Faculty & hrs"
    prac_fac_cell = f"{p_hrs_wk_str} ({faculty_name})" if faculty_name else "Faculty to enter: Practical Faculty"
    for d_idx, div_lbl in enumerate(unique_divs):
        r = t20.rows[2 + d_idx]
        set_cell_text(r.cells[0], div_lbl)
        set_cell_text(r.cells[1], lect_fac_cell if has_theory else "--")
        if len(r.cells) > 2:
            set_cell_text(r.cells[2], prac_fac_cell if has_practicals else "--")
            for c_i in range(3, len(r.cells)):
                set_cell_text(r.cells[c_i], "Faculty to enter: Batch" if (has_practicals and c_i <= 5) else "--")

    t22 = doc.tables[22]
    if oh_entries:
        while len(t22.rows) - 1 < len(oh_entries):
            clone_table_row(t22, len(t22.rows) - 1)
        while len(t22.rows) - 1 > len(oh_entries) and len(t22.rows) > 2:
            remove_row(t22, len(t22.rows) - 1)
        for idx, oh in enumerate(oh_entries):
            r = t22.rows[idx + 1]
            set_cell_text(r.cells[0], oh["division"])
            set_cell_text(r.cells[1], oh["day"])
            set_cell_text(r.cells[2], oh["time"])
            set_cell_text(r.cells[3], oh["venue"])
    else:
        while len(t22.rows) > 2:
            remove_row(t22, len(t22.rows) - 1)
        set_cell_text(t22.rows[1].cells[0], "Faculty to enter: Division")
        set_cell_text(t22.rows[1].cells[1], "Faculty to enter: Day")
        set_cell_text(t22.rows[1].cells[2], "Faculty to enter: Time")
        set_cell_text(t22.rows[1].cells[3], "Faculty to enter: Venue")

    # ==========================================
    # 2.a Syllabus Module Wise (Table 24)
    # ==========================================
    t24 = doc.tables[24]
    m_hours = [int(m.get("hours", 6)) for m in modules] if modules else [6]
    tot_h = sum(m_hours) or 45

    # Proportional ISA / ESE % summing strictly to 100%
    isa_pcts: List[int] = []
    accum_isa = 0
    for idx, h in enumerate(m_hours):
        if idx == len(m_hours) - 1:
            p = max(0, 100 - accum_isa)
        else:
            p = round((h / tot_h) * 100)
            accum_isa += p
        isa_pcts.append(p)

    # MSE covers first half of modules (min(len(modules), 3)) summing strictly to 100%
    mse_mod_count = min(len(modules), 3) if len(modules) >= 3 else len(modules)
    mse_hours_sum = sum(m_hours[:mse_mod_count]) or 1
    mse_pcts: List[int] = []
    accum_mse = 0
    for idx in range(len(modules)):
        if idx < mse_mod_count:
            if idx == mse_mod_count - 1:
                p = max(0, 100 - accum_mse)
            else:
                p = round((m_hours[idx] / mse_hours_sum) * 100)
                accum_mse += p
            mse_pcts.append(p)
        else:
            mse_pcts.append(0)

    if len(t24.rows) > 2:
        # First pass: align each module's Learning Outcome row count with derived["module_los"]
        # so NO Learning Outcome is silently dropped when a module has >3 or >4 LOs.
        derived_mod_los = (derived.get("module_los") or {}) if derived else {}
        if derived_mod_los:
            # Group existing (module_row, [lo_rows...]) blocks in document order
            mod_blocks: List[Tuple[int, Any, List[Any]]] = []
            curr_block: Optional[Tuple[int, Any, List[Any]]] = None
            for r_i, r in enumerate(list(t24.rows)):
                if r_i < 2:
                    continue
                first_txt = r.cells[0].text.strip()
                if first_txt.isdigit():
                    curr_block = (int(first_txt), r, [])
                    mod_blocks.append(curr_block)
                elif "learning outcome" in first_txt.lower() and curr_block is not None:
                    curr_block[2].append(r)
                elif "total" in first_txt.lower() or (len(r.cells) > 1 and "total" in r.cells[1].text.lower()):
                    curr_block = None

            for m_num, _mod_row, lo_rows in mod_blocks:
                target_los = derived_mod_los.get(m_num) or derived_mod_los.get(str(m_num)) or []
                target_cnt = max(1, len(target_los))
                if not lo_rows:
                    continue
                while len(lo_rows) < target_cnt:
                    new_r = insert_cloned_row_after(t24, lo_rows[-1], lo_rows[-1])
                    lo_rows.append(new_r)
                while len(lo_rows) > target_cnt and len(lo_rows) > 1:
                    extra_r = lo_rows.pop()
                    remove_row(t24, extra_r)

        current_mod_num = 0
        lo_cursor_by_mod: Dict[int, int] = {}
        for r_i, r in enumerate(t24.rows):
            if r_i < 2:
                continue
            first_cell_txt = r.cells[0].text.strip()
            if first_cell_txt.isdigit():
                m_num = int(first_cell_txt)
                current_mod_num = m_num
                lo_cursor_by_mod[m_num] = 0
                mod_idx = m_num - 1
                if mod_idx < len(modules):
                    mod = modules[mod_idx]
                    m_title = mod.get("title") or f"Module {m_num}"
                    m_hrs = mod.get("hours", 6)
                    m_content = mod.get("content") or "NA"
                    isa_p = isa_pcts[mod_idx]
                    mse_p = mse_pcts[mod_idx]
                    set_cell_text(r.cells[1], f"Module {m_num}: {m_title} - {m_content}")
                    set_cell_text(r.cells[2], str(m_hrs))
                    if len(r.cells) > 3:
                        set_cell_text(r.cells[3], f"{isa_p}%")
                    if len(r.cells) > 4:
                        set_cell_text(r.cells[4], f"{mse_p}%" if mse_p > 0 else "-")
                    if len(r.cells) > 5:
                        set_cell_text(r.cells[5], f"{isa_p}%")
                    if len(r.cells) > 6:
                        pi_val = derived.get("module_pis", {}).get(m_num, "-") if derived else "-"
                        set_cell_text(r.cells[6], pi_val)
                else:
                    set_cell_text(r.cells[1], "NA")
                    set_cell_text(r.cells[2], "-")
                    if len(r.cells) > 3: set_cell_text(r.cells[3], "-")
                    if len(r.cells) > 4: set_cell_text(r.cells[4], "-")
                    if len(r.cells) > 5: set_cell_text(r.cells[5], "-")
                    if len(r.cells) > 6: set_cell_text(r.cells[6], "-")
            elif "learning outcome" in first_cell_txt.lower():
                m_match = re.search(r"(\d+)\.(\d+)", first_cell_txt)
                m_num = current_mod_num or (int(m_match.group(1)) if m_match else 1)
                idx_in_mod = lo_cursor_by_mod.get(m_num, 0)
                lo_cursor_by_mod[m_num] = idx_in_mod + 1
                derived_mod_los = (derived.get("module_los") or {}) if derived else {}
                mod_lo_entries = derived_mod_los.get(m_num) or derived_mod_los.get(str(m_num)) or []

                lo_label_id = f"{m_num}.{idx_in_mod + 1}"
                lo_desc = "NA"
                if idx_in_mod < len(mod_lo_entries):
                    entry = mod_lo_entries[idx_in_mod]
                    lo_label_id = str(entry.get("lo_id") or lo_label_id)
                    lo_desc = str(entry.get("formatted") or entry.get("statement") or "NA")
                elif derived and "lo_rows_formatted" in derived and lo_label_id in derived["lo_rows_formatted"]:
                    lo_desc = derived["lo_rows_formatted"][lo_label_id]
                elif (m_num - 1) < len(modules):
                    mod = modules[m_num - 1]
                    mod_los = mod.get("learning_outcomes") or []
                    if idx_in_mod < len(mod_los):
                        lo_desc = str(mod_los[idx_in_mod])

                set_cell_text(r.cells[0], f"Learning Outcome-{lo_label_id}")
                for cell in unique_cells(r)[1:]:
                    set_cell_text(cell, lo_desc)
            elif "total" in first_cell_txt.lower() or (len(r.cells) > 1 and "total" in r.cells[1].text.lower()):
                # Overwrite the total row (eliminates template 30 hours, 74%)
                if len(r.cells) > 2:
                    set_cell_text(r.cells[2], str(tot_h))
                if len(r.cells) > 3:
                    set_cell_text(r.cells[3], "100%")
                if len(r.cells) > 4:
                    set_cell_text(r.cells[4], "100%")
                if len(r.cells) > 5:
                    set_cell_text(r.cells[5], "100%")
                if len(r.cells) > 6:
                    set_cell_text(r.cells[6], "-")

    # ==========================================
    # 2.b Prerequisites (Table 26) & 2.c Future Courses (Table 28) & 2.d Real-Life Scenarios (Table 30)
    # ==========================================
    prereqs = context.get("prerequisites") or course.get("prerequisites") or []
    if isinstance(prereqs, str):
        prereqs = [p.strip() for p in re.split(r"[;,]\s*(?![^()]*\))", prereqs) if p.strip() and p.strip().lower() not in ("none", "na")]
    t26 = doc.tables[26]
    target_p_rows = max(1, len(prereqs))
    while len(t26.rows) - 1 < target_p_rows:
        clone_table_row(t26, len(t26.rows) - 1)
    while len(t26.rows) - 1 > target_p_rows and len(t26.rows) > 2:
        remove_row(t26, len(t26.rows) - 1)
    if prereqs:
        for p_idx, p in enumerate(prereqs):
            r = t26.rows[p_idx + 1]
            if isinstance(p, dict):
                sem_p = str(p.get("semester") or "").strip()
                sem_p = sem_p if sem_p and sem_p.lower() not in ("na", "none", "-") else "Faculty to enter: Semester"
                cname = format_course_code_name_list([p], "Prerequisite Course")
                topics_p = str(p.get("topics") or "").strip() or "Faculty to enter: Prerequisite topics"
                set_cell_text(r.cells[0], str(p_idx + 1))
                set_cell_text(r.cells[1], sem_p)
                set_cell_text(r.cells[2], cname)
                set_cell_text(r.cells[3], topics_p)
            else:
                set_cell_text(r.cells[0], str(p_idx + 1))
                set_cell_text(r.cells[1], "Faculty to enter: Semester")
                set_cell_text(r.cells[2], format_course_code_name_list([str(p)], "Prerequisite Course"))
                set_cell_text(r.cells[3], "Faculty to enter: Prerequisite topics")
    else:
        r = t26.rows[1]
        set_cell_text(r.cells[0], "1")
        set_cell_text(r.cells[1], "Faculty to enter: Semester")
        set_cell_text(r.cells[2], "Faculty to enter: Prerequisite course (CODE (Course Name))")
        set_cell_text(r.cells[3], "Faculty to enter: Prerequisite topics")

    t28 = doc.tables[28]
    future_courses = context.get("future_courses") or course.get("future_courses") or []
    if isinstance(future_courses, str):
        future_courses = [f.strip() for f in re.split(r"[;,]\s*(?![^()]*\))", future_courses) if f.strip() and f.strip().lower() not in ("none", "na")]
    target_f_rows = max(1, len(future_courses))
    while len(t28.rows) - 1 < target_f_rows:
        clone_table_row(t28, len(t28.rows) - 1)
    while len(t28.rows) - 1 > target_f_rows and len(t28.rows) > 2:
        remove_row(t28, len(t28.rows) - 1)
    if future_courses:
        for f_idx, fc in enumerate(future_courses):
            r = t28.rows[f_idx + 1]
            set_cell_text(r.cells[0], str(f_idx + 1))
            if isinstance(fc, dict):
                sem_f = str(fc.get("semester") or "").strip()
                sem_f = sem_f if sem_f and sem_f.lower() not in ("na", "none", "-") else "Faculty to enter: Semester"
                set_cell_text(r.cells[1], sem_f)
                set_cell_text(r.cells[2], format_course_code_name_list([fc], "Future Course"))
            else:
                set_cell_text(r.cells[1], "Faculty to enter: Semester")
                set_cell_text(r.cells[2], format_course_code_name_list([str(fc)], "Future Course"))
    else:
        r = t28.rows[1]
        set_cell_text(r.cells[0], "1")
        set_cell_text(r.cells[1], "Faculty to enter: Semester")
        set_cell_text(r.cells[2], "Faculty to enter: Future course (CODE (Course Name))")

    # 2.d Real-Life Scenarios (Table 30): ONE per module, 1-2 sentences, module-specific
    t30 = doc.tables[30]
    scenarios = generate_module_real_life_scenarios(modules, course_name, context.get("real_life_scenarios"))
    needed_sc_rows = max(1, len(scenarios)) + 1
    while len(t30.rows) < needed_sc_rows:
        clone_table_row(t30, len(t30.rows) - 1)
    while len(t30.rows) > needed_sc_rows and len(t30.rows) > 2:
        remove_row(t30, len(t30.rows) - 1)
    for s_idx, sc in enumerate(scenarios):
        r = t30.rows[s_idx + 1]
        set_cell_text(r.cells[0], sc["scenario"])
        set_cell_text(r.cells[1], sc["concept"])

    # ==========================================
    # 3 Past Results (Tables 32 & 33) — from faculty form, else "Faculty to enter: past pass % and target %"
    # ==========================================
    t32 = doc.tables[32]
    t33 = doc.tables[33]
    past_results = context.get("past_results") or course.get("past_results")
    if isinstance(past_results, dict) and (past_results.get("target_pass_pct") or past_results.get("history")):
        target_pass = str(past_results.get("target_pass_pct") or "Faculty to enter: target %")
        target_topper = str(past_results.get("target_topper") or "Faculty to enter: target topper marks")
        hist = past_results.get("history") or []
        if len(t32.rows) > 1:
            set_cell_text(t32.rows[1].cells[1], target_pass)
            for idx_h, cell in enumerate(t32.rows[1].cells[2:]):
                h_item = hist[idx_h] if idx_h < len(hist) and isinstance(hist[idx_h], dict) else {}
                set_cell_text(cell, str(h_item.get("pass_pct") or "Faculty to enter: past pass %"))
        if len(t32.rows) > 2:
            set_cell_text(t32.rows[2].cells[1], target_topper)
            for idx_h, cell in enumerate(t32.rows[2].cells[2:]):
                h_item = hist[idx_h] if idx_h < len(hist) and isinstance(hist[idx_h], dict) else {}
                set_cell_text(cell, str(h_item.get("topper_marks") or "Faculty to enter: topper marks"))
        div_hist = past_results.get("division_history") or []
        for r_i, r in enumerate(t33.rows[2:]):
            if r_i < len(div_hist) and isinstance(div_hist[r_i], dict):
                dh = div_hist[r_i]
                set_cell_text(r.cells[0], str(dh.get("year") or ""))
                for c_i in range(1, len(r.cells)):
                    set_cell_text(r.cells[c_i], str(dh.get(f"col_{c_i}") or "Faculty to enter"))
            else:
                for c in r.cells:
                    set_cell_text(c, "")
    else:
        if len(t32.rows) > 1:
            set_cell_text(t32.rows[1].cells[1], "Faculty to enter: target %")
            for c in t32.rows[1].cells[2:]:
                set_cell_text(c, "Faculty to enter: past pass % and target %")
        if len(t32.rows) > 2:
            set_cell_text(t32.rows[2].cells[1], "Faculty to enter: target topper marks")
            for c in t32.rows[2].cells[2:]:
                set_cell_text(c, "Faculty to enter: past topper marks")
        while len(t33.rows) > 3:
            remove_row(t33, len(t33.rows) - 1)
        if len(t33.rows) > 2:
            set_cell_text(t33.rows[2].cells[0], "Faculty to enter: past academic year")
            for c in t33.rows[2].cells[1:]:
                set_cell_text(c, "Faculty to enter: past pass % and target %")

    # ==========================================
    # 4.a Textbooks (Table 36) & 4.b References (Table 38) & 4.c E-books (Table 40)
    # ==========================================
    canonical_books = get_canonical_course_books(context)
    textbooks = canonical_books.get("textbooks") or []
    references = canonical_books.get("reference_books") or []
    online_refs_from_syllabus = canonical_books.get("online_references") or []
    all_mods_span = f"1 to {len(modules)}" if modules else "All Modules"

    # Build clean unique textbooks list (zero ML-specific Sutton/module hardcoding)
    tb_candidates: List[Any] = []
    seen_tb = set()
    for b in textbooks:
        b_key = str(b.get("title") if isinstance(b, dict) else b).strip()
        if b_key and b_key.lower() not in seen_tb and not is_uploaded_notes_or_test_file(b_key):
            tb_candidates.append(b)
            seen_tb.add(b_key.lower())

    t36 = doc.tables[36]
    for b_idx in range(len(t36.rows) - 1):
        r = t36.rows[b_idx + 1]
        if b_idx < len(tb_candidates):
            tb_item = tb_candidates[b_idx]
            t_code = f"T{b_idx+1}"
            if isinstance(tb_item, dict):
                tb_title = _safe_str(tb_item.get("title"), "NA")
                tb_url = tb_item.get("url") or extract_first_url(tb_title)
                set_cell_text(r.cells[0], t_code)
                set_cell_hyperlink(r.cells[1], tb_title, tb_url, default="NA")
                set_cell_text(r.cells[2], _safe_str(tb_item.get("authors") or tb_item.get("author"), "NA"))
                if len(r.cells) > 3:
                    set_cell_text(r.cells[3], _safe_str(tb_item.get("publisher"), "-"))
                if len(r.cells) > 4:
                    set_cell_text(r.cells[4], _safe_str(tb_item.get("edition"), "-"))
                if len(r.cells) > 5:
                    set_cell_text(r.cells[5], _safe_str(tb_item.get("modules"), all_mods_span))
                if len(r.cells) > 6:
                    set_cell_text(r.cells[6], _safe_str(tb_item.get("available_in_library"), "NA"))
            else:
                tb_url = extract_first_url(str(tb_item))
                b_parsed = parse_textbook_citation(str(tb_item))
                set_cell_text(r.cells[0], t_code)
                set_cell_hyperlink(r.cells[1], b_parsed["title"], tb_url, default="NA")
                set_cell_text(r.cells[2], b_parsed["authors"])
                if len(r.cells) > 3:
                    set_cell_text(r.cells[3], b_parsed["publisher"])
                if len(r.cells) > 4:
                    set_cell_text(r.cells[4], b_parsed["edition"])
                if len(r.cells) > 5:
                    set_cell_text(r.cells[5], all_mods_span)
                if len(r.cells) > 6:
                    set_cell_text(r.cells[6], "NA")
        else:
            set_cell_text(r.cells[0], str(b_idx + 1) if b_idx == 0 and not tb_candidates else "-")
            set_cell_text(r.cells[1], "NA" if (b_idx == 0 and not tb_candidates) else "-")
            for c_i in range(2, len(r.cells)):
                set_cell_text(r.cells[c_i], "-")

    t38 = doc.tables[38]
    verified_refs = context.get("reference_books") or []
    ref_list = verified_refs if verified_refs else references
    for b_idx in range(len(t38.rows) - 1):
        r = t38.rows[b_idx + 1]
        if b_idx < len(ref_list):
            item = ref_list[b_idx]
            r_code = f"R{b_idx+1}"
            set_cell_text(r.cells[0], r_code)
            if isinstance(item, dict):
                r_title = _safe_str(item.get("title"), "NA")
                r_url = item.get("url") or extract_first_url(r_title)
                set_cell_hyperlink(r.cells[1], r_title, r_url, default="NA")
                set_cell_text(r.cells[2], _safe_str(item.get("authors") or item.get("author"), "NA"))
                if len(r.cells) > 3:
                    set_cell_text(r.cells[3], _safe_str(item.get("publisher"), "-"))
                if len(r.cells) > 4:
                    set_cell_text(r.cells[4], _safe_str(item.get("edition"), "-"))
                if len(r.cells) > 5:
                    set_cell_text(r.cells[5], _safe_str(item.get("modules"), all_mods_span))
                if len(r.cells) > 6:
                    set_cell_text(r.cells[6], _safe_str(item.get("available_in_library"), "NA"))
            else:
                r_url = extract_first_url(str(item))
                r_parsed = parse_textbook_citation(str(item))
                set_cell_hyperlink(r.cells[1], r_parsed["title"], r_url, default="NA")
                set_cell_text(r.cells[2], r_parsed["authors"])
                if len(r.cells) > 3:
                    set_cell_text(r.cells[3], r_parsed["publisher"])
                if len(r.cells) > 4:
                    set_cell_text(r.cells[4], r_parsed["edition"])
                if len(r.cells) > 5:
                    set_cell_text(r.cells[5], all_mods_span)
                if len(r.cells) > 6:
                    set_cell_text(r.cells[6], "NA")
        else:
            set_cell_text(r.cells[0], str(b_idx + 1) if b_idx == 0 and not ref_list else "-")
            set_cell_text(r.cells[1], "NA" if (b_idx == 0 and not ref_list) else "-")
            for c_i in range(2, len(r.cells)):
                set_cell_text(r.cells[c_i], "-")

    t40 = doc.tables[40]
    ebooks = context.get("ebooks") or context.get("e_books") or []
    for b_idx in range(len(t40.rows) - 1):
        r = t40.rows[b_idx + 1]
        if b_idx < len(ebooks):
            eb = ebooks[b_idx]
            if isinstance(eb, dict):
                eb_title_raw = _safe_str(eb.get("title"), "NA")
                eb_url = eb.get("url") or eb.get("link") or extract_first_url(eb_title_raw)
                set_cell_text(r.cells[0], str(b_idx + 1))
                set_cell_hyperlink(r.cells[1], eb_title_raw, eb_url, default="NA")
                set_cell_text(r.cells[2], _safe_str(eb.get("authors") or eb.get("author"), "NA"))
                if len(r.cells) > 3:
                    set_cell_text(r.cells[3], _safe_str(eb.get("publisher"), "-"))
                if len(r.cells) > 4:
                    set_cell_text(r.cells[4], _safe_str(eb.get("edition"), "Online Edition"))
                if len(r.cells) > 5:
                    set_cell_text(r.cells[5], _safe_str(eb.get("modules"), all_mods_span))
                if len(r.cells) > 6:
                    if is_valid_http_url(eb_url) and str(eb.get("available_in_library") or "").strip().lower() in ("", "na", "no"):
                        set_cell_hyperlink(r.cells[6], "Open E-Book Link", eb_url, default="NA")
                    else:
                        set_cell_text(r.cells[6], _safe_str(eb.get("available_in_library"), "NA"))
            else:
                eb_str = str(eb)
                eb_url = extract_first_url(eb_str)
                set_cell_text(r.cells[0], str(b_idx + 1))
                set_cell_hyperlink(r.cells[1], eb_str, eb_url, default="NA")
                for c_i in range(2, len(r.cells)):
                    set_cell_text(r.cells[c_i], "-")
        else:
            set_cell_text(r.cells[0], str(b_idx + 1) if b_idx == 0 and not ebooks else "-")
            set_cell_text(r.cells[1], "NA" if (b_idx == 0 and not ebooks) else "-")
            for c_i in range(2, len(r.cells)):
                set_cell_text(r.cells[c_i], "-")

    # ==========================================
    # 4.d Research Papers (Table 42) & 4.e Problem Statements (Table 44)
    # ==========================================
    raw_papers = context.get("research_papers", []) or []
    papers = [enrich_research_paper(p) for p in raw_papers if isinstance(p, dict)]
    t42 = doc.tables[42]
    needed_p_rows = max(len(t42.rows), len(papers) + 2)
    while len(t42.rows) < needed_p_rows:
        clone_table_row(t42, len(t42.rows) - 1)
    for r_idx in range(2, len(t42.rows)):
        p_idx = r_idx - 2
        r = t42.rows[r_idx]
        _allow_row_auto_height(r)
        if p_idx < len(papers):
            p = papers[p_idx]
            p_title = str(p.get("paper_name") or p.get("title") or "").strip()
            p_authors = str(p.get("authors") or "").strip()
            if p_title:
                p_url = p.get("url") or p.get("doi") or extract_first_url(str(p.get("journal") or ""))
                set_cell_hyperlink(r.cells[0], p_title, p_url, default="NA")
                set_cell_text(r.cells[1], _safe_str(p_authors, "NA"))
                set_cell_text(r.cells[2], _safe_str(p.get("published_date") or p.get("year"), "NA"))
                journal_raw = _safe_str(p.get("journal") or p.get("published_in"), "NA")
                set_cell_text(r.cells[3], friendly_link_label(journal_raw, p_url) if is_valid_http_url(p_url) and extract_first_url(journal_raw) else journal_raw)
                if len(r.cells) > 4:
                    set_cell_text(r.cells[4], _safe_str(p.get("problem_statement"), "NA"))
                if len(r.cells) > 5:
                    if is_valid_http_url(p_url):
                        link_lbl = "View Paper (DOI)" if "doi.org" in p_url.lower() else ("View Paper (arXiv)" if "arxiv.org" in p_url.lower() else "View Source Paper")
                        set_cell_hyperlink(r.cells[5], link_lbl, p_url, default="NA")
                    else:
                        set_cell_text(r.cells[5], _safe_str(p.get("available_in_library"), "NA"))
            else:
                for cell in r.cells:
                    set_cell_text(cell, "NA")
        else:
            for cell in r.cells:
                set_cell_text(cell, "NA")

    t44 = doc.tables[44]
    p_stmts = context.get("problem_statements") or []
    if not p_stmts and papers:
        for idx, p in enumerate(papers):
            if isinstance(p, dict) and p.get("problem_statement"):
                p_stmts.append({
                    "statement": p["problem_statement"],
                    "used_in_assignment": "Assignment",
                    "used_in_mini_project": "Mini Project" if idx % 2 == 0 else "NA",
                })
    for r_idx in range(2, len(t44.rows)):
        s_idx = r_idx - 2
        r = t44.rows[r_idx]
        _allow_row_auto_height(r)
        if s_idx < len(p_stmts):
            ps = p_stmts[s_idx]
            stmt_text = ps.get("statement") or ps.get("problem_statement") if isinstance(ps, dict) else str(ps)
            set_cell_text(r.cells[0], _safe_str(stmt_text, "NA"))
            if len(r.cells) > 1:
                set_cell_text(r.cells[1], _safe_str(ps.get("used_in_quiz") if isinstance(ps, dict) else "NA", "NA"))
            if len(r.cells) > 2:
                set_cell_text(r.cells[2], _safe_str(ps.get("used_in_assignment") if isinstance(ps, dict) else "Assignment", "Assignment"))
            if len(r.cells) > 3:
                set_cell_text(r.cells[3], _safe_str(ps.get("used_in_mini_project") if isinstance(ps, dict) else ("Mini Project" if s_idx % 2 == 0 else "NA"), "NA"))
            if len(r.cells) > 4:
                set_cell_text(r.cells[4], _safe_str(ps.get("used_in_poster") if isinstance(ps, dict) else "NA", "NA"))
            if len(r.cells) > 5:
                set_cell_text(r.cells[5], _safe_str(ps.get("used_in_test") if isinstance(ps, dict) else "NA", "NA"))
            if len(r.cells) > 6:
                set_cell_text(r.cells[6], _safe_str(ps.get("used_in_any_other") if isinstance(ps, dict) else "NA", "NA"))
        else:
            for cell in r.cells:
                set_cell_text(cell, "NA")

    # ==========================================
    # 4.f Companies (Table 46) & 4.g Guest Speakers (Table 48)
    # ==========================================
    companies = context.get("companies") or context.get("industry_map") or []
    t46 = doc.tables[46]
    for r_idx in range(2, len(t46.rows)):
        c_idx = r_idx - 2
        r = t46.rows[r_idx]
        if c_idx < len(companies):
            c = companies[c_idx]
            if isinstance(c, dict):
                c_name_txt = _safe_str(c.get("name") or c.get("company") or c.get("company_or_domain"), "NA")
                c_url = c.get("url") or c.get("website") or extract_first_url(c_name_txt)
                set_cell_hyperlink(r.cells[0], c_name_txt, c_url, default="NA")
                if len(r.cells) > 1:
                    set_cell_text(r.cells[1], _safe_str(c.get("student_internship"), "NA"))
                if len(r.cells) > 2:
                    set_cell_text(r.cells[2], _safe_str(c.get("student_placement"), "NA"))
                if len(r.cells) > 3:
                    set_cell_text(r.cells[3], _safe_str(c.get("faculty_internship"), "NA"))
            else:
                c_str = str(c)
                set_cell_hyperlink(r.cells[0], c_str, extract_first_url(c_str), default="NA")
                for c_i in range(1, len(r.cells)):
                    set_cell_text(r.cells[c_i], "NA")
        else:
            for cell in r.cells:
                set_cell_text(cell, "NA")

    speakers = context.get("guest_speakers") or []
    t48 = doc.tables[48]
    for r_idx in range(1, len(t48.rows)):
        s_idx = r_idx - 1
        r = t48.rows[r_idx]
        if s_idx < len(speakers):
            s = speakers[s_idx]
            if isinstance(s, dict) and s.get("name") and (s.get("company") or s.get("organization") or s.get("affiliation")):
                s_url = s.get("reference_url") or s.get("url")
                set_cell_hyperlink(r.cells[0], _safe_str(s.get("name"), "NA"), s_url, default="NA")
                set_cell_text(r.cells[1], _safe_str(s.get("designation") or s.get("affiliation"), "NA"))
                set_cell_text(r.cells[2], _safe_str(s.get("company") or s.get("organization"), "NA"))
            else:
                for cell in r.cells:
                    set_cell_text(cell, "NA")
        else:
            for cell in r.cells:
                set_cell_text(cell, "NA")

    # ==========================================
    # 4.h Technical Competitions (Table 50) & 4.i Collaborations (Table 52)
    # ==========================================
    competitions = context.get("technical_competitions") or context.get("competitions") or []
    t50 = doc.tables[50]
    for r_idx in range(1, len(t50.rows)):
        c_idx = r_idx - 1
        r = t50.rows[r_idx]
        if c_idx < len(competitions):
            comp = competitions[c_idx]
            if isinstance(comp, dict):
                comp_name = _safe_str(comp.get("name"), "NA")
                comp_url = comp.get("url") or extract_first_url(comp_name)
                set_cell_hyperlink(r.cells[0], comp_name, comp_url, default="NA")
                set_cell_text(r.cells[1], _safe_str(comp.get("organized_by") or comp.get("organizer"), "NA"))
                set_cell_text(r.cells[2], _safe_str(comp.get("date"), "NA"))
            else:
                comp_str = str(comp)
                set_cell_hyperlink(r.cells[0], comp_str, extract_first_url(comp_str), default="NA")
                for c_i in range(1, len(r.cells)):
                    set_cell_text(r.cells[c_i], "NA")
        else:
            for cell in r.cells:
                set_cell_text(cell, "NA")

    t52 = doc.tables[52]
    uni_courses = context.get("top_university_courses") or []
    for r_idx in range(2, len(t52.rows)):
        u_idx = r_idx - 2
        r = t52.rows[r_idx]
        if u_idx < len(uni_courses) and isinstance(uni_courses[u_idx], dict):
            uc = uni_courses[u_idx]
            uc_url = uc.get("url") or extract_first_url(str(uc.get("remarks") or ""))
            set_cell_text(r.cells[0], _safe_str(uc.get("university"), "NA"))
            set_cell_hyperlink(r.cells[1], _safe_str(uc.get("course_name"), "NA"), uc_url, default="NA")
            set_cell_text(r.cells[2], _safe_str(uc.get("faculty"), "NA"))
            if len(r.cells) > 3:
                if is_valid_http_url(uc_url):
                    set_cell_hyperlink(r.cells[3], "Course Materials", uc_url, default="Yes")
                else:
                    set_cell_text(r.cells[3], _safe_str(uc.get("collab_type"), "NA"))
            if len(r.cells) > 4:
                set_cell_text(r.cells[4], _safe_str(uc.get("joint_research"), "NA"))
            if len(r.cells) > 5:
                set_cell_text(r.cells[5], _safe_str(uc.get("other"), "NA"))
        else:
            for cell in r.cells:
                set_cell_text(cell, "NA")

    # ==========================================
    # 4.j Module Best Resource (Table 54)
    # ==========================================
    t54 = doc.tables[54]
    t54_headers = [
        "Module No.", "Title of the Module", "Textbook", "Reference Book",
        "E-books", "Journal", "E-Journal", "Available in our Library", "V-refer"
    ]
    for c_i, h in enumerate(t54_headers):
        if c_i < len(t54.rows[0].cells):
            set_cell_text(t54.rows[0].cells[c_i], h)

    tb_display_list = [
        (b.get("title") if isinstance(b, dict) else parse_textbook_citation(str(b))["title"])
        for b in tb_candidates
    ]
    ref_display_list = [
        (b.get("title") if isinstance(b, dict) else parse_textbook_citation(str(b))["title"])
        for b in ref_list
    ]
    for m_idx in range(len(t54.rows) - 2):
        r_idx = m_idx + 2
        r = t54.rows[r_idx]
        if m_idx < len(modules):
            m_num = m_idx + 1
            m_title = modules[m_idx].get("title", f"Module {m_num}")
            tb_full = tb_display_list[m_idx % len(tb_display_list)] if tb_display_list else "NA"
            ref_full = ref_display_list[m_idx % len(ref_display_list)] if ref_display_list else "NA"
            set_cell_text(r.cells[0], str(m_num))
            set_cell_text(r.cells[1], m_title)
            if len(r.cells) > 2:
                set_cell_text(r.cells[2], tb_full)
            if len(r.cells) > 3:
                set_cell_text(r.cells[3], ref_full)
            for c_i in range(4, len(r.cells)):
                set_cell_text(r.cells[c_i], "NA")
        else:
            for cell in r.cells:
                set_cell_text(cell, "-")

    # ==========================================
    # 4.k Top University Courses (Table 56) & 4.l, 4.m Faculty Training/Certs (Tables 58, 60)
    # ==========================================
    t56 = doc.tables[56]
    for r_idx in range(1, len(t56.rows)):
        u_idx = r_idx - 1
        r = t56.rows[r_idx]
        if u_idx < len(uni_courses) and isinstance(uni_courses[u_idx], dict):
            uc = uni_courses[u_idx]
            uc_url = uc.get("url") or extract_first_url(str(uc.get("remarks") or ""))
            set_cell_text(r.cells[0], _safe_str(uc.get("university"), "NA"))
            set_cell_hyperlink(r.cells[1], _safe_str(uc.get("course_name"), "NA"), uc_url, default="NA")
            set_cell_text(r.cells[2], _safe_str(uc.get("faculty"), "NA"))
            if len(r.cells) > 3:
                set_cell_text(r.cells[3], _safe_str(uc.get("date_of_delivery"), "NA"))
            if len(r.cells) > 4:
                if is_valid_http_url(uc_url):
                    set_cell_hyperlink(r.cells[4], _safe_str(uc.get("remarks") or "View Course Page", "View Course Page"), uc_url, default="NA")
                else:
                    set_cell_text(r.cells[4], _safe_str(uc.get("remarks"), "NA"))
        else:
            for cell in r.cells:
                set_cell_text(cell, "NA")

    # Keep faculty-only items as NA by design: 4.l certifications (Table 58), 4.m refresher/training (Table 60)
    for tbl in [doc.tables[58], doc.tables[60]]:
        for r in tbl.rows[1:]:
            for cell in r.cells:
                set_cell_text(cell, "NA")

    # ==========================================
    # 4.n Best Practices (Table 62) - Clear Subheader & All Data Rows (NA by design)
    # ==========================================
    t62 = doc.tables[62]
    if len(t62.rows) > 1:
        set_cell_text(t62.rows[1].cells[0], "No.")
        set_cell_text(t62.rows[1].cells[1], "Item")
        set_cell_text(t62.rows[1].cells[2], "NA")
        set_cell_text(t62.rows[1].cells[3], "NA")
        set_cell_text(t62.rows[1].cells[4], "NA")
    for r in t62.rows[2:]:
        for cell in r.cells:
            set_cell_text(cell, "NA")

    # ==========================================
    # 4.o Web Links (Table 64) & 4.p MOOC Courses (Table 66) — real clickable hyperlinks
    # ==========================================
    t64 = doc.tables[64]
    web_links: List[Dict[str, Any]] = []
    for wl in (context.get("web_links") or []):
        if isinstance(wl, dict):
            web_links.append(wl)
        elif isinstance(wl, str) and wl.strip():
            web_links.append({"website": wl.strip(), "url": extract_first_url(wl.strip()), "modules": "All Modules"})
    # Also include verified online references extracted from the course's uploaded syllabus
    seen_wl_urls = {(w.get("url") or "").strip().lower() for w in web_links if w.get("url")}
    for oref in online_refs_from_syllabus:
        o_url = extract_first_url(str(oref))
        if o_url and o_url.lower() not in seen_wl_urls:
            web_links.append({"title": str(oref), "website": str(oref), "url": o_url, "modules": all_mods_span})
            seen_wl_urls.add(o_url.lower())

    needed_wl_rows = max(len(t64.rows), len(web_links) + 1)
    while len(t64.rows) < needed_wl_rows:
        clone_table_row(t64, len(t64.rows) - 1)
    for r_idx in range(1, len(t64.rows)):
        l_idx = r_idx - 1
        r = t64.rows[r_idx]
        if l_idx < len(web_links):
            wl = web_links[l_idx]
            wl_raw = _safe_str(wl.get("title") or wl.get("website") or wl.get("url"), "NA")
            wl_url = wl.get("url") or extract_first_url(wl_raw)
            set_cell_text(r.cells[0], str(r_idx))
            set_cell_hyperlink(r.cells[1], wl_raw, wl_url, default="NA")
            set_cell_text(r.cells[2], _safe_str(wl.get("modules"), all_mods_span))
        else:
            set_cell_text(r.cells[0], str(r_idx) if r_idx == 1 and not web_links else "-")
            set_cell_text(r.cells[1], "NA")
            set_cell_text(r.cells[2], "NA")

    moocs = context.get("mooc_courses") or context.get("mooc_recommendations") or []
    t66 = doc.tables[66]
    needed_mooc_rows = max(len(t66.rows), len(moocs) + 1)
    while len(t66.rows) < needed_mooc_rows:
        clone_table_row(t66, len(t66.rows) - 1)
    for m_idx in range(len(t66.rows) - 1):
        r = t66.rows[m_idx + 1]
        if m_idx < len(moocs):
            m = moocs[m_idx]
            if isinstance(m, dict):
                m_url = m.get("url") or m.get("link") or extract_first_url(str(m.get("title") or ""))
                m_label = _safe_str(m.get("title") or m.get("name") or m.get("link") or m.get("url"), "NA")
                set_cell_text(r.cells[0], str(m_idx + 1))
                set_cell_hyperlink(r.cells[1], m_label, m_url, default="NA")
                set_cell_text(r.cells[2], _safe_str(m.get("conducted_by") or m.get("platform"), "NA"))
                set_cell_text(r.cells[3], _safe_str(m.get("duration"), "NA"))
                set_cell_text(r.cells[4], _safe_str(m.get("certificate"), "Y"))
            else:
                m_str = str(m)
                set_cell_text(r.cells[0], str(m_idx + 1))
                set_cell_hyperlink(r.cells[1], m_str, extract_first_url(m_str), default="NA")
                for c_i in range(2, len(r.cells)):
                    set_cell_text(r.cells[c_i], "NA")
        else:
            for cell in r.cells:
                set_cell_text(cell, "NA")

    # ==========================================
    # 5 Consolidated Lesson Plan (Table 68 Dates & Table 69 Topics)
    # ==========================================
    t68 = doc.tables[68]
    sem_duration = context.get("semester_duration") or {}
    set_cell_text(t68.rows[1].cells[1], _safe_str(sem_duration.get("from_date"), "As per Academic Calendar"))
    set_cell_text(t68.rows[1].cells[2], _safe_str(sem_duration.get("to_date"), "As per Academic Calendar"))
    set_cell_text(t68.rows[1].cells[3], str(sem_duration.get("total_weeks") or "15"))

    t69 = doc.tables[69]
    for r in t69.rows:
        for tc in r._tr.xpath(".//w:tc"):
            for vm in tc.xpath(".//w:vMerge"):
                vm.getparent().remove(vm)

    lesson_plan = generate_consolidated_lesson_plan_data(context)
    needed_rows = len(lesson_plan) + 2
    while len(t69.rows) < needed_rows:
        clone_table_row(t69, t69.rows[-1])
    while len(t69.rows) > needed_rows:
        remove_row(t69, t69.rows[-1])

    for idx, lp in enumerate(lesson_plan):
        r = t69.rows[idx + 2]
        set_cell_text(r.cells[0], str(lp.get("week", (idx // 3) + 1)))
        set_cell_text(r.cells[1], str(lp.get("lec", idx + 1)))
        set_cell_text(r.cells[2], str(lp.get("mod", f"M{(idx // 8) + 1}")))
        set_cell_text(r.cells[3], str(lp.get("topic", "NA")))
        set_cell_text(r.cells[4], "")  # Handwritten completion date
        set_cell_text(r.cells[5], str(lp.get("co", "CO1")))
        set_cell_text(r.cells[6], str(lp.get("bloom", "Understand/Apply")))
        if len(r.cells) > 7:
            set_cell_text(r.cells[7], f"L{idx+1}")
        if len(r.cells) > 8:
            set_cell_text(r.cells[8], str(lp.get("reading", "T1, T2")))

    # ==========================================
    # 6 Rubric for Grading & Marking (Tables 71, 72, 73) — Official Reference Structure
    # ==========================================
    # Table 71: Theory ISA (15M) -> 8 columns matching CG AAP / Latest AAP reference
    # (Class Participation 5, Assignments 5, Video Lecture Summary 1, Seminar 1, Poster 1,
    #  Pop Quiz / Crossword 1, Research Paper Summary 1, Total 15)
    t71 = doc.tables[71]
    theory_comps = rubrics["theory_isa_components"]  # 7 items + Total = 8 cols
    _resize_simple_rubric_table(t71, len(theory_comps) + 1)
    set_cell_text(t71.rows[0].cells[0], rubrics["theory_isa_header"])
    for idx, (comp_label, comp_mark) in enumerate(theory_comps):
        set_cell_text(t71.rows[1].cells[idx], comp_label)
        set_cell_text(t71.rows[2].cells[idx], str(comp_mark))
    set_cell_text(t71.rows[1].cells[len(theory_comps)], "Total")
    set_cell_text(t71.rows[2].cells[len(theory_comps)], rubrics["theory_isa_total"])

    # Table 72: Practical ISA (25M) -> 12 columns (Class Participation 5, Lab-1..Lab-10 2 each, Total 25)
    t72 = doc.tables[72]
    lab_cnt = int(rubrics["practical_lab_count"])  # 10
    _resize_simple_rubric_table(t72, lab_cnt + 2)
    set_cell_text(t72.rows[0].cells[0], rubrics["practical_isa_header"])
    set_cell_text(t72.rows[1].cells[0], "Class Participation")
    set_cell_text(t72.rows[2].cells[0], rubrics["practical_class_participation"])
    for lab_i in range(1, lab_cnt + 1):
        set_cell_text(t72.rows[1].cells[lab_i], f"Lab-{lab_i}")
        set_cell_text(t72.rows[2].cells[lab_i], rubrics["practical_lab_mark"])
    set_cell_text(t72.rows[1].cells[lab_cnt + 1], "Total")
    set_cell_text(t72.rows[2].cells[lab_cnt + 1], rubrics["practical_isa_total"])

    # Table 73: Overall Assessment Summary (Class Participation/ISA 15, MSE-1 20, MSE-2 20 [avg=20], ESE 40, Total 75
    # or course's explicit uploaded assessment scheme)
    t73 = doc.tables[73]
    set_cell_text(t73.rows[0].cells[0], "Class Participation / ISA")
    set_cell_text(t73.rows[0].cells[1], "MSE-1")
    set_cell_text(t73.rows[0].cells[2], "MSE-2")
    set_cell_text(t73.rows[0].cells[3], "ESE")
    set_cell_text(t73.rows[0].cells[4], "Total")
    set_cell_text(t73.rows[1].cells[0], rubrics["t73_participation"])
    set_cell_text(t73.rows[1].cells[1], rubrics["t73_mse1"])
    set_cell_text(t73.rows[1].cells[2], rubrics["t73_mse2"])
    set_cell_text(t73.rows[1].cells[3], rubrics["t73_ese"])
    set_cell_text(t73.rows[1].cells[4], rubrics["t73_total"])

    # ==========================================
    # 7 Assignments / Tutorials (Tables 75 & 76)
    # ==========================================
    assignments_t75, analysis_t76 = generate_assignments_data(context)
    t75 = doc.tables[75]
    for a_idx in range(len(t75.rows) - 1):
        r = t75.rows[a_idx + 1]
        if a_idx < len(assignments_t75):
            a = assignments_t75[a_idx]
            set_cell_text(r.cells[0], str(a.get("no", a_idx + 1)))
            set_cell_text(r.cells[1], str(a.get("title", f"Assignment {a_idx+1}")))
            set_cell_text(r.cells[2], str(a.get("co", "CO1")))
            set_cell_text(r.cells[3], str(a.get("bloom", "Apply")))
            if len(r.cells) > 4:
                set_cell_text(r.cells[4], str(a.get("given_week", "")))
            if len(r.cells) > 5:
                set_cell_text(r.cells[5], str(a.get("submit_week", "")))
        else:
            set_cell_text(r.cells[0], "-")
            set_cell_text(r.cells[1], "NA")
            for c_i in range(2, len(r.cells)):
                set_cell_text(r.cells[c_i], "-")

    t76 = doc.tables[76]
    for r_idx in range(len(t76.rows) - 2):
        r = t76.rows[r_idx + 2]
        if r_idx < len(analysis_t76):
            row_data = analysis_t76[r_idx]
            set_cell_text(r.cells[0], str(row_data["no"]))
            set_cell_text(r.cells[1], str(row_data["week"]))
            set_cell_text(r.cells[2], str(row_data["ot"]))
            set_cell_text(r.cells[3], str(row_data["cs"]))
            set_cell_text(r.cells[4], str(row_data["dtp"]))
            set_cell_text(r.cells[5], str(row_data["mod"]))
            set_cell_text(r.cells[6], str(row_data["tb"]))
            set_cell_text(r.cells[7], str(row_data["rb"]))
            set_cell_text(r.cells[8], str(row_data["other"]))
            set_cell_text(r.cells[9], str(row_data["real_life"]))
            set_cell_text(r.cells[10], str(row_data["thought"]))
        else:
            for c in r.cells:
                set_cell_text(c, "-")

    # ==========================================
    # 8 In Semester Assessment (ISE) (Table 78)
    # ==========================================
    t78 = doc.tables[78]
    test_rows = generate_tests_data(context)
    for t_idx in range(len(t78.rows) - 1):
        r = t78.rows[t_idx + 1]
        if t_idx < len(test_rows):
            tr = test_rows[t_idx]
            set_cell_text(r.cells[0], tr["name"])
            set_cell_text(r.cells[1], tr["dates"])
            set_cell_text(r.cells[2], tr["modules"])
            set_cell_text(r.cells[3], tr["cos"])
            set_cell_text(r.cells[4], tr["pattern"])
            set_cell_text(r.cells[5], tr["policy"])
        else:
            for c in r.cells:
                set_cell_text(c, "-")

    # ==========================================
    # 9 Practical Activities (Table 80) — strictly only populated when course has practicals
    # ==========================================
    t80 = doc.tables[80]
    practicals_list = generate_practicals_data(context) if has_practicals else []
    for p_idx in range(len(t80.rows) - 2):
        r = t80.rows[p_idx + 2]
        if p_idx < len(practicals_list):
            p = practicals_list[p_idx]
            set_cell_text(r.cells[0], str(p["no"]))
            set_cell_text(r.cells[1], str(p["mod"]))
            set_cell_text(r.cells[2], str(p["title"]))
            set_cell_text(r.cells[3], str(p["pbl"]))
            set_cell_text(r.cells[4], str(p["newly_added"]))
            set_cell_text(r.cells[5], str(p["topic"]))
            set_cell_text(r.cells[6], str(p["co"]))
        else:
            for c_i, c in enumerate(r.cells):
                set_cell_text(c, "NA" if (p_idx == 0 and not has_practicals and c_i == 2) else "-")

    # ==========================================
    # 10 Uncovering Syllabus Pedagogical Activities (Table 82)
    # ==========================================
    t82 = doc.tables[82]
    ped_acts = context.get("pedagogical_activities") or []
    for idx in range(len(t82.rows) - 1):
        r = t82.rows[idx + 1]
        if idx < len(ped_acts):
            pa = ped_acts[idx]
            set_cell_text(r.cells[0], str(idx + 1))
            set_cell_text(r.cells[1], _safe_str(pa.get("type"), "NA"))
            set_cell_text(r.cells[2], _safe_str(pa.get("type"), "NA"))
            set_cell_text(r.cells[3], _safe_str(pa.get("activity"), "NA"))
            set_cell_text(r.cells[4], _safe_str(pa.get("beneficiaries"), "NA"))
            if len(r.cells) > 5:
                set_cell_text(r.cells[5], _safe_str(pa.get("remarks"), "NA"))
        else:
            # Row 22 is residual template text ['11', '11', 'AAP', 'AAP', 'AAP'] - clean to '-'
            set_cell_text(r.cells[0], str(idx + 1) if idx == 0 and not ped_acts else "-")
            for c_i in range(1, len(r.cells)):
                set_cell_text(r.cells[c_i], "NA" if (idx == 0 and not ped_acts) else "-")

    # ==========================================
    # 11 & 12 Upload Records (Tables 83, 85) & Signatures (Tables 86, 87)
    # ==========================================
    t83 = doc.tables[83]
    if len(t83.rows) > 1:
        set_cell_text(t83.rows[1].cells[0], "1")
        set_cell_text(t83.rows[1].cells[1], program)
        set_cell_text(t83.rows[1].cells[2], f"{course_name} ({course_code})")
        set_cell_text(t83.rows[1].cells[3], "Yes")
        set_cell_text(t83.rows[1].cells[4], "As per Academic Calendar")
        for r in t83.rows[2:]:
            for c in r.cells:
                set_cell_text(c, "-")

    t85 = doc.tables[85]
    if len(t85.rows) > 1:
        set_cell_text(t85.rows[1].cells[0], "1")
        set_cell_text(t85.rows[1].cells[1], program)
        set_cell_text(t85.rows[1].cells[2], f"{course_name} ({course_code})")
        set_cell_text(t85.rows[1].cells[3], "Yes")
        set_cell_text(t85.rows[1].cells[4], "As per Academic Calendar")
        for r in t85.rows[2:]:
            for c in r.cells:
                set_cell_text(c, "-")

    t86 = doc.tables[86]
    if faculty_name:
        set_cell_text(t86.rows[0].cells[0], f"Faculty 1: {faculty_name}")
    else:
        set_cell_text(t86.rows[0].cells[0], "Faculty 1: NA")

    # ==========================================
    # Annexure: Assessment Criteria (Table 88) — identical to Detailed Syllabus Table 8
    # ==========================================
    annexure_data = generate_annexure_lo_data(context)
    t88 = doc.tables[88]
    if len(t88.rows) > 0 and len(t88.rows[0].cells) >= 3:
        set_cell_text(t88.rows[0].cells[0], "Learning Outcomes:\nThe Learner will:")
        set_cell_text(t88.rows[0].cells[1], "Assessment Criteria:\nThe Learner can:")
        set_cell_text(t88.rows[0].cells[2], "Evaluated under ISA/MSE/ESE/LAB")
    needed_lo_rows = max(2, len(annexure_data) + 1)
    while len(t88.rows) < needed_lo_rows:
        clone_table_row(t88, t88.rows[-1])
    while len(t88.rows) > needed_lo_rows:
        remove_row(t88, t88.rows[-1])

    if annexure_data:
        for a_idx, item in enumerate(annexure_data):
            r = t88.rows[a_idx + 1]
            set_cell_text(r.cells[0], item["lo"])
            set_cell_text(r.cells[1], item["criteria"])
            set_cell_text(r.cells[2], item["evaluated_in"])
    else:
        set_cell_text(t88.rows[1].cells[0], "NA")
        set_cell_text(t88.rows[1].cells[1], "NA")
        set_cell_text(t88.rows[1].cells[2], "-")

    # Final scrubber pass to guarantee zero residual template strings (hyperlink-safe)
    scrub_template_residuals(doc, course_name, course_code, faculty_name or None, semester=semester, department=program)

    # Universal anti-leak sanitizer (hyperlink-safe)
    sanitize_document_text(doc)

    doc.save(str(output_path))
    return output_path

