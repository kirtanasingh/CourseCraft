import copy
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import docx
from docx.table import Table

from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Inches, Pt, RGBColor
from docx.enum.table import WD_ALIGN_VERTICAL

from app.services.generators.base_generator import (
    prepare_document_from_template,
    set_cell_text,
    set_cell_hyperlink,
    add_hyperlink,
    is_valid_http_url,
    extract_first_url,
    strip_tracking_params,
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
    format_course_name_with_code,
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
    generate_pedagogical_activities_data,
    generate_module_real_life_scenarios,
    format_course_code_name_list,
    shorten_program_name,
    apply_standard_footer,
)
from app.services.external_verifier_service import enrich_research_paper
from app.services.aap_section4_verifier import (
    BEST_PRACTICE_ITEMS,
    is_search_or_listing_url,
    is_listing_title,
    map_text_to_module_numbers,
)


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
    faculty_display = faculty_name if faculty_name else "--"
    cluster_mentor = str(course.get("cluster_mentor") or context.get("cluster_mentor") or "").strip()
    if cluster_mentor.lower() in ("", "na", "none") or cluster_mentor.lower().startswith("faculty to"):
        cluster_mentor = "--"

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

    # Footers updated uniformly with real Word PAGE fields after scrubbing right before save.

    # ==========================================
    # Paragraph 6 (v-Refer Link) & Paragraph 7 (Teams Link) — clickable when valid URL supplied
    # ==========================================
    if len(doc.paragraphs) > 6:
        v_refer = strip_tracking_params(str(course.get("vrefer_link") or course.get("v_refer_link") or "").strip())
        p6 = doc.paragraphs[6]
        if is_valid_http_url(v_refer):
            p6.text = ""
            p6.add_run("The v-Refer Link: ")
            add_hyperlink(p6, v_refer, f"{course_code} v-Refer Portal")
        else:
            p6.text = f"The v-Refer Link: {v_refer if (v_refer and not v_refer.lower().startswith('faculty to')) else '--'}"
    if len(doc.paragraphs) > 7:
        teams_link = strip_tracking_params(str(course.get("teams_link") or course.get("microsite_link") or "").strip())
        p7 = doc.paragraphs[7]
        if is_valid_http_url(teams_link):
            p7.text = ""
            p7.add_run("Creation of microsite or teams link – (Division wise): ")
            add_hyperlink(p7, teams_link, f"{course_code} Microsoft Teams / Microsite")
        else:
            p7.text = f"Creation of microsite or teams link – (Division wise): {teams_link if (teams_link and not teams_link.lower().startswith('faculty to')) else '--'}"

    # ==========================================
    # Table 0: Title Block (cell 0,1) — Course, Semester, Engineering Year (FE/SE/TE/BE), Programme, Theory Faculty, Cluster Mentor
    # ==========================================
    from app.services.aap_deterministic_hydrator import semester_to_engineering_year
    eng_year = str(course.get("engineering_year") or semester_to_engineering_year(semester)).strip()
    t0 = doc.tables[0]
    title_cell = t0.rows[0].cells[1]
    title_text = (
        f"Consolidated Academic Administration Plan for the Course {format_course_name_with_code(course_name, course_code)} "
        f"— {eng_year} Sem. {sem_roman} - Program {program}  {academic_year}\n"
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
    # 1.f Teaching & Exam Schemes (Tables 14, 15, 16, 17, 18) — STRICTLY from confirmed_structure_facts when available
    # ==========================================
    sf_all = context.get("confirmed_structure_facts") if isinstance(context.get("confirmed_structure_facts"), dict) else {}
    sf_course = sf_all.get("course") if isinstance(sf_all.get("course"), dict) else {}
    sf_lab = sf_all.get("paired_lab_course") if isinstance(sf_all.get("paired_lab_course"), dict) else (course.get("paired_lab_course") if isinstance(course.get("paired_lab_course"), dict) else None)

    t14 = doc.tables[14]
    t_hrs_wk_num = int(round(float(sf_course["theory_hours"]))) if sf_course.get("theory_hours") is not None else (int(course.get("theory_hours_per_week")) if course.get("theory_hours_per_week") else (max(1, round(total_teaching_hours / 15)) if total_teaching_hours else 2))
    tut_hrs_wk_num = int(round(float(sf_course["tutorial_hours"]))) if sf_course.get("tutorial_hours") is not None else int(course.get("tutorial_hours_per_week") or 0)
    t_credits_num = int(round(float(sf_course["credits"]))) if sf_course.get("credits") is not None else (int(course.get("theory_credits") or course.get("credits")) if (course.get("theory_credits") or course.get("credits")) else t_hrs_wk_num)
    p_hrs_wk_val = sf_lab.get("practical_hours") if sf_lab and sf_lab.get("practical_hours") is not None else course.get("practical_hours_per_week")
    p_credits_val = sf_lab.get("credits") if sf_lab and sf_lab.get("credits") is not None else course.get("practical_credits")
    p_hrs_wk_str = str(int(round(float(p_hrs_wk_val)))) if p_hrs_wk_val is not None else "02"
    p_credits_str = str(int(round(float(p_credits_val)))) if p_credits_val is not None else "01"

    def _resolve_paired_lab_code(code: str) -> str:
        if sf_lab and sf_lab.get("code"):
            return str(sf_lab["code"]).strip()
        c = str(code or "").strip()
        if len(c) >= 4 and c.endswith("T") and c[-2].isdigit():
            return c[:-1] + "P"
        return c if c.endswith("P") else f"{c}P"

    lab_code = _resolve_paired_lab_code(course_code)
    lab_title = (sf_lab.get("title") if sf_lab and sf_lab.get("title") else None) or (f"{course_name} Lab" if "lab" not in course_name.lower() else course_name)

    if has_theory:
        set_cell_text(t14.rows[2].cells[0], course_code)
        set_cell_text(t14.rows[2].cells[1], course_name)
        t_hrs_wk = str(t_hrs_wk_num)
        t_credits = str(t_credits_num)
        tut_str = str(tut_hrs_wk_num) if tut_hrs_wk_num > 0 else "-"
        if len(t14.rows[2].cells) >= 9:
            set_cell_text(t14.rows[2].cells[2], t_hrs_wk)
            set_cell_text(t14.rows[2].cells[3], "-")
            set_cell_text(t14.rows[2].cells[4], tut_str)
            set_cell_text(t14.rows[2].cells[5], t_credits)
            set_cell_text(t14.rows[2].cells[6], "-")
            set_cell_text(t14.rows[2].cells[7], "-")
            set_cell_text(t14.rows[2].cells[8], t_credits)
    else:
        for c_i in range(len(t14.rows[2].cells)):
            set_cell_text(t14.rows[2].cells[c_i], "NA" if c_i == 1 else "-")

    if has_practicals:
        set_cell_text(t14.rows[3].cells[0], lab_code)
        set_cell_text(t14.rows[3].cells[1], lab_title)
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
        set_cell_text(t15.rows[4].cells[0], lab_code)
        set_cell_text(t15.rows[4].cells[1], lab_title)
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
        unique_divs = ["--"]

    while len(t20.rows) - 2 < len(unique_divs):
        clone_table_row(t20, len(t20.rows) - 1)
    while len(t20.rows) - 2 > len(unique_divs) and len(t20.rows) > 3:
        remove_row(t20, len(t20.rows) - 1)

    lect_fac_cell = f"{t_hrs_wk_num} ({faculty_name})" if faculty_name else "--"
    prac_fac_cell = f"{p_hrs_wk_str} ({faculty_name})" if faculty_name else "--"
    for d_idx, div_lbl in enumerate(unique_divs):
        r = t20.rows[2 + d_idx]
        set_cell_text(r.cells[0], div_lbl)
        set_cell_text(r.cells[1], lect_fac_cell if has_theory else "--")
        if len(r.cells) > 2:
            set_cell_text(r.cells[2], prac_fac_cell if has_practicals else "--")
            for c_i in range(3, len(r.cells)):
                set_cell_text(r.cells[c_i], "--")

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
        set_cell_text(t22.rows[1].cells[0], "--")
        set_cell_text(t22.rows[1].cells[1], "--")
        set_cell_text(t22.rows[1].cells[2], "--")
        set_cell_text(t22.rows[1].cells[3], "--")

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
    def _clean_dash(val: Any, default: str = "--") -> str:
        s = str(val or "").strip()
        if not s or s.lower() in ("na", "none", "n/a") or s.lower().startswith("faculty to"):
            return default
        return s

    prereqs = context.get("prerequisites") or course.get("prerequisites") or []
    if isinstance(prereqs, str):
        prereqs = [p.strip() for p in re.split(r"[;,]\s*(?![^()]*\))", prereqs) if p.strip() and p.strip().lower() not in ("none", "na")]
    is_sem1 = str(semester).strip() in ("1", "I") or str(course_code).strip().upper().startswith("AEC01")
    if not prereqs and is_sem1:
        prereqs = [{"course_name": "None (first-semester course)", "semester": "Sem 1", "topics": "--"}]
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
                sem_p = _clean_dash(p.get("semester"), "--")
                raw_cn = str(p.get("course_name") or "").strip()
                if "none (first-semester course)" in raw_cn.lower():
                    cname = "None (first-semester course)"
                else:
                    cname = format_course_code_name_list([p], "Prerequisite Course", empty_default="--")
                    if cname.endswith("(--)"):
                        cname = cname[:-4].strip()
                topics_p = _clean_dash(p.get("topics"), "--")
                set_cell_text(r.cells[0], str(p_idx + 1))
                set_cell_text(r.cells[1], sem_p)
                set_cell_text(r.cells[2], cname)
                set_cell_text(r.cells[3], topics_p)
            else:
                set_cell_text(r.cells[0], str(p_idx + 1))
                set_cell_text(r.cells[1], "--")
                set_cell_text(r.cells[2], format_course_code_name_list([str(p)], "Prerequisite Course", empty_default="--"))
                set_cell_text(r.cells[3], "--")
    else:
        r = t26.rows[1]
        set_cell_text(r.cells[0], "1")
        set_cell_text(r.cells[1], "--")
        set_cell_text(r.cells[2], "--")
        set_cell_text(r.cells[3], "--")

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
                sem_f = _clean_dash(fc.get("semester"), "--")
                fc_name = format_course_code_name_list([fc], "Future Course", empty_default="--")
                if fc_name.endswith("(--)"):
                    fc_name = fc_name[:-4].strip()
                set_cell_text(r.cells[1], sem_f)
                set_cell_text(r.cells[2], fc_name)
            else:
                set_cell_text(r.cells[1], "--")
                set_cell_text(r.cells[2], format_course_code_name_list([str(fc)], "Future Course", empty_default="--"))
    else:
        r = t28.rows[1]
        set_cell_text(r.cells[0], "1")
        set_cell_text(r.cells[1], "--")
        set_cell_text(r.cells[2], "--")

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
    # 3 Past Results (Tables 32 & 33) — from faculty form, else "--"
    # ==========================================
    t32 = doc.tables[32]
    t33 = doc.tables[33]
    past_results = context.get("past_results") or course.get("past_results")
    if isinstance(past_results, dict) and not (
        past_results.get("target_pass_pct") or past_results.get("history")
    ) and (
        past_results.get("previous_year") or past_results.get("pass_percentage") or past_results.get("remarks")
    ):
        prev_yr = str(past_results.get("previous_year") or "").strip()
        pass_pct = str(past_results.get("pass_percentage") or "").strip()
        remarks_pr = str(past_results.get("remarks") or "").strip()
        fac_init = str(course.get("faculty_name") or "").strip()
        if fac_init and not fac_init.lower().startswith("faculty to"):
            fac_init = "".join(w[0].upper() for w in re.findall(r"[A-Za-z]+", fac_init.split(",")[0]) if w.lower() not in ("dr", "prof", "mr", "ms", "mrs")) or fac_init[:6]
        else:
            fac_init = "--"
        past_results = {
            "target_pass_pct": pass_pct or "--",
            "target_topper": remarks_pr or "--",
            "history": [{"year": prev_yr, "pass_pct": pass_pct, "topper_marks": remarks_pr}] if (prev_yr or pass_pct) else [],
            "division_history": [
                {
                    "year": prev_yr or "--",
                    "col_1": fac_init,
                    "col_2": pass_pct or "--",
                    "col_3": fac_init,
                    "col_4": pass_pct or "--",
                }
            ] if (prev_yr or pass_pct) else [],
        }

    if isinstance(past_results, dict) and (past_results.get("target_pass_pct") or past_results.get("history")):
        target_pass = _clean_dash(past_results.get("target_pass_pct"), "--")
        target_topper = _clean_dash(past_results.get("target_topper"), "--")
        hist = past_results.get("history") or []
        if len(t32.rows) > 1:
            set_cell_text(t32.rows[1].cells[1], target_pass)
            for idx_h, cell in enumerate(t32.rows[1].cells[2:]):
                h_item = hist[idx_h] if idx_h < len(hist) and isinstance(hist[idx_h], dict) else {}
                set_cell_text(cell, _clean_dash(h_item.get("pass_pct"), "--"))
        if len(t32.rows) > 2:
            set_cell_text(t32.rows[2].cells[1], target_topper)
            for idx_h, cell in enumerate(t32.rows[2].cells[2:]):
                h_item = hist[idx_h] if idx_h < len(hist) and isinstance(hist[idx_h], dict) else {}
                set_cell_text(cell, _clean_dash(h_item.get("topper_marks"), "--"))
        div_hist = past_results.get("division_history") or []
        while len(t33.rows) > max(3, 2 + len(div_hist)):
            remove_row(t33, len(t33.rows) - 1)
        for r_i, r in enumerate(t33.rows[2:]):
            if r_i < len(div_hist) and isinstance(div_hist[r_i], dict):
                dh = div_hist[r_i]
                set_cell_text(r.cells[0], _clean_dash(dh.get("year"), "--"))
                for c_i in range(1, len(r.cells)):
                    set_cell_text(r.cells[c_i], _clean_dash(dh.get(f"col_{c_i}"), "--"))
            else:
                for c in r.cells:
                    set_cell_text(c, "")
    else:
        if len(t32.rows) > 1:
            set_cell_text(t32.rows[1].cells[1], "--")
            for c in t32.rows[1].cells[2:]:
                set_cell_text(c, "--")
        if len(t32.rows) > 2:
            set_cell_text(t32.rows[2].cells[1], "--")
            for c in t32.rows[2].cells[2:]:
                set_cell_text(c, "--")
        while len(t33.rows) > 3:
            remove_row(t33, len(t33.rows) - 1)
        if len(t33.rows) > 2:
            set_cell_text(t33.rows[2].cells[0], "--")
            for c in t33.rows[2].cells[1:]:
                set_cell_text(c, "--")

    # ==========================================
    # 4.a Textbooks (Table 36) & 4.b References (Table 38) & 4.c E-books (Table 40)
    # Library availability defaults to "--" (faculty-only field).
    # ==========================================
    canonical_books = get_canonical_course_books(context)
    textbooks = canonical_books.get("textbooks") or []
    references = canonical_books.get("reference_books") or []
    online_refs_from_syllabus = canonical_books.get("online_references") or []
    all_mods_span = f"1 to {len(modules)}" if modules else "All Modules"

    def _strip_suggested(s: str) -> str:
        return re.sub(r"\s*\(suggested\)\s*$", "", str(s or ""), flags=re.IGNORECASE).strip()

    def _clean_book_val(val: Any, fallback: str = "--") -> str:
        s = str(val or "").strip()
        if not s or s.lower() in ("na", "none", "n/a") or s.lower().startswith("faculty to"):
            return fallback
        return s

    default_lib_avail = _clean_book_val(
        context.get("library_availability")
        or course.get("library_availability")
        or (context.get("faculty_details") or {}).get("library_availability"),
        "--",
    )
    default_vrefer_avail = "Yes" if is_valid_http_url(v_refer) else (v_refer if (v_refer and not v_refer.lower().startswith("faculty to")) else "--")
    default_cert_done = _clean_book_val(
        context.get("certifications_done")
        or course.get("certifications_done")
        or (context.get("faculty_details") or {}).get("certifications_done"),
        "--",
    )

    def _lib_dash(val: Any) -> str:
        s = str(val or "").strip()
        if not s or s.lower() in ("na", "none", "no", "-") or s.lower().startswith("faculty to"):
            return default_lib_avail
        return s

    # Build clean unique textbooks list (deduplicate by parsed book title too)
    tb_candidates: List[Any] = []
    seen_tb: set = set()
    seen_tb_titles: set = set()
    for b in textbooks:
        b_key = _strip_suggested(b.get("title") if isinstance(b, dict) else b)
        b_title_only = _strip_suggested(b.get("title") if isinstance(b, dict) else parse_textbook_citation(str(b))["title"]).lower()
        if b_key and b_key.lower() not in seen_tb and not is_uploaded_notes_or_test_file(b_key):
            tb_candidates.append(b)
            seen_tb.add(b_key.lower())
            if b_title_only:
                seen_tb_titles.add(b_title_only)

    t36 = doc.tables[36]
    target_tb_rows = max(1, len(tb_candidates))
    while len(t36.rows) - 1 < target_tb_rows:
        clone_table_row(t36, len(t36.rows) - 1)
    while len(t36.rows) - 1 > target_tb_rows and len(t36.rows) > 2:
        remove_row(t36, len(t36.rows) - 1)
    if tb_candidates:
        for b_idx, tb_item in enumerate(tb_candidates):
            r = t36.rows[b_idx + 1]
            t_code = f"T{b_idx+1}"
            if isinstance(tb_item, dict):
                tb_title = _strip_suggested(tb_item.get("title")) or "--"
                tb_url = strip_tracking_params(tb_item.get("url") or extract_first_url(tb_title) or "")
                mods_val = _clean_book_val(tb_item.get("modules"), "") or map_text_to_module_numbers(tb_title, modules)
                ed_val = _clean_book_val(tb_item.get("edition") or tb_item.get("year"), "--")
                if tb_item.get("year") and str(tb_item.get("year")) not in ed_val and ed_val != "--":
                    ed_val = f"{ed_val} ({tb_item['year']})"
                set_cell_text(r.cells[0], t_code)
                set_cell_hyperlink(r.cells[1], tb_title, tb_url, default=tb_title)
                set_cell_text(r.cells[2], _clean_book_val(tb_item.get("authors") or tb_item.get("author"), "--"))
                if len(r.cells) > 3:
                    set_cell_text(r.cells[3], _clean_book_val(tb_item.get("publisher"), "--"))
                if len(r.cells) > 4:
                    set_cell_text(r.cells[4], ed_val)
                if len(r.cells) > 5:
                    set_cell_text(r.cells[5], mods_val)
                if len(r.cells) > 6:
                    set_cell_text(r.cells[6], _lib_dash(tb_item.get("available_in_library")))
            else:
                tb_url = extract_first_url(str(tb_item)) or ""
                b_parsed = parse_textbook_citation(str(tb_item))
                t_clean = _strip_suggested(b_parsed["title"])
                set_cell_text(r.cells[0], t_code)
                set_cell_hyperlink(r.cells[1], t_clean, tb_url, default=t_clean)
                set_cell_text(r.cells[2], b_parsed["authors"] if b_parsed["authors"] != "NA" else "--")
                if len(r.cells) > 3:
                    set_cell_text(r.cells[3], b_parsed["publisher"] if b_parsed["publisher"] != "NA" else "--")
                if len(r.cells) > 4:
                    ed_val = b_parsed["edition"] if b_parsed["edition"] != "NA" else (b_parsed["year"] if b_parsed["year"] != "NA" else "--")
                    set_cell_text(r.cells[4], ed_val)
                if len(r.cells) > 5:
                    set_cell_text(r.cells[5], map_text_to_module_numbers(t_clean, modules))
                if len(r.cells) > 6:
                    set_cell_text(r.cells[6], default_lib_avail)
    else:
        r = t36.rows[1]
        set_cell_text(r.cells[0], "T1")
        for c_i in range(1, len(r.cells)):
            set_cell_text(r.cells[c_i], "--")

    # 4.b Reference Books (Table 38): prefer syllabus references first; deduplicate against textbooks
    t38 = doc.tables[38]
    ref_list: List[Any] = []
    seen_ref: set = set()
    for src in (references, context.get("reference_books") or []):
        for item in src:
            raw_t = _strip_suggested(item.get("title") if isinstance(item, dict) else parse_textbook_citation(str(item))["title"])
            if not raw_t or raw_t.lower() == "na" or is_uploaded_notes_or_test_file(str(item)):
                continue
            if raw_t.lower() in seen_ref:
                continue
            if references and src is not references:
                low_t = raw_t.lower()
                if low_t in seen_tb_titles or any(low_t in existing or existing in low_t for existing in (seen_tb_titles | seen_ref) if len(existing) >= 12):
                    continue
            seen_ref.add(raw_t.lower())
            ref_list.append(item)

    target_ref_rows = max(1, len(ref_list))
    while len(t38.rows) - 1 < target_ref_rows:
        clone_table_row(t38, len(t38.rows) - 1)
    while len(t38.rows) - 1 > target_ref_rows and len(t38.rows) > 2:
        remove_row(t38, len(t38.rows) - 1)
    if ref_list:
        for b_idx, item in enumerate(ref_list):
            r = t38.rows[b_idx + 1]
            r_code = f"R{b_idx+1}"
            set_cell_text(r.cells[0], r_code)
            if isinstance(item, dict):
                r_title = _strip_suggested(item.get("title")) or "--"
                r_url = strip_tracking_params(item.get("url") or extract_first_url(r_title) or "")
                mods_val = _clean_book_val(item.get("modules"), "") or map_text_to_module_numbers(r_title, modules)
                ed_val = _clean_book_val(item.get("edition") or item.get("year"), "--")
                if item.get("year") and str(item.get("year")) not in ed_val and ed_val != "--":
                    ed_val = f"{ed_val} ({item['year']})"
                set_cell_hyperlink(r.cells[1], r_title, r_url, default=r_title)
                set_cell_text(r.cells[2], _clean_book_val(item.get("authors") or item.get("author"), "--"))
                if len(r.cells) > 3:
                    set_cell_text(r.cells[3], _clean_book_val(item.get("publisher"), "--"))
                if len(r.cells) > 4:
                    set_cell_text(r.cells[4], ed_val)
                if len(r.cells) > 5:
                    set_cell_text(r.cells[5], mods_val)
                if len(r.cells) > 6:
                    set_cell_text(r.cells[6], _lib_dash(item.get("available_in_library")))
            else:
                r_url = extract_first_url(str(item)) or ""
                r_parsed = parse_textbook_citation(str(item))
                t_clean = _strip_suggested(r_parsed["title"])
                set_cell_hyperlink(r.cells[1], t_clean, r_url, default=t_clean)
                set_cell_text(r.cells[2], r_parsed["authors"] if r_parsed["authors"] != "NA" else "--")
                if len(r.cells) > 3:
                    set_cell_text(r.cells[3], r_parsed["publisher"] if r_parsed["publisher"] != "NA" else "--")
                if len(r.cells) > 4:
                    ed_val = r_parsed["edition"] if r_parsed["edition"] != "NA" else (r_parsed["year"] if r_parsed["year"] != "NA" else "--")
                    set_cell_text(r.cells[4], ed_val)
                if len(r.cells) > 5:
                    set_cell_text(r.cells[5], map_text_to_module_numbers(t_clean, modules))
                if len(r.cells) > 6:
                    set_cell_text(r.cells[6], default_lib_avail)
    else:
        r = t38.rows[1]
        set_cell_text(r.cells[0], "R1")
        for c_i in range(1, len(r.cells)):
            set_cell_text(r.cells[c_i], "--")

    # 4.c E-books (Table 40)
    t40 = doc.tables[40]
    ebooks = [
        eb for eb in (context.get("ebooks") or context.get("e_books") or [])
        if not is_uploaded_notes_or_test_file(str(eb))
    ]
    target_eb_rows = max(1, len(ebooks))
    while len(t40.rows) - 1 < target_eb_rows:
        clone_table_row(t40, len(t40.rows) - 1)
    while len(t40.rows) - 1 > target_eb_rows and len(t40.rows) > 2:
        remove_row(t40, len(t40.rows) - 1)
    if ebooks:
        for b_idx, eb in enumerate(ebooks):
            r = t40.rows[b_idx + 1]
            if isinstance(eb, dict):
                eb_title_raw = _strip_suggested(eb.get("title")) or "--"
                eb_url = strip_tracking_params(eb.get("url") or eb.get("link") or extract_first_url(eb_title_raw) or "")
                mods_val = _clean_book_val(eb.get("modules"), "") or map_text_to_module_numbers(eb_title_raw, modules)
                set_cell_text(r.cells[0], str(b_idx + 1))
                set_cell_hyperlink(r.cells[1], eb_title_raw, eb_url, default=eb_title_raw)
                set_cell_text(r.cells[2], _clean_book_val(eb.get("authors") or eb.get("author"), "--"))
                if len(r.cells) > 3:
                    set_cell_text(r.cells[3], _clean_book_val(eb.get("publisher"), "--"))
                if len(r.cells) > 4:
                    set_cell_text(r.cells[4], _clean_book_val(eb.get("edition") or eb.get("year"), "Online Edition"))
                if len(r.cells) > 5:
                    set_cell_text(r.cells[5], mods_val)
                if len(r.cells) > 6:
                    set_cell_text(r.cells[6], _lib_dash(eb.get("available_in_library")))
            else:
                eb_str = _strip_suggested(str(eb))
                eb_url = extract_first_url(eb_str) or ""
                set_cell_text(r.cells[0], str(b_idx + 1))
                set_cell_hyperlink(r.cells[1], eb_str, eb_url, default=eb_str)
                for c_i in range(2, len(r.cells)):
                    set_cell_text(r.cells[c_i], default_lib_avail if c_i == 6 else "--")
    else:
        r = t40.rows[1]
        set_cell_text(r.cells[0], "1")
        for c_i in range(1, len(r.cells)):
            set_cell_text(r.cells[c_i], "--")

    # ==========================================
    # 4.d Research Papers (Table 42) — <= 5 verified journal/conference papers (never pad!)
    # ==========================================
    from app.services.aap_section4_verifier import (
        format_paper_pub_date,
        is_valid_4d_paper_record,
        is_valid_paper_journal,
    )

    raw_papers = context.get("research_papers", []) or []
    papers = [
        enrich_research_paper(p)
        for p in raw_papers
        if isinstance(p, dict) and is_valid_4d_paper_record(p)
    ][:5]
    t42 = doc.tables[42]
    target_p_rows = max(1, len(papers))
    while len(t42.rows) - 2 < target_p_rows:
        clone_table_row(t42, len(t42.rows) - 1)
    while len(t42.rows) - 2 > target_p_rows and len(t42.rows) > 3:
        remove_row(t42, len(t42.rows) - 1)
    if papers:
        for p_idx, p in enumerate(papers):
            r = t42.rows[p_idx + 2]
            _allow_row_auto_height(r)
            p_title = str(p.get("paper_name") or p.get("title") or "").strip()
            p_authors = _clean_dash(p.get("authors"), "--")
            p_url = strip_tracking_params(p.get("url") or p.get("doi") or "")
            set_cell_hyperlink(r.cells[0], p_title, p_url, default=p_title, preserve_label=True)
            set_cell_text(r.cells[1], p_authors)
            pub_disp, _ = format_paper_pub_date(p.get("published_date"), p.get("year"))
            set_cell_text(r.cells[2], pub_disp)
            journal_raw = _clean_dash(p.get("journal") or p.get("published_in"), "")
            j_url = strip_tracking_params(p.get("journal_url") or "")
            j_label = friendly_link_label(journal_raw, j_url or p_url) if extract_first_url(journal_raw) else journal_raw
            if is_valid_paper_journal(j_label) and is_valid_http_url(j_url or p_url):
                set_cell_hyperlink(r.cells[3], j_label, j_url or p_url, default=j_label, preserve_label=True)
            else:
                set_cell_text(r.cells[3], j_label if is_valid_paper_journal(j_label) else "--")
            if len(r.cells) > 4:
                set_cell_text(r.cells[4], _clean_dash(p.get("problem_statement"), "--"))
            if len(r.cells) > 5:
                set_cell_text(r.cells[5], _lib_dash(p.get("available_in_library")))
    else:
        r = t42.rows[2]
        set_cell_text(r.cells[0], "No verified recent papers found")
        for cell in r.cells[1:]:
            set_cell_text(cell, "--")

    # ==========================================
    # 4.e Problem Statements (Table 44) — ONE <= 30-word student task per verified paper + "✔" ticks
    # ==========================================
    from app.services.aap_section4_verifier import generate_student_problem_statement, _is_valid_problem_statement

    def _one_line_problem_stmt(raw_stmt: str, paper_title: str = "") -> str:
        s = " ".join(str(raw_stmt or "").split()).strip()
        if not _is_valid_problem_statement(s) or s.lower().startswith("faculty to"):
            if paper_title:
                return generate_student_problem_statement("", paper_title, course_name, allow_llm=False)
            return "--"
        return s

    t44 = doc.tables[44]
    p_stmts: List[Dict[str, Any]] = []
    if papers:
        for idx, p in enumerate(papers):
            p_title = str(p.get("paper_name") or p.get("title") or "").strip()
            p_stmts.append({
                "statement": _one_line_problem_stmt(str(p.get("problem_statement") or ""), p_title),
                "quiz": "✔" if (has_theory and idx == 0) else "",
                "assignment": "✔" if has_theory else "",
                "mini_project": "✔" if (has_practicals and idx % 2 == 0) else "",
                "poster": "✔" if (has_theory and idx % 3 == 0) else "",
                "test": "✔" if (has_theory and idx % 2 == 1) else "",
                "any_other": "",
            })
    elif "research_papers" not in context and context.get("problem_statements"):
        for idx, ps in enumerate(context.get("problem_statements") or []):
            raw_s = ps.get("statement") or ps.get("problem_statement") if isinstance(ps, dict) else str(ps)
            p_stmts.append({
                "statement": _one_line_problem_stmt(str(raw_s)),
                "quiz": "✔" if (isinstance(ps, dict) and str(ps.get("used_in_quiz") or "").strip().lower() not in ("", "na", "no", "-")) else "",
                "assignment": "✔" if has_theory else "",
                "mini_project": "✔" if (has_practicals and idx % 2 == 0) else "",
                "poster": "",
                "test": "",
                "any_other": "",
            })

    target_ps_rows = max(1, len(p_stmts))
    while len(t44.rows) - 2 < target_ps_rows:
        clone_table_row(t44, len(t44.rows) - 1)
    while len(t44.rows) - 2 > target_ps_rows and len(t44.rows) > 3:
        remove_row(t44, len(t44.rows) - 1)
    if p_stmts:
        for s_idx, ps in enumerate(p_stmts):
            r = t44.rows[s_idx + 2]
            _allow_row_auto_height(r)
            set_cell_text(r.cells[0], ps["statement"])
            if len(r.cells) > 1: set_cell_text(r.cells[1], ps["quiz"])
            if len(r.cells) > 2: set_cell_text(r.cells[2], ps["assignment"])
            if len(r.cells) > 3: set_cell_text(r.cells[3], ps["mini_project"])
            if len(r.cells) > 4: set_cell_text(r.cells[4], ps["poster"])
            if len(r.cells) > 5: set_cell_text(r.cells[5], ps["test"])
            if len(r.cells) > 6: set_cell_text(r.cells[6], ps["any_other"])
    else:
        r = t44.rows[2]
        set_cell_text(r.cells[0], "--")
        for c_i in range(1, len(r.cells)):
            set_cell_text(r.cells[c_i], "")

    # ==========================================
    # 4.f Companies (Table 46) & 4.g Guest Speakers (Table 48)
    # ==========================================
    raw_companies = context.get("companies") or context.get("industry_map") or []
    companies = [
        c for c in raw_companies
        if isinstance(c, dict)
        and str(c.get("name") or c.get("company") or c.get("company_or_domain") or "").strip()
        and is_valid_http_url(c.get("url") or c.get("website") or extract_first_url(str(c.get("name") or "")))
    ]
    t46 = doc.tables[46]
    target_comp_rows = max(1, len(companies))
    while len(t46.rows) - 2 < target_comp_rows:
        clone_table_row(t46, len(t46.rows) - 1)
    while len(t46.rows) - 2 > target_comp_rows and len(t46.rows) > 3:
        remove_row(t46, len(t46.rows) - 1)
    if companies:
        for c_idx, c in enumerate(companies):
            r = t46.rows[c_idx + 2]
            c_name_txt = _safe_str(c.get("name") or c.get("company") or c.get("company_or_domain"), "")
            c_url = strip_tracking_params(c.get("url") or c.get("website") or extract_first_url(c_name_txt) or "")
            set_cell_hyperlink(r.cells[0], c_name_txt, c_url, default=c_name_txt)
            if len(r.cells) > 1: set_cell_text(r.cells[1], _clean_dash(c.get("student_internship"), "--"))
            if len(r.cells) > 2: set_cell_text(r.cells[2], _clean_dash(c.get("student_placement"), "--"))
            if len(r.cells) > 3: set_cell_text(r.cells[3], _clean_dash(c.get("faculty_internship"), "--"))
    else:
        r = t46.rows[2]
        for c_i in range(len(r.cells)):
            set_cell_text(r.cells[c_i], "--")

    raw_speakers = context.get("guest_speakers") or []
    speakers = [
        s for s in raw_speakers
        if isinstance(s, dict)
        and str(s.get("name") or "").strip()
        and str(s.get("company") or s.get("organization") or "").strip().lower() not in ("", "na", "none")
        and is_valid_http_url(s.get("reference_url") or s.get("url"))
    ]
    t48 = doc.tables[48]
    target_sp_rows = max(1, len(speakers))
    while len(t48.rows) - 1 < target_sp_rows:
        clone_table_row(t48, len(t48.rows) - 1)
    while len(t48.rows) - 1 > target_sp_rows and len(t48.rows) > 2:
        remove_row(t48, len(t48.rows) - 1)
    if speakers:
        for s_idx, s in enumerate(speakers):
            r = t48.rows[s_idx + 1]
            s_url = strip_tracking_params(s.get("reference_url") or s.get("url") or "")
            set_cell_hyperlink(r.cells[0], _safe_str(s.get("name"), ""), s_url, default=str(s.get("name")))
            set_cell_text(r.cells[1], _clean_dash(s.get("designation") or s.get("affiliation"), "--"))
            set_cell_text(r.cells[2], _clean_dash(s.get("company") or s.get("organization"), "--"))
    else:
        r = t48.rows[1]
        for c_i in range(len(r.cells)):
            set_cell_text(r.cells[c_i], "--")

    # ==========================================
    # 4.h Technical Competitions (Table 50) — 3 cols + 1-line relevance note under name; verified dates only
    # ==========================================
    raw_comps = context.get("technical_competitions") or context.get("competitions") or []
    competitions = []
    for comp in raw_comps:
        if isinstance(comp, dict):
            c_name_v = str(comp.get("name") or "").strip()
            c_date = str(comp.get("date") or "").strip()
            has_date_or_verified = bool(
                (comp.get("verified") is True and c_date)
                or (
                    c_date
                    and c_date.lower() not in ("na", "none", "tbd", "tba", "-", "annual")
                    and (bool(re.search(r"\d", c_date)) or "official site" in c_date.lower() or "annually" in c_date.lower())
                )
            )
            if c_name_v and has_date_or_verified:
                competitions.append(comp)
    t50 = doc.tables[50]
    target_tc_rows = max(1, len(competitions))
    while len(t50.rows) - 1 < target_tc_rows:
        clone_table_row(t50, len(t50.rows) - 1)
    while len(t50.rows) - 1 > target_tc_rows and len(t50.rows) > 2:
        remove_row(t50, len(t50.rows) - 1)
    if competitions:
        for c_idx, comp in enumerate(competitions):
            r = t50.rows[c_idx + 1]
            _allow_row_auto_height(r)
            comp_name = _safe_str(comp.get("name"), "")
            comp_url = strip_tracking_params(comp.get("url") or extract_first_url(comp_name) or "")
            rel_note = str(comp.get("relevance") or "").strip()
            suffix_txt = f"\nRelevance: {rel_note}" if rel_note else ""
            set_cell_hyperlink(r.cells[0], comp_name, comp_url, suffix=suffix_txt, default=comp_name)
            set_cell_text(r.cells[1], _clean_dash(comp.get("organized_by") or comp.get("organizer"), "--"))
            set_cell_text(r.cells[2], _clean_dash(comp.get("date"), "Dates on official site"))
    else:
        r = t50.rows[1]
        for c_i in range(len(r.cells)):
            set_cell_text(r.cells[c_i], "--")

    # ==========================================
    # 4.i Faculty at Top Schools (Table 52)
    # ==========================================
    raw_fac_top = context.get("faculty_top_schools") or context.get("top_university_courses") or []
    fac_top_list = [
        uc for uc in raw_fac_top
        if isinstance(uc, dict)
        and is_valid_http_url(uc.get("url") or extract_first_url(str(uc.get("remarks") or "")))
    ]
    t52 = doc.tables[52]
    target_u_rows = max(1, len(fac_top_list))
    while len(t52.rows) - 2 < target_u_rows:
        clone_table_row(t52, len(t52.rows) - 1)
    while len(t52.rows) - 2 > target_u_rows and len(t52.rows) > 3:
        remove_row(t52, len(t52.rows) - 1)
    if fac_top_list:
        for u_idx, uc in enumerate(fac_top_list):
            r = t52.rows[u_idx + 2]
            uc_url = strip_tracking_params(uc.get("url") or extract_first_url(str(uc.get("remarks") or "")) or "")
            set_cell_text(r.cells[0], _clean_dash(uc.get("university"), "--"))
            c_disp = _clean_dash(uc.get("course_name") or uc.get("course"), "--")
            set_cell_hyperlink(r.cells[1], c_disp, uc_url, default=c_disp)
            fac_disp = _clean_dash(uc.get("faculty"), "--")
            if "mit eecs faculty" in fac_disp.lower() or fac_disp.lower() in ("university faculty", "faculty", "instructors"):
                fac_disp = "--"
            set_cell_text(r.cells[2], fac_disp)
            if len(r.cells) > 3:
                ex_raw = str(uc.get("exchange_url") or uc.get("exchange") or "").strip()
                ex_url = strip_tracking_params(ex_raw) if is_valid_http_url(ex_raw) else uc_url
                if is_valid_http_url(ex_url):
                    set_cell_hyperlink(r.cells[3], ex_url, ex_url, default="--", preserve_label=True)
                else:
                    set_cell_text(r.cells[3], "--")
            if len(r.cells) > 4:
                jr_raw = str(uc.get("joint_research") or uc.get("joint_research_url") or "").strip()
                jr_url = strip_tracking_params(jr_raw) if is_valid_http_url(jr_raw) else ""
                if is_valid_http_url(jr_url):
                    set_cell_hyperlink(r.cells[4], jr_url, jr_url, default="--", preserve_label=True)
                else:
                    set_cell_text(r.cells[4], _clean_book_val(jr_raw, "--"))
            if len(r.cells) > 5:
                ot_raw = str(uc.get("other") or uc.get("other_url") or "").strip()
                ot_url = strip_tracking_params(ot_raw) if is_valid_http_url(ot_raw) else ""
                if is_valid_http_url(ot_url):
                    set_cell_hyperlink(r.cells[5], ot_url, ot_url, default="--", preserve_label=True)
                else:
                    set_cell_text(r.cells[5], _clean_book_val(ot_raw, "--"))
    else:
        r = t52.rows[2]
        for c_i in range(len(r.cells)):
            set_cell_text(r.cells[c_i], "--")

    # ==========================================
    # 4.j Module Best Resource (Table 54) — deterministic per-module mapping from 4.a-4.d
    # ==========================================
    from app.services.aap_section4_verifier import compute_module_best_resources

    t54 = doc.tables[54]
    if len(t54.rows) > 0:
        for cell in unique_cells(t54.rows[0]):
            if "mention" in cell.text.lower() or "tile" in cell.text.lower():
                set_cell_text(cell, "Resources Mapped (from Sections 4.a–4.d)")
    if len(t54.rows) > 1:
        t54_subhdr = [
            "Module No.", "Title of the Module", "Textbook", "Reference Book",
            "E-books", "Journal", "E-Journal", "Available in our Library", "V-refer"
        ]
        for c_i, h in enumerate(t54_subhdr):
            if c_i < len(t54.rows[1].cells):
                set_cell_text(t54.rows[1].cells[c_i], h)

    best_res_rows = context.get("module_best_resources")
    if not isinstance(best_res_rows, list) or not best_res_rows:
        best_res_rows = compute_module_best_resources(modules, tb_candidates, ref_list, ebooks, papers)

    target_m54 = max(1, len(best_res_rows) if best_res_rows else len(modules))
    while len(t54.rows) - 2 < target_m54:
        clone_table_row(t54, len(t54.rows) - 1)
    while len(t54.rows) - 2 > target_m54 and len(t54.rows) > 3:
        remove_row(t54, len(t54.rows) - 1)

    if best_res_rows:
        for m_idx, mbr in enumerate(best_res_rows):
            r = t54.rows[m_idx + 2]
            set_cell_text(r.cells[0], str(mbr.get("module_no") or (m_idx + 1)))
            set_cell_text(r.cells[1], str(mbr.get("module_title") or f"Module {m_idx + 1}").strip())
            if len(r.cells) > 2: set_cell_text(r.cells[2], str(mbr.get("textbook") or "--"))
            if len(r.cells) > 3: set_cell_text(r.cells[3], str(mbr.get("reference_book") or "--"))
            if len(r.cells) > 4: set_cell_text(r.cells[4], str(mbr.get("ebooks") or "--"))
            if len(r.cells) > 5: set_cell_text(r.cells[5], str(mbr.get("journal") or "--"))
            if len(r.cells) > 6: set_cell_text(r.cells[6], str(mbr.get("e_journal") or "--"))
            if len(r.cells) > 7: set_cell_text(r.cells[7], _lib_dash(mbr.get("library")))
            if len(r.cells) > 8:
                v_ref_cell = str(mbr.get("v_refer") or "").strip()
                set_cell_text(r.cells[8], v_ref_cell if (v_ref_cell and v_ref_cell != "--") else default_vrefer_avail)
    else:
        for cell in t54.rows[2].cells:
            set_cell_text(cell, "--")

    # ==========================================
    # 4.k Top University Courses with >50% Content Overlap (Table 56)
    # ==========================================
    raw_unis = context.get("top_university_courses") or []
    uni_courses = [
        uc for uc in raw_unis
        if isinstance(uc, dict)
        and is_valid_http_url(uc.get("url") or extract_first_url(str(uc.get("remarks") or "")))
        and uc.get("overlap_pct") is not None
        and float(uc.get("overlap_pct", 0)) > 50.0
    ]
    t56 = doc.tables[56]
    target_u56_rows = max(1, len(uni_courses))
    while len(t56.rows) - 1 < target_u56_rows:
        clone_table_row(t56, len(t56.rows) - 1)
    while len(t56.rows) - 1 > target_u56_rows and len(t56.rows) > 2:
        remove_row(t56, len(t56.rows) - 1)
    if uni_courses:
        for u_idx, uc in enumerate(uni_courses):
            r = t56.rows[u_idx + 1]
            _allow_row_auto_height(r)
            uc_url = strip_tracking_params(uc.get("url") or extract_first_url(str(uc.get("remarks") or "")) or "")
            set_cell_text(r.cells[0], _clean_dash(uc.get("university"), "--"))
            c56_disp = _clean_dash(uc.get("course_name") or uc.get("course"), "--")
            set_cell_hyperlink(r.cells[1], c56_disp, uc_url, default=c56_disp)
            fac56 = _clean_dash(uc.get("faculty"), "--")
            if "mit eecs faculty" in fac56.lower():
                fac56 = "--"
            set_cell_text(r.cells[2], fac56)
            if len(r.cells) > 3:
                deliv = _clean_dash(uc.get("date_of_delivery"), "--")
                if "dates on official site" in deliv.lower():
                    deliv = "--"
                set_cell_text(r.cells[3], deliv)
            if len(r.cells) > 4:
                ov_pct_v = float(uc.get("overlap_pct") or 0.0)
                m_topics = [str(t).strip() for t in (uc.get("matched_topics") or []) if str(t).strip()]
                if m_topics:
                    prefix_txt = f"{ov_pct_v:.1f}% content match. Matched topics: {', '.join(m_topics)}. Source: "
                    set_cell_hyperlink(r.cells[4], uc_url, uc_url, prefix=prefix_txt, default=f"{prefix_txt}{uc_url}", preserve_label=True)
                else:
                    rem_txt = re.sub(r"\s*Source:\s*https?://\S+", "", _clean_dash(uc.get("remarks"), "")).strip()
                    prefix_txt = f"{rem_txt} Source: " if rem_txt else f"{ov_pct_v:.1f}% content match. Source: "
                    set_cell_hyperlink(r.cells[4], uc_url, uc_url, prefix=prefix_txt, default=f"{prefix_txt}{uc_url}", preserve_label=True)
    else:
        r = t56.rows[1]
        for c_i in range(len(r.cells)):
            set_cell_text(r.cells[c_i], "--")

    # ==========================================
    # 4.l Certifications (Table 58) — Recommended/Completed split rows cleanly
    # ==========================================
    t58 = doc.tables[58]
    cert_rows = [c for c in (context.get("certifications") or []) if isinstance(c, dict) and str(c.get("course") or "").strip()]
    target_c58 = max(1, len(cert_rows))
    while len(t58.rows) - 2 < target_c58:
        clone_table_row(t58, len(t58.rows) - 1)
    while len(t58.rows) - 2 > target_c58 and len(t58.rows) > 3:
        remove_row(t58, len(t58.rows) - 1)
    if cert_rows:
        for c_idx, cr in enumerate(cert_rows):
            r = t58.rows[c_idx + 2]
            _allow_row_auto_height(r)
            cr_url = strip_tracking_params(cr.get("url") or "")
            set_cell_hyperlink(r.cells[0], str(cr.get("course") or "--"), cr_url, default=str(cr.get("course") or "--"))
            if len(r.cells) > 1: set_cell_text(r.cells[1], _clean_dash(cr.get("agency"), "--"))
            if len(r.cells) > 2: set_cell_text(r.cells[2], _clean_dash(cr.get("hours"), "--"))
            if len(r.cells) > 3: set_cell_text(r.cells[3], _clean_book_val(cr.get("introductory"), "--"))
            if len(r.cells) > 4: set_cell_text(r.cells[4], _clean_book_val(cr.get("advanced"), "--"))
            if len(r.cells) > 5: set_cell_text(r.cells[5], _clean_book_val(cr.get("done_on"), default_cert_done))
            if len(r.cells) > 6: set_cell_text(r.cells[6], _clean_book_val(cr.get("proposed_on"), "--"))
            if len(r.cells) > 7: set_cell_text(r.cells[7], _clean_dash(cr.get("remarks"), "--"))
    else:
        for cell in t58.rows[2].cells:
            set_cell_text(cell, "--")

    # ==========================================
    # 4.m Faculty Refresher / Training (Table 60)
    # ==========================================
    t60 = doc.tables[60]
    ref_tr_rows = [c for c in (context.get("refresher_training") or []) if isinstance(c, dict) and str(c.get("course") or "").strip()]
    target_r60 = max(1, len(ref_tr_rows))
    while len(t60.rows) - 2 < target_r60:
        clone_table_row(t60, len(t60.rows) - 1)
    while len(t60.rows) - 2 > target_r60 and len(t60.rows) > 3:
        remove_row(t60, len(t60.rows) - 1)
    if ref_tr_rows:
        for r_idx, rt in enumerate(ref_tr_rows):
            r = t60.rows[r_idx + 2]
            _allow_row_auto_height(r)
            rt_url = strip_tracking_params(rt.get("url") or "")
            set_cell_hyperlink(r.cells[0], str(rt.get("course") or "--"), rt_url, default=str(rt.get("course") or "--"))
            if len(r.cells) > 1: set_cell_text(r.cells[1], _clean_dash(rt.get("agency"), "--"))
            if len(r.cells) > 2: set_cell_text(r.cells[2], _clean_book_val(rt.get("done_on"), default_cert_done))
            if len(r.cells) > 3: set_cell_text(r.cells[3], _clean_book_val(rt.get("proposed_on"), "--"))
            if len(r.cells) > 4: set_cell_text(r.cells[4], _clean_dash(rt.get("remarks"), "--"))
    else:
        for cell in t60.rows[2].cells:
            set_cell_text(cell, "--")

    # ==========================================
    # 4.n Best Practices (Table 62) — up to 3 verified universities per item, else "--"
    # ==========================================
    t62 = doc.tables[62]
    bp_rows = [b for b in (context.get("best_practices") or []) if isinstance(b, dict)]
    if not bp_rows:
        bp_rows = [
            {
                "no": idx,
                "item": it_name,
                "univ_headers": ["Benchmark Institute 1", "Benchmark Institute 2", "Benchmark Institute 3"],
                "univ_1": {"text": "--", "url": ""},
                "univ_2": {"text": "--", "url": ""},
                "univ_3": {"text": "--", "url": ""},
            }
            for idx, it_name in enumerate(BEST_PRACTICE_ITEMS, start=1)
        ]

    u_hdrs = (bp_rows[0].get("univ_headers") if bp_rows else None) or ["Benchmark Institute 1", "Benchmark Institute 2", "Benchmark Institute 3"]
    if len(t62.rows) > 1:
        set_cell_text(t62.rows[1].cells[0], "No.")
        set_cell_text(t62.rows[1].cells[1], "Item")
        for u_i in range(3):
            if len(t62.rows[1].cells) > 2 + u_i:
                set_cell_text(t62.rows[1].cells[2 + u_i], str(u_hdrs[u_i] if u_i < len(u_hdrs) else f"Benchmark Institute {u_i+1}"))

    target_bp = max(1, len(bp_rows))
    while len(t62.rows) - 2 < target_bp:
        clone_table_row(t62, len(t62.rows) - 1)
    while len(t62.rows) - 2 > target_bp and len(t62.rows) > 3:
        remove_row(t62, len(t62.rows) - 1)
    for b_idx, bp in enumerate(bp_rows):
        r = t62.rows[b_idx + 2]
        _allow_row_auto_height(r)
        set_cell_text(r.cells[0], str(bp.get("no") or (b_idx + 1)))
        set_cell_text(r.cells[1], str(bp.get("item") or BEST_PRACTICE_ITEMS[b_idx] if b_idx < len(BEST_PRACTICE_ITEMS) else "--"))
        for u_i, key_u in enumerate(("univ_1", "univ_2", "univ_3")):
            if len(r.cells) > 2 + u_i:
                val_u = bp.get(key_u)
                if isinstance(val_u, dict):
                    u_txt = str(val_u.get("text") or "--").strip()
                    u_url = strip_tracking_params(val_u.get("url") or "")
                    if is_valid_http_url(u_url) and u_txt != "--":
                        set_cell_hyperlink(r.cells[2 + u_i], u_txt, u_url, default=u_txt)
                    else:
                        set_cell_text(r.cells[2 + u_i], u_txt or "--")
                else:
                    set_cell_text(r.cells[2 + u_i], _clean_book_val(val_u, "--"))

    # ==========================================
    # 4.o NPTEL / YouTube / Web Links (Table 64) & 4.p MOOC Courses (Table 66)
    # Verified HTTP 200 links ONLY, rendered as real clickable Word hyperlinks; NO search/listing pages!
    # ==========================================
    t64 = doc.tables[64]
    web_links: List[Dict[str, Any]] = []
    seen_wl_urls: set = set()
    for wl in (context.get("web_links") or []):
        if isinstance(wl, dict):
            u = strip_tracking_params(str(wl.get("url") or extract_first_url(str(wl.get("website") or "")) or "").strip())
            t_lbl = str(wl.get("title") or wl.get("website") or u).strip()
            if is_valid_http_url(u) and not is_uploaded_notes_or_test_file(f"{t_lbl} {u}") and not is_search_or_listing_url(u) and u.lower() not in seen_wl_urls:
                web_links.append({"title": t_lbl, "url": u, "modules": _clean_book_val(wl.get("modules"), "") or map_text_to_module_numbers(t_lbl, modules)})
                seen_wl_urls.add(u.lower())
        elif isinstance(wl, str) and wl.strip():
            u = extract_first_url(wl.strip()) or ""
            if u and not is_uploaded_notes_or_test_file(wl) and not is_search_or_listing_url(u) and u.lower() not in seen_wl_urls:
                web_links.append({"title": wl.strip(), "url": u, "modules": map_text_to_module_numbers(wl, modules)})
                seen_wl_urls.add(u.lower())
    for oref in online_refs_from_syllabus:
        o_url = extract_first_url(str(oref)) or ""
        if o_url and not is_uploaded_notes_or_test_file(str(oref)) and not is_search_or_listing_url(o_url) and o_url.lower() not in seen_wl_urls:
            web_links.append({"title": str(oref), "url": o_url, "modules": map_text_to_module_numbers(str(oref), modules)})
            seen_wl_urls.add(o_url.lower())

    target_wl_rows = max(1, len(web_links))
    while len(t64.rows) - 1 < target_wl_rows:
        clone_table_row(t64, len(t64.rows) - 1)
    while len(t64.rows) - 1 > target_wl_rows and len(t64.rows) > 2:
        remove_row(t64, len(t64.rows) - 1)
    if web_links:
        for l_idx, wl in enumerate(web_links):
            r = t64.rows[l_idx + 1]
            set_cell_text(r.cells[0], str(l_idx + 1))
            set_cell_hyperlink(r.cells[1], wl["title"], wl["url"], default=wl["title"])
            set_cell_text(r.cells[2], wl["modules"])
    else:
        r = t64.rows[1]
        set_cell_text(r.cells[0], "1")
        set_cell_text(r.cells[1], "--")
        set_cell_text(r.cells[2], all_mods_span)

    raw_moocs = context.get("mooc_courses") or context.get("mooc_recommendations") or []
    moocs: List[Dict[str, Any]] = []
    seen_m_urls: set = set()
    for m in raw_moocs:
        if isinstance(m, dict):
            m_url = strip_tracking_params(str(m.get("url") or m.get("link") or extract_first_url(str(m.get("title") or "")) or "").strip())
            m_lbl = str(m.get("title") or m.get("name") or m.get("link") or m_url).strip()
            if (
                is_valid_http_url(m_url)
                and not is_uploaded_notes_or_test_file(f"{m_lbl} {m_url}")
                and not is_search_or_listing_url(m_url)
                and not is_listing_title(m_lbl)
                and m_url.lower() not in seen_m_urls
            ):
                seen_m_urls.add(m_url.lower())
                moocs.append({
                    "title": m_lbl,
                    "url": m_url,
                    "conducted_by": _clean_dash(m.get("conducted_by") or m.get("platform"), "--"),
                    "duration": _clean_dash(m.get("duration"), "--"),
                    "certificate": _clean_dash(m.get("certificate"), "--"),
                })
        elif isinstance(m, str) and m.strip():
            m_url = extract_first_url(m) or ""
            if m_url and not is_uploaded_notes_or_test_file(m) and not is_search_or_listing_url(m_url) and not is_listing_title(m) and m_url.lower() not in seen_m_urls:
                seen_m_urls.add(m_url.lower())
                moocs.append({"title": m.strip(), "url": m_url, "conducted_by": "--", "duration": "--", "certificate": "--"})

    t66 = doc.tables[66]
    target_mooc_rows = max(1, len(moocs))
    while len(t66.rows) - 1 < target_mooc_rows:
        clone_table_row(t66, len(t66.rows) - 1)
    while len(t66.rows) - 1 > target_mooc_rows and len(t66.rows) > 2:
        remove_row(t66, len(t66.rows) - 1)
    if moocs:
        for m_idx, m in enumerate(moocs):
            r = t66.rows[m_idx + 1]
            set_cell_text(r.cells[0], str(m_idx + 1))
            set_cell_hyperlink(r.cells[1], m["title"], m["url"], default=m["title"])
            set_cell_text(r.cells[2], m["conducted_by"])
            set_cell_text(r.cells[3], m["duration"])
            set_cell_text(r.cells[4], m["certificate"])
    else:
        r = t66.rows[1]
        set_cell_text(r.cells[0], "1")
        for c_i in range(1, len(r.cells)):
            set_cell_text(r.cells[c_i], "--")

    # ==========================================
    # 5 Consolidated Lesson Plan (Table 68 Dates & Table 69 Topics)
    # ==========================================
    t68 = doc.tables[68]
    sem_duration = context.get("semester_duration") or {}
    if len(t68.rows) > 0 and len(t68.rows[0].cells) >= 3:
        set_cell_text(t68.rows[0].cells[2], "To (date/month/year)")
    from_d = _clean_dash(sem_duration.get("from_date"), "--")
    to_d = _clean_dash(sem_duration.get("to_date"), "--")
    set_cell_text(t68.rows[1].cells[1], from_d)
    set_cell_text(t68.rows[1].cells[2], to_d)
    set_cell_text(t68.rows[1].cells[3], str(sem_duration.get("total_weeks") or "15"))

    t69 = doc.tables[69]
    for r in t69.rows:
        for tc in r._tr.xpath(".//w:tc"):
            for vm in tc.xpath(".//w:vMerge"):
                vm.getparent().remove(vm)

    lesson_plan = generate_consolidated_lesson_plan_data(context)
    needed_rows = max(1, len(lesson_plan)) + 2
    while len(t69.rows) < needed_rows:
        clone_table_row(t69, t69.rows[-1])
    while len(t69.rows) > needed_rows and len(t69.rows) > 3:
        remove_row(t69, t69.rows[-1])

    if lesson_plan:
        for idx, lp in enumerate(lesson_plan):
            r = t69.rows[idx + 2]
            is_mse_row = bool(lp.get("is_mse"))
            set_cell_text(r.cells[0], str(lp.get("week", (idx // 3) + 1)))
            set_cell_text(r.cells[1], str(lp.get("lec", idx + 1)))
            set_cell_text(r.cells[2], "" if is_mse_row else str(lp.get("mod", "")))
            set_cell_text(r.cells[3], str(lp.get("topic", "")))
            set_cell_text(r.cells[4], "")  # Handwritten completion date
            set_cell_text(r.cells[5], "" if is_mse_row else str(lp.get("co", "")))
            set_cell_text(r.cells[6], "" if is_mse_row else str(lp.get("bloom", "")))
            if len(r.cells) > 7:
                set_cell_text(r.cells[7], "" if is_mse_row else str(lp.get("lms", "--")))
            if len(r.cells) > 8:
                set_cell_text(r.cells[8], "" if is_mse_row else str(lp.get("reading", "T1")))
    else:
        r = t69.rows[2]
        for c_i, c in enumerate(r.cells):
            set_cell_text(c, "NA (Practical-only course — no theory lectures)" if c_i == 3 else "-")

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
    # 7 Assignments / Tutorials (Tables 75 & 76) — dynamic row count synced 1-to-1
    # ==========================================
    assignments_t75, analysis_t76 = generate_assignments_data(context)
    t75 = doc.tables[75]
    target_a_rows = max(1, len(assignments_t75))
    while len(t75.rows) - 1 < target_a_rows:
        clone_table_row(t75, len(t75.rows) - 1)
    while len(t75.rows) - 1 > target_a_rows and len(t75.rows) > 2:
        remove_row(t75, len(t75.rows) - 1)
    for a_idx in range(target_a_rows):
        r = t75.rows[a_idx + 1]
        if a_idx < len(assignments_t75):
            a = assignments_t75[a_idx]
            set_cell_text(r.cells[0], str(a.get("no", a_idx + 1)))
            set_cell_text(r.cells[1], str(a.get("title", f"Assignment {a_idx+1}")))
            set_cell_text(r.cells[2], str(a.get("co", "CO1")))
            set_cell_text(r.cells[3], str(a.get("bloom", "Applying")))
            if len(r.cells) > 4:
                set_cell_text(r.cells[4], str(a.get("given_week", "")))
            if len(r.cells) > 5:
                set_cell_text(r.cells[5], str(a.get("submit_week", "")))
        else:
            set_cell_text(r.cells[0], "1")
            set_cell_text(r.cells[1], "--")
            for c_i in range(2, len(r.cells)):
                set_cell_text(r.cells[c_i], "")

    t76 = doc.tables[76]
    while len(t76.rows) - 2 < target_a_rows:
        clone_table_row(t76, len(t76.rows) - 1)
    while len(t76.rows) - 2 > target_a_rows and len(t76.rows) > 3:
        remove_row(t76, len(t76.rows) - 1)
    for r_idx in range(target_a_rows):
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
                set_cell_text(c, "")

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
    # 9 Practical Activities (Table 80) — topic-matched to module & owning CO
    # ==========================================
    t80 = doc.tables[80]
    practicals_list = generate_practicals_data(context) if has_practicals else []
    target_pr_rows = max(1, len(practicals_list))
    while len(t80.rows) - 2 < target_pr_rows:
        clone_table_row(t80, len(t80.rows) - 1)
    while len(t80.rows) - 2 > target_pr_rows and len(t80.rows) > 3:
        remove_row(t80, len(t80.rows) - 1)
    if practicals_list:
        for p_idx, p in enumerate(practicals_list):
            r = t80.rows[p_idx + 2]
            set_cell_text(r.cells[0], str(p["no"]))
            set_cell_text(r.cells[1], str(p["mod"]))
            set_cell_text(r.cells[2], str(p["title"]))
            set_cell_text(r.cells[3], "Yes")  # All Table 9 practicals are exclusively PBL
            set_cell_text(r.cells[4], str(p["newly_added"]))
            set_cell_text(r.cells[5], str(p["topic"]))
            set_cell_text(r.cells[6], str(p["co"]))
    else:
        r = t80.rows[2]
        for c_i, c in enumerate(r.cells):
            set_cell_text(c, "NA (Theory-only course — no practicals)" if c_i == 2 else "-")

    # ==========================================
    # 10 Uncovering Syllabus Pedagogical Activities (Table 82) — ticked with one-line details from plan
    # ==========================================
    t82 = doc.tables[82]
    # Strip vertical merges from template T82 data rows so each activity row has independent cells
    for r in t82.rows[1:]:
        for tc in r._tr.xpath(".//w:tc"):
            for vm in tc.xpath(".//w:vMerge"):
                vm.getparent().remove(vm)
    ped_acts = generate_pedagogical_activities_data(
        context, assignments_t75, test_rows, practicals_list, papers, moocs
    )
    target_pa_rows = max(1, len(ped_acts))
    while len(t82.rows) - 1 < target_pa_rows:
        clone_table_row(t82, len(t82.rows) - 1)
    while len(t82.rows) - 1 > target_pa_rows and len(t82.rows) > 2:
        remove_row(t82, len(t82.rows) - 1)
    if ped_acts:
        for idx, pa in enumerate(ped_acts):
            r = t82.rows[idx + 1]
            set_cell_text(r.cells[0], str(idx + 1))
            set_cell_text(r.cells[1], pa["type"])
            set_cell_text(r.cells[2], pa["type"])
            set_cell_text(r.cells[3], pa["activity"])
            set_cell_text(r.cells[4], pa["beneficiaries"])
            if len(r.cells) > 5:
                set_cell_text(r.cells[5], pa["remarks"])
    else:
        r = t82.rows[1]
        set_cell_text(r.cells[0], "1")
        for c_i in range(1, len(r.cells)):
            set_cell_text(r.cells[c_i], "--")

    # ==========================================
    # 11 & 12 V-refer Upload Records (Tables 83, 85) & Signatures (Table 86)
    # ==========================================
    for tbl_u in (doc.tables[83], doc.tables[85]):
        while len(tbl_u.rows) > 2:
            remove_row(tbl_u, len(tbl_u.rows) - 1)
        if len(tbl_u.rows) > 1:
            set_cell_text(tbl_u.rows[1].cells[0], "1")
            set_cell_text(tbl_u.rows[1].cells[1], program)
            set_cell_text(tbl_u.rows[1].cells[2], format_course_name_with_code(course_name, course_code))
            set_cell_text(tbl_u.rows[1].cells[3], "--")
            set_cell_text(tbl_u.rows[1].cells[4], "--")

    t86 = doc.tables[86]
    if faculty_name:
        set_cell_text(t86.rows[0].cells[0], f"Faculty 1: {faculty_name}")
    else:
        set_cell_text(t86.rows[0].cells[0], "Faculty 1: --")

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

    # ==========================================
    # 10.A Comparison of teaching and learning activities with reputed universities
    # (Inserted directly after official Table 82 without modifying T82 or shifting T83-T88 during fill)
    # ==========================================
    _insert_section_10a_table_after_t82(doc, t82, context)

    # Final scrubber pass to guarantee zero residual template strings (hyperlink-safe)
    scrub_template_residuals(doc, course_name, course_code, faculty_name or None, semester=semester, department=program)

    # Universal anti-leak sanitizer (hyperlink-safe)
    sanitize_document_text(doc)

    # Single-line right-tab-aligned footer with real dynamic PAGE field on every page
    apply_standard_footer(
        doc,
        f"Course Academic Administration Plan – {course_name} – Semester {sem_roman} – {shorten_program_name(program)}",
        respect_template_first_page=False,
    )

    doc.save(str(output_path))
    return output_path


def _style_sec10a_table(tbl: Table, widths_inches: List[float]) -> None:
    """Applies clean borders, fixed column widths, and vertical margins matching AAP style."""
    tblPr = tbl._tbl.tblPr
    tblPr.append(parse_xml(f'<w:tblLayout {nsdecls("w")} w:type="fixed"/>'))
    tblPr.append(
        parse_xml(
            f'<w:tblBorders {nsdecls("w")}>'
            '<w:top w:val="single" w:sz="6" w:space="0" w:color="444444"/>'
            '<w:left w:val="single" w:sz="6" w:space="0" w:color="444444"/>'
            '<w:bottom w:val="single" w:sz="6" w:space="0" w:color="444444"/>'
            '<w:right w:val="single" w:sz="6" w:space="0" w:color="444444"/>'
            '<w:insideH w:val="single" w:sz="4" w:space="0" w:color="777777"/>'
            '<w:insideV w:val="single" w:sz="4" w:space="0" w:color="777777"/>'
            "</w:tblBorders>"
        )
    )
    for row in tbl.rows:
        _allow_row_auto_height(row)
        for idx, cell in enumerate(row.cells):
            if idx < len(widths_inches):
                cell.width = Inches(widths_inches[idx])
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            tcPr = cell._tc.get_or_add_tcPr()
            tcMar = OxmlElement("w:tcMar")
            for side, val in (("top", 55), ("bottom", 55), ("left", 85), ("right", 85)):
                node = OxmlElement(f"w:{side}")
                node.set(qn("w:w"), str(val))
                node.set(qn("w:type"), "dxa")
                tcMar.append(node)
            tcPr.append(tcMar)


def _insert_section_10a_table_after_t82(doc: docx.Document, t82: Table, context: Dict[str, Any]) -> None:
    """Inserts Table 10.A right after official Section 10 (t82) with verified hyperlinks & quoted evidence."""
    raw_rows = context.get("activity_comparisons") or []
    valid_rows: List[Dict[str, str]] = []
    for item in raw_rows:
        if not isinstance(item, dict):
            continue
        url = strip_tracking_params(str(item.get("url") or ""))
        course_url = strip_tracking_params(str(item.get("course_url") or url))
        quote = re.sub(r"\s+", " ", str(item.get("evidence_quote") or item.get("evidence") or "")).strip()
        activity = re.sub(r"\s+", " ", str(item.get("activity") or item.get("activity_title") or "")).strip()
        if not is_valid_http_url(url) or len(quote) < 8 or not activity:
            continue
        sug = re.sub(r"\s+", " ", str(item.get("suggested_implementation") or "")).strip()
        if sug and not re.match(r"^(?:Suggested|Faculty may|Optional|Consider)\b", sug, re.IGNORECASE):
            sug = f"Suggested: {sug}"
        valid_rows.append({
            "university": str(item.get("university") or "--").strip() or "--",
            "course_name": str(item.get("course_name") or "--").strip() or "--",
            "course_url": course_url if is_valid_http_url(course_url) else url,
            "activity": activity,
            "evidence_quote": quote[:220],
            "url": url,
            "relevance": str(item.get("relevance") or "--").strip() or "--",
            "suggested_implementation": sug or "Suggested: Review activity for optional adoption in this module.",
        })

    # Heading & non-commitment suggestion notice immediately following Table 82
    h_p = doc.add_paragraph()
    h_p.paragraph_format.space_before = Pt(8)
    h_p.paragraph_format.space_after = Pt(2)
    h_run = h_p.add_run("10.A Comparison of teaching and learning activities with reputed universities")
    h_run.bold = True
    h_run.font.size = Pt(10.5)
    h_run.font.name = "Calibri"
    h_run.font.color.rgb = RGBColor(0x1F, 0x4E, 0x79)

    note_p = doc.add_paragraph()
    note_p.paragraph_format.space_before = Pt(0)
    note_p.paragraph_format.space_after = Pt(4)
    n_run = note_p.add_run(
        "Note: Rows below are evidence-backed suggestions extracted from public university course materials for faculty review — not mandatory commitments."
    )
    n_run.italic = True
    n_run.font.size = Pt(8.5)
    n_run.font.name = "Calibri"
    n_run.font.color.rgb = RGBColor(0x44, 0x44, 0x44)

    headers = [
        "University",
        "Course",
        "Activity / Assignment / Practical (identified from course material)",
        "Relevance to our syllabus (matching topics, module no.)",
        "Suggested implementation",
    ]
    data_count = max(1, len(valid_rows))
    tbl = doc.add_table(rows=data_count + 1, cols=5)
    _style_sec10a_table(tbl, [0.95, 1.25, 1.85, 1.20, 1.25])

    for c_i, hdr in enumerate(headers):
        cell = tbl.rows[0].cells[c_i]
        cell._tc.get_or_add_tcPr().append(parse_xml(f'<w:shd {nsdecls("w")} w:fill="1F4E79"/>'))
        set_cell_text(cell, hdr)
        for p in cell.paragraphs:
            for r in p.runs:
                r.bold = True
                r.font.size = Pt(9.0)
                r.font.name = "Calibri"
                r.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)

    if valid_rows:
        for r_idx, row in enumerate(valid_rows):
            tr = tbl.rows[r_idx + 1]
            set_cell_text(tr.cells[0], row["university"])
            set_cell_hyperlink(tr.cells[1], row["course_name"], row["course_url"], default=row["course_name"])
            set_cell_hyperlink(tr.cells[2], row["activity"], row["url"], default=row["activity"])
            ev_p = tr.cells[2].add_paragraph()
            ev_p.paragraph_format.space_before = Pt(2)
            ev_p.paragraph_format.space_after = Pt(0)
            ev_r = ev_p.add_run(f'Evidence: "{row["evidence_quote"]}"')
            ev_r.italic = True
            ev_r.font.size = Pt(8.0)
            ev_r.font.name = "Calibri"
            ev_r.font.color.rgb = RGBColor(0x44, 0x44, 0x44)
            set_cell_text(tr.cells[3], row["relevance"])
            set_cell_text(tr.cells[4], row["suggested_implementation"])
            for ci in (0, 1, 3, 4):
                for p in tr.cells[ci].paragraphs:
                    for r in p.runs:
                        r.font.size = Pt(9.0)
                        r.font.name = "Calibri"
    else:
        tr = tbl.rows[1]
        set_cell_text(tr.cells[0], "--")
        set_cell_text(tr.cells[1], "--")
        set_cell_text(tr.cells[2], "No verified comparison found")
        set_cell_text(tr.cells[3], "--")
        set_cell_text(tr.cells[4], "--")
        for cell in tr.cells:
            for p in cell.paragraphs:
                for r in p.runs:
                    r.font.size = Pt(9.0)
                    r.font.name = "Calibri"

    # Relocate heading + disclaimer + table directly after official Section 10 table (t82)
    body = doc.element.body
    for el in (h_p._p, note_p._p, tbl._tbl):
        if el.getparent() is body:
            body.remove(el)
    t82._tbl.addnext(tbl._tbl)
    t82._tbl.addnext(note_p._p)
    t82._tbl.addnext(h_p._p)


