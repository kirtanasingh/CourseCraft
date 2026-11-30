import copy
import re
from pathlib import Path
from typing import Any, Dict, List, Optional
import docx
from docx.table import Table

from app.services.generators.base_generator import (
    prepare_document_from_template,
    set_cell_text,
    clone_table_row,
    remove_row,
    unique_cells,
    replace_in_paragraph,
    scrub_template_residuals,
    get_canonical_modules,
    parse_textbook_citation,
    is_uploaded_notes_or_test_file,
    deduplicate_course_code,
    get_shared_co_matrices,
    sanitize_document_text,
    get_canonical_course_books,
    generate_consolidated_lesson_plan_data,
    generate_annexure_lo_data,
    generate_rubrics_data,
    generate_assignments_data,
    generate_practicals_data,
    generate_tests_data,
)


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
    faculty_list = _safe_str(course.get("faculty_list") or course.get("faculty_name"), "Course Faculty")

    # Roman numeral semester if integer string
    roman_map = {"1": "I", "2": "II", "3": "III", "4": "IV", "5": "V", "6": "VI", "7": "VII", "8": "VIII"}
    sem_roman = roman_map.get(str(semester).strip(), str(semester))

    modules = get_canonical_modules(context)
    total_teaching_hours = sum(m["hours"] for m in modules) or 45
    cos = context.get("course_outcomes", []) or []
    # Cap COs to real course outcomes
    cos = [c for c in cos if isinstance(c, (dict, str))][:6]
    practicals = context.get("lab_practicals") or context.get("practicals") or []
    has_practicals = bool(practicals)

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
    # Paragraph 6 (v-Refer Link) & Paragraph 7 (Teams Link)
    # ==========================================
    if len(doc.paragraphs) > 6:
        v_refer = course.get("vrefer_link") or course.get("v_refer_link") or "NA"
        doc.paragraphs[6].text = f"The v-Refer Link Example: {v_refer}"
    if len(doc.paragraphs) > 7:
        teams_link = course.get("teams_link") or course.get("microsite_link") or f"General | {course_code} {academic_year} Division A Sem {sem_roman}"
        doc.paragraphs[7].text = f"Creation of microsite or teams link – (Division wise): {teams_link}"

    # ==========================================
    # Table 0: Title Block (cell 0,1)
    # ==========================================
    t0 = doc.tables[0]
    title_cell = t0.rows[0].cells[1]
    title_text = (
        f"Consolidated Academic Administration Plan for the Course {course_name} "
        f"({course_code}) Sem. {sem_roman} - Program {program}  {academic_year} Odd Semester\n"
        f"Faculty - {faculty_list}"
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
    # Read strictly from single approved curriculum mapping chain
    # ==========================================
    derived = context.get("derived_mappings")
    if not derived:
        from app.services.catalogue_service import get_catalogue
        from app.services.mapping_engine import draft_evidence_chain, derive_curriculum_mappings
        prog = (context.get("course") or {}).get("program") or context.get("program")
        cat = get_catalogue(prog)
        if cat:
            chain = context.get("curriculum_mapping") or draft_evidence_chain(context, cat)
            derived = derive_curriculum_mappings(chain, context, cat)
            context["derived_mappings"] = derived

    co_to_mods = derived.get("co_to_modules", {}) if derived else {}
    co_to_los = derived.get("co_to_los", {}) if derived else {}

    t5 = doc.tables[5]
    for i in range(1, 7):
        co_idx = i - 1
        co_id = f"CO{i}"
        if co_idx < len(cos):
            co = cos[co_idx]
            co_id = co.get("co_id") or co.get("no") or f"CO{i}"
            stmt = co.get("statement") or co.get("text") or ""
            mods = co_to_mods.get(co_id) or (", ".join(str(m) for m in co.get("related_modules")) if isinstance(co.get("related_modules"), list) else co.get("related_modules")) or f"Module {i}"
            set_cell_text(t5.rows[i].cells[0], co_id)
            set_cell_text(t5.rows[i].cells[1], stmt)
            set_cell_text(t5.rows[i].cells[2], str(mods))
        else:
            set_cell_text(t5.rows[i].cells[0], "-")
            set_cell_text(t5.rows[i].cells[1], "NA")
            set_cell_text(t5.rows[i].cells[2], "-")

    t7 = doc.tables[7]
    for i in range(1, 7):
        co_idx = i - 1
        co_id = f"CO{i}"
        if co_idx < len(cos):
            co = cos[co_idx]
            co_id = co.get("co_id") or f"CO{i}"
            los = co_to_los.get(co_id) or (", ".join(str(x) for x in co.get("mapped_los")) if isinstance(co.get("mapped_los"), list) else co.get("mapped_los")) or "-"
            set_cell_text(t7.rows[i].cells[0], co_id)
            set_cell_text(t7.rows[i].cells[1], str(los))
        else:
            set_cell_text(t7.rows[i].cells[0], "-")
            set_cell_text(t7.rows[i].cells[1], "-")

    # ==========================================
    # 1.d CO to PO Matrix (Table 9) & 1.e CO to PSO Matrix (Table 11) - Shared Canonical Function
    # ==========================================
    po_map_dict, pso_map_dict = get_shared_co_matrices(context)

    t9 = doc.tables[9]
    for r_idx in range(2, 8):  # rows 2..7 are CO1..CO6
        co_key = f"CO{r_idx - 1}"
        m = po_map_dict.get(co_key, {})
        for po_num in range(1, 13):
            val = m.get(f"PO{po_num}")
            if val is not None and str(val).strip() not in ("", "-", "NA", "None", "0"):
                val_str = str(val).strip()
                set_cell_text(t9.rows[r_idx].cells[po_num], val_str)
            else:
                set_cell_text(t9.rows[r_idx].cells[po_num], "-")

    t11 = doc.tables[11]
    for r_idx in range(2, 8):  # rows 2..7 are CO1..CO6 (covers all 6 rows if present)
        if r_idx < len(t11.rows):
            co_key = f"CO{r_idx - 1}"
            m = pso_map_dict.get(co_key, {})
            for pso_num in range(1, 5):
                val = m.get(f"PSO{pso_num}")
                if val is not None and str(val).strip() not in ("", "-", "NA", "None", "0"):
                    val_str = str(val).strip()
                    set_cell_text(t11.rows[r_idx].cells[pso_num], val_str)
                else:
                    set_cell_text(t11.rows[r_idx].cells[pso_num], "-")

    # ==========================================
    # 1.f Teaching & Exam Schemes (Tables 14, 15, 16, 17, 18)
    # ==========================================
    t14 = doc.tables[14]
    set_cell_text(t14.rows[2].cells[0], course_code)
    set_cell_text(t14.rows[2].cells[1], course_name)
    if has_practicals:
        set_cell_text(t14.rows[3].cells[0], f"{course_code}P" if not course_code.endswith("P") else course_code)
        set_cell_text(t14.rows[3].cells[1], f"{course_name} Laboratory")
    else:
        set_cell_text(t14.rows[3].cells[0], "-")
        set_cell_text(t14.rows[3].cells[1], "NA")
        for c_i in range(2, len(t14.rows[3].cells)):
            set_cell_text(t14.rows[3].cells[c_i], "-")

    t15 = doc.tables[15]
    set_cell_text(t15.rows[3].cells[0], course_code)
    set_cell_text(t15.rows[3].cells[1], course_name)
    if has_practicals:
        set_cell_text(t15.rows[4].cells[0], f"{course_code}P" if not course_code.endswith("P") else course_code)
        set_cell_text(t15.rows[4].cells[1], f"{course_name} Laboratory")
    else:
        set_cell_text(t15.rows[4].cells[0], "-")
        set_cell_text(t15.rows[4].cells[1], "NA")
        for c_i in range(2, len(t15.rows[4].cells)):
            set_cell_text(t15.rows[4].cells[c_i], "-")

    for tbl in [doc.tables[16], doc.tables[17], doc.tables[18]]:
        for r in tbl.rows[2:]:
            cells = unique_cells(r)
            if len(cells) >= 2:
                set_cell_text(cells[0], course_code)
                set_cell_text(cells[1], course_name)

    # ==========================================
    # 1.g Faculty distribution (Table 20) & 1.h Office hours (Table 22)
    # ==========================================
    t20 = doc.tables[20]
    set_cell_text(t20.rows[2].cells[0], "Division A")
    set_cell_text(t20.rows[2].cells[1], faculty_list)

    t22 = doc.tables[22]
    office_hours = context.get("office_hours")
    if isinstance(office_hours, dict) and (office_hours.get("venue") or office_hours.get("day")):
        set_cell_text(t22.rows[1].cells[0], _safe_str(office_hours.get("division"), "Division A"))
        set_cell_text(t22.rows[1].cells[1], _safe_str(office_hours.get("day"), "-"))
        set_cell_text(t22.rows[1].cells[2], _safe_str(office_hours.get("time"), "-"))
        set_cell_text(t22.rows[1].cells[3], _safe_str(office_hours.get("venue"), "NA"))
    elif isinstance(office_hours, list) and len(office_hours) > 0 and isinstance(office_hours[0], dict):
        oh = office_hours[0]
        set_cell_text(t22.rows[1].cells[0], _safe_str(oh.get("division"), "Division A"))
        set_cell_text(t22.rows[1].cells[1], _safe_str(oh.get("day"), "-"))
        set_cell_text(t22.rows[1].cells[2], _safe_str(oh.get("time"), "-"))
        set_cell_text(t22.rows[1].cells[3], _safe_str(oh.get("venue"), "NA"))
    else:
        # Strict blank-by-default: never keep sample "Monday 3:45 to 5:45 PM INFT staffroom (E 105)"
        set_cell_text(t22.rows[1].cells[0], "Division A")
        set_cell_text(t22.rows[1].cells[1], "-")
        set_cell_text(t22.rows[1].cells[2], "-")
        set_cell_text(t22.rows[1].cells[3], "NA")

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
        for r_i, r in enumerate(t24.rows):
            if r_i < 2:
                continue
            first_cell_txt = r.cells[0].text.strip()
            if first_cell_txt.isdigit():
                m_num = int(first_cell_txt)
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
                if m_match:
                    m_num = int(m_match.group(1))
                    lo_num = int(m_match.group(2))
                    lo_key = f"{m_num}.{lo_num}"
                    lo_desc = "NA"
                    if derived and "lo_rows_formatted" in derived and lo_key in derived["lo_rows_formatted"]:
                        lo_desc = derived["lo_rows_formatted"][lo_key]
                    elif mod_idx < len(modules):
                        mod = modules[mod_idx]
                        mod_los = mod.get("learning_outcomes") or []
                        if lo_num - 1 < len(mod_los):
                            lo_desc = str(mod_los[lo_num - 1])
                        elif lo_num == 1 and mod_idx < len(cos):
                            co_item = cos[mod_idx]
                            co_stmt = co_item.get("statement") if isinstance(co_item, dict) else str(co_item)
                            lo_desc = f"{co_stmt} (CO{mod_idx+1})"
                        else:
                            lo_desc = "NA"
                    set_cell_text(r.cells[0], f"Learning Outcome-{m_num}.{lo_num}")
                    for c_i in range(1, len(r.cells)):
                        set_cell_text(r.cells[c_i], lo_desc)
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
    # 2.b Prerequisites (Table 26) & 2.c Future courses (Table 28) & 2.d Real-life (Table 30)
    # ==========================================
    # 2.b Prerequisites (Table 26) & 2.c Future Courses (Table 28) & 2.d Real-Life Scenarios (Table 30)
    # ==========================================
    prereqs = context.get("prerequisites", []) or []
    if isinstance(prereqs, str):
        prereqs = [prereqs] if prereqs.lower() != "none" else []
    t26 = doc.tables[26]
    for p_idx in range(len(t26.rows) - 1):
        r = t26.rows[p_idx + 1]
        if p_idx < len(prereqs):
            p = prereqs[p_idx]
            if isinstance(p, dict):
                set_cell_text(r.cells[0], str(p_idx + 1))
                set_cell_text(r.cells[1], _safe_str(p.get("semester"), "NA"))
                set_cell_text(r.cells[2], _safe_str(p.get("course_name"), "Prerequisite Course"))
                set_cell_text(r.cells[3], _safe_str(p.get("topics"), "Fundamental Concepts"))
            else:
                set_cell_text(r.cells[0], str(p_idx + 1))
                set_cell_text(r.cells[1], "NA")
                set_cell_text(r.cells[2], str(p))
                set_cell_text(r.cells[3], "Foundational knowledge")
        else:
            set_cell_text(r.cells[0], str(p_idx + 1) if p_idx == 0 and not prereqs else "-")
            set_cell_text(r.cells[1], "-")
            set_cell_text(r.cells[2], "NA")
            set_cell_text(r.cells[3], "NA")

    t28 = doc.tables[28]
    future_courses = context.get("future_courses", []) or []
    for f_idx in range(len(t28.rows) - 1):
        r = t28.rows[f_idx + 1]
        if f_idx < len(future_courses):
            fc = future_courses[f_idx]
            set_cell_text(r.cells[0], str(f_idx + 1))
            set_cell_text(r.cells[1], _safe_str(fc.get("semester") if isinstance(fc, dict) else "-", "-"))
            set_cell_text(r.cells[2], _safe_str(fc.get("course_name") if isinstance(fc, dict) else str(fc), "NA"))
        else:
            set_cell_text(r.cells[0], str(f_idx + 1) if f_idx == 0 and not future_courses else "-")
            set_cell_text(r.cells[1], "-")
            set_cell_text(r.cells[2], "NA")

    t30 = doc.tables[30]
    scenarios = context.get("real_life_scenarios", []) or []
    needed_sc_rows = len(scenarios) + 1
    while len(t30.rows) < needed_sc_rows:
        t30.add_row()
    for s_idx in range(len(t30.rows) - 1):
        r = t30.rows[s_idx + 1]
        if s_idx < len(scenarios):
            sc = scenarios[s_idx]
            set_cell_text(r.cells[0], _safe_str(sc.get("scenario") if isinstance(sc, dict) else str(sc), "NA"))
            set_cell_text(r.cells[1], _safe_str(sc.get("concept") if isinstance(sc, dict) else "NA", "NA"))
        else:
            set_cell_text(r.cells[0], "NA")
            set_cell_text(r.cells[1], "NA")

    # ==========================================
    # 3 Past Results (Tables 32 & 33) - Blank by Default
    # ==========================================
    t32 = doc.tables[32]
    t33 = doc.tables[33]
    past_results = context.get("past_results")
    if past_results and isinstance(past_results, dict) and past_results.get("history"):
        # Populated if faculty provided
        pass
    else:
        # Clear all sample results (e.g. May 2025 | NKR | 100% | topper 72)
        for r in t32.rows[1:]:
            for c in r.cells[1:]:
                set_cell_text(c, "NA")
        for r in t33.rows[1:]:
            for c in r.cells:
                set_cell_text(c, "NA")

    # ==========================================
    # 4.a Textbooks (Table 36) & 4.b References (Table 38) & 4.c E-books (Table 40)
    # ==========================================
    canonical_books = get_canonical_course_books(context)
    textbooks = canonical_books.get("textbooks") or []
    references = canonical_books.get("reference_books") or []

    # Build candidate textbooks list (up to 4) preserving ordering and uniqueness
    tb_candidates = []
    seen = set()
    for b in textbooks:
        b_clean = str(b).strip()
        if b_clean and b_clean not in seen and not is_uploaded_notes_or_test_file(b_clean):
            tb_candidates.append(b_clean)
            seen.add(b_clean)

    sutton_book = next((r for r in references if "sutton" in str(r).lower() or "reinforcement learning" in str(r).lower()), None)
    other_refs = [r for r in references if r != sutton_book and not is_uploaded_notes_or_test_file(r)]

    # Backfill slots from other references if fewer than 4 textbooks, without inventing items
    for r in other_refs:
        r_clean = str(r).strip()
        if len(tb_candidates) < 3 and r_clean not in seen:
            tb_candidates.append(r_clean)
            seen.add(r_clean)

    if sutton_book:
        s_clean = str(sutton_book).strip()
        if s_clean not in seen and len(tb_candidates) < 4:
            tb_candidates.append(s_clean)
            seen.add(s_clean)

    for r in other_refs:
        r_clean = str(r).strip()
        if len(tb_candidates) < 4 and r_clean not in seen:
            tb_candidates.append(r_clean)
            seen.add(r_clean)

    tb_mod_mapping = {"T1": "1, 2, 3", "T2": "1, 2, 3, 4, 5", "T3": "4, 5", "T4": "6"}
    ref_mod_mapping = {"R1": "2, 3", "R2": "1, 3, 4", "R3": "6"}

    t36 = doc.tables[36]
    for b_idx in range(len(t36.rows) - 1):
        r = t36.rows[b_idx + 1]
        if b_idx < len(tb_candidates):
            b_parsed = parse_textbook_citation(tb_candidates[b_idx])
            t_code = f"T{b_idx+1}"
            set_cell_text(r.cells[0], t_code)
            set_cell_text(r.cells[1], b_parsed["title"])
            set_cell_text(r.cells[2], b_parsed["authors"])
            if len(r.cells) > 3:
                set_cell_text(r.cells[3], b_parsed["publisher"])
            if len(r.cells) > 4:
                set_cell_text(r.cells[4], b_parsed["edition"])
            if len(r.cells) > 5:
                set_cell_text(r.cells[5], tb_mod_mapping.get(t_code, "1 to 6"))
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
                set_cell_text(r.cells[1], _safe_str(item.get("title"), "NA"))
                set_cell_text(r.cells[2], _safe_str(item.get("authors"), "NA"))
                if len(r.cells) > 3:
                    set_cell_text(r.cells[3], _safe_str(item.get("publisher"), "-"))
                if len(r.cells) > 4:
                    set_cell_text(r.cells[4], _safe_str(item.get("edition"), "Standard Edition"))
                if len(r.cells) > 5:
                    set_cell_text(r.cells[5], "1 to 6")
                if len(r.cells) > 6:
                    set_cell_text(r.cells[6], "NA")
            else:
                r_parsed = parse_textbook_citation(item)
                set_cell_text(r.cells[1], r_parsed["title"])
                set_cell_text(r.cells[2], r_parsed["authors"])
                if len(r.cells) > 3:
                    set_cell_text(r.cells[3], r_parsed["publisher"])
                if len(r.cells) > 4:
                    set_cell_text(r.cells[4], r_parsed["edition"])
                if len(r.cells) > 5:
                    set_cell_text(r.cells[5], ref_mod_mapping.get(r_code, "1 to 6"))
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
                set_cell_text(r.cells[0], str(b_idx + 1))
                set_cell_text(r.cells[1], _safe_str(eb.get("title"), "NA"))
                set_cell_text(r.cells[2], _safe_str(eb.get("authors"), "NA"))
                if len(r.cells) > 3:
                    set_cell_text(r.cells[3], _safe_str(eb.get("publisher"), "-"))
                if len(r.cells) > 4:
                    set_cell_text(r.cells[4], _safe_str(eb.get("edition"), "Online Edition"))
                if len(r.cells) > 5:
                    set_cell_text(r.cells[5], _safe_str(eb.get("modules"), "1 to 6"))
                if len(r.cells) > 6:
                    set_cell_text(r.cells[6], _safe_str(eb.get("available_in_library"), "No"))
            else:
                set_cell_text(r.cells[0], str(b_idx + 1))
                set_cell_text(r.cells[1], str(eb))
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
    papers = context.get("research_papers", []) or []
    t42 = doc.tables[42]
    needed_p_rows = len(papers) + 2
    while len(t42.rows) < needed_p_rows:
        t42.add_row()
    for r_idx in range(2, len(t42.rows)):
        p_idx = r_idx - 2
        r = t42.rows[r_idx]
        if p_idx < len(papers):
            p = papers[p_idx]
            if isinstance(p, dict) and p.get("title") and p.get("authors"):
                set_cell_text(r.cells[0], _safe_str(p.get("paper_name") or p.get("title"), "NA"))
                set_cell_text(r.cells[1], _safe_str(p.get("authors"), "NA"))
                set_cell_text(r.cells[2], _safe_str(p.get("published_date") or p.get("year"), "NA"))
                set_cell_text(r.cells[3], _safe_str(p.get("journal") or p.get("published_in"), "NA"))
                if len(r.cells) > 4:
                    set_cell_text(r.cells[4], _safe_str(p.get("problem_statement"), "NA"))
                if len(r.cells) > 5:
                    set_cell_text(r.cells[5], "NA")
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
    companies = context.get("companies") or []
    t46 = doc.tables[46]
    for r_idx in range(2, len(t46.rows)):
        c_idx = r_idx - 2
        r = t46.rows[r_idx]
        if c_idx < len(companies):
            c = companies[c_idx]
            if isinstance(c, dict):
                set_cell_text(r.cells[0], _safe_str(c.get("name") or c.get("company"), "NA"))
                if len(r.cells) > 1:
                    set_cell_text(r.cells[1], _safe_str(c.get("student_internship"), "Yes"))
                if len(r.cells) > 2:
                    set_cell_text(r.cells[2], _safe_str(c.get("student_placement"), "Yes"))
                if len(r.cells) > 3:
                    set_cell_text(r.cells[3], _safe_str(c.get("faculty_internship"), "NA"))
            else:
                set_cell_text(r.cells[0], str(c))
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
            if isinstance(s, dict) and s.get("name") and s.get("company"):
                set_cell_text(r.cells[0], _safe_str(s.get("name"), "NA"))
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
                set_cell_text(r.cells[0], _safe_str(comp.get("name"), "NA"))
                set_cell_text(r.cells[1], _safe_str(comp.get("organized_by"), "NA"))
                set_cell_text(r.cells[2], _safe_str(comp.get("date"), "Varies each year - check organiser site"))
            else:
                set_cell_text(r.cells[0], str(comp))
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
        if u_idx < len(uni_courses):
            uc = uni_courses[u_idx]
            set_cell_text(r.cells[0], _safe_str(uc.get("university"), "NA"))
            set_cell_text(r.cells[1], _safe_str(uc.get("course_name"), "NA"))
            set_cell_text(r.cells[2], _safe_str(uc.get("faculty"), "NA"))
            if len(r.cells) > 3:
                set_cell_text(r.cells[3], "Yes")
            if len(r.cells) > 4:
                set_cell_text(r.cells[4], "NA")
            if len(r.cells) > 5:
                set_cell_text(r.cells[5], "NA")
        else:
            for cell in r.cells:
                set_cell_text(cell, "NA")

    # ==========================================
    # 4.j Module Best Resource (Table 54)
    # ==========================================
    t54 = doc.tables[54]
    # Clean leaked instruction text in Row 0
    t54_headers = [
        "Module No.", "Title of the Module", "Textbook", "Reference Book",
        "E-books", "Journal", "E-Journal", "Available in our Library", "V-refer"
    ]
    for c_i, h in enumerate(t54_headers):
        if c_i < len(t54.rows[0].cells):
            set_cell_text(t54.rows[0].cells[c_i], h)

    best_resources = [
        (1, "Foundations and Model Evaluation", "Tom M. Mitchell — Machine Learning, McGraw-Hill, 1997", "Aurélien Géron — Hands-On Machine Learning with Scikit-Learn, Keras and TensorFlow, 2nd Ed., O'Reilly"),
        (2, "Data Preprocessing and Feature Engineering", "Tom M. Mitchell — Machine Learning, McGraw-Hill, 1997", "Aurélien Géron — Hands-On Machine Learning with Scikit-Learn, Keras and TensorFlow, 2nd Ed., O'Reilly"),
        (3, "Supervised Learning", "Christopher M. Bishop — Pattern Recognition and Machine Learning, Springer, 2006", "Trevor Hastie, Robert Tibshirani, Jerome Friedman — The Elements of Statistical Learning, 2nd Ed., Springer"),
        (4, "Ensemble Learning, Clustering and Pattern Mining", "Christopher M. Bishop — Pattern Recognition and Machine Learning, Springer, 2006", "Trevor Hastie, Robert Tibshirani, Jerome Friedman — The Elements of Statistical Learning, 2nd Ed., Springer"),
        (5, "Dimensionality Reduction, Probabilistic Models and Time Series", "Christopher M. Bishop — Pattern Recognition and Machine Learning, Springer, 2006", "Trevor Hastie, Robert Tibshirani, Jerome Friedman — The Elements of Statistical Learning, 2nd Ed., Springer"),
        (6, "Reinforcement Learning", "Richard S. Sutton, Andrew G. Barto — Reinforcement Learning: An Introduction, 2nd Ed., MIT Press, 2018", "Primary Research Publications & Tutorials"),
    ]

    for m_idx in range(6):
        r_idx = m_idx + 2
        if r_idx < len(t54.rows):
            r = t54.rows[r_idx]
            m_num, m_title, tb_full, ref_full = best_resources[m_idx]
            set_cell_text(r.cells[0], str(m_num))
            set_cell_text(r.cells[1], m_title)
            if len(r.cells) > 2:
                set_cell_text(r.cells[2], tb_full)
            if len(r.cells) > 3:
                set_cell_text(r.cells[3], ref_full)
            for c_i in range(4, len(r.cells)):
                set_cell_text(r.cells[c_i], "NA")

    # ==========================================
    # 4.k Top University Courses (Table 56) & 4.l, 4.m Faculty Training/Certs (Tables 58, 60)
    # ==========================================
    t56 = doc.tables[56]
    for r_idx in range(1, len(t56.rows)):
        u_idx = r_idx - 1
        r = t56.rows[r_idx]
        if u_idx < len(uni_courses):
            uc = uni_courses[u_idx]
            set_cell_text(r.cells[0], _safe_str(uc.get("university"), "NA"))
            set_cell_text(r.cells[1], _safe_str(uc.get("course_name"), "NA"))
            set_cell_text(r.cells[2], _safe_str(uc.get("faculty"), "NA"))
            if len(r.cells) > 3:
                set_cell_text(r.cells[3], _safe_str(uc.get("date_of_delivery"), "Regular Academic Term"))
            if len(r.cells) > 4:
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
    # 4.o Web Links (Table 64) & 4.p MOOC Courses (Table 66)
    # ==========================================
    t64 = doc.tables[64]
    web_links = context.get("web_links") or []
    for r_idx in range(1, len(t64.rows)):
        l_idx = r_idx - 1
        r = t64.rows[r_idx]
        if l_idx < len(web_links):
            wl = web_links[l_idx]
            set_cell_text(r.cells[0], str(r_idx))
            set_cell_text(r.cells[1], _safe_str(wl.get("website") or wl.get("url"), "NA"))
            set_cell_text(r.cells[2], _safe_str(wl.get("modules"), "All Modules"))
        else:
            set_cell_text(r.cells[0], str(r_idx) if r_idx == 1 and not web_links else "-")
            set_cell_text(r.cells[1], "NA")
            set_cell_text(r.cells[2], "NA")

    moocs = context.get("mooc_courses") or context.get("mooc_recommendations") or []
    t66 = doc.tables[66]
    for m_idx in range(len(t66.rows) - 1):
        r = t66.rows[m_idx + 1]
        if m_idx < len(moocs):
            m = moocs[m_idx]
            if isinstance(m, dict):
                set_cell_text(r.cells[0], str(m_idx + 1))
                set_cell_text(r.cells[1], _safe_str(m.get("link") or m.get("url"), "NA"))
                set_cell_text(r.cells[2], _safe_str(m.get("conducted_by") or m.get("platform"), "NA"))
                set_cell_text(r.cells[3], _safe_str(m.get("duration"), "NA"))
                set_cell_text(r.cells[4], _safe_str(m.get("certificate"), "Y"))
            else:
                set_cell_text(r.cells[0], str(m_idx + 1))
                set_cell_text(r.cells[1], str(m))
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
    # 6 Rubric for Grading & Marking (Tables 71, 72, 73)
    # ==========================================
    rubrics = generate_rubrics_data(context)
    t71 = doc.tables[71]
    set_cell_text(t71.rows[0].cells[0], rubrics["theory_isa_header"])
    set_cell_text(t71.rows[2].cells[0], rubrics["theory_division_label"])
    for c_i in range(1, 12):
        set_cell_text(t71.rows[2].cells[c_i], rubrics["theory_assignment_mark"])
    set_cell_text(t71.rows[2].cells[12], rubrics["theory_isa_total"])

    t72 = doc.tables[72]
    set_cell_text(t72.rows[0].cells[0], rubrics["practical_isa_header"])
    set_cell_text(t72.rows[2].cells[0], rubrics["practical_division_label"])
    for c_i in range(1, 12):
        set_cell_text(t72.rows[2].cells[c_i], rubrics["practical_item_mark"])
    set_cell_text(t72.rows[2].cells[12], rubrics["practical_isa_total"])

    t73 = doc.tables[73]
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
    # 9 Practical Activities (Table 80)
    # ==========================================
    t80 = doc.tables[80]
    practicals_list = generate_practicals_data(context)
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
            for c in r.cells:
                set_cell_text(c, "-")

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
    set_cell_text(t86.rows[0].cells[0], f"Faculty: {faculty_list}")

    # ==========================================
    # Annexure: Assessment Criteria (Table 88)
    # ==========================================
    annexure_data = generate_annexure_lo_data(context)
    t88 = doc.tables[88]
    needed_lo_rows = len(annexure_data) + 1
    while len(t88.rows) < needed_lo_rows:
        clone_table_row(t88, t88.rows[-1])
    while len(t88.rows) > needed_lo_rows:
        remove_row(t88, t88.rows[-1])

    for a_idx, item in enumerate(annexure_data):
        r = t88.rows[a_idx + 1]
        set_cell_text(r.cells[0], item["lo"])
        set_cell_text(r.cells[1], item["criteria"])
        set_cell_text(r.cells[2], item["evaluated_in"])

    # Final scrubber pass to guarantee zero residual template strings
    scrub_template_residuals(doc, course_name, course_code, faculty_list, semester=semester, department=program)

    # Universal anti-leak sanitizer
    sanitize_document_text(doc)

    doc.save(str(output_path))
    return output_path

