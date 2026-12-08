"""
Builds the export context for generate_aap_docx() from the database.
Read only: never writes to aap_sections, so approvals and faculty edits
are never reset by assembling the document.
"""
import logging
from typing import Any

from app.models.aap_section import AAPSection
from app.models.course import Course

logger = logging.getLogger(__name__)

# Per-document section containers read by the individual generators.
_DOC_SECTION_CONTEXT_KEYS = {
    "mapping": "mapping_sections",
    "handbook": "handbook_sections",
    "detailed_syllabus": "detailed_syllabus_sections",
    "audit": "audit_sections",
    "question_paper": "question_paper_sections",
}


def _effective_content(section: AAPSection) -> Any:
    # faculty_override is a boolean flag ("has this been manually edited"),
    # not a second copy of the data -- the actual content, edited or
    # original, always lives in section.content.
    return section.content


def build_context_from_db(
    course: Course,
    sections: list[AAPSection],
    *,
    allow_external_network: bool = False,
    db: Any = None,
) -> dict:
    ctx: dict[str, Any] = dict(course.context_snapshot or {})
    resolved_faculty = get_faculty_name(course, db=db)
    existing_oh = ctx.get("office_hours")
    if existing_oh is None and isinstance(ctx.get("course"), dict):
        existing_oh = ctx["course"].get("office_hours")

    ctx["course"] = {
        **(ctx.get("course") or {}),
        "course_id": str(course.id),
        "course_name": course.course_name,
        "course_code": course.course_code or "course",
        "semester": course.semester or "",
        "academic_year": course.academic_year or "2026-27",
        "program": course.program or "",
        "department": course.department or "",
        "teaching_hours": course.teaching_hours,
        "credits": course.credits,
        "prerequisites": course.prerequisites or "",
    }
    if resolved_faculty:
        ctx["course"]["faculty_name"] = resolved_faculty
        ctx["course"]["faculty_list"] = resolved_faculty
        ctx["faculty_name"] = resolved_faculty
    if existing_oh is not None:
        ctx["office_hours"] = existing_oh
        ctx["course"]["office_hours"] = existing_oh

    per_doc: dict[str, dict[str, Any]] = {k: {} for k in _DOC_SECTION_CONTEXT_KEYS}
    aap_override_keys: set[str] = set()
    aap_faculty_edited_keys: set[str] = set()

    for section in sections:
        value = _effective_content(section)
        if value is None:
            continue
        doc_type = getattr(section, "document_type", None) or "aap"
        if doc_type == "aap" and (
            getattr(section, "faculty_override", False)
            or getattr(section, "status", None) == "faculty_edited"
        ):
            aap_faculty_edited_keys.add(section.section_key)
        if doc_type == "aap" and (
            getattr(section, "faculty_override", False)
            or getattr(section, "updated_at", None) is not None
            or getattr(section, "status", None) in ("faculty_edited", "approved")
        ):
            aap_override_keys.add(section.section_key)

        # Sections of the other documents (handbook, detailed syllabus, ...) share
        # section keys such as "textbooks" with the AAP but have a different shape.
        # They must never be merged into the flat AAP context, otherwise they
        # overwrite the AAP's own data (this crashed AAP generation with KeyError: 0).
        if doc_type != "aap":
            if doc_type in per_doc:
                per_doc[doc_type][section.section_key] = value
            continue

        if section.section_key == "references":
            parsed = dict(ctx.get("parsed_syllabus") or {})
            parsed["references"] = value
            ctx["parsed_syllabus"] = parsed
        elif section.section_key == "nba_annexure":
            ctx["nba_compliance"] = value
        else:
            ctx[section.section_key] = value

    for doc_type, ctx_key in _DOC_SECTION_CONTEXT_KEYS.items():
        if per_doc[doc_type] and doc_type in ("handbook", "detailed_syllabus", "audit"):
            ctx[ctx_key] = per_doc[doc_type]
    ctx["_document_sections"] = per_doc

    # Reuse confirmed Programme Structure facts from course snapshot or approved Detailed Syllabus
    # so downstream document generators never re-scan the Programme Structure PDF.
    confirmed_sf = ctx.get("confirmed_structure_facts")
    if not (isinstance(confirmed_sf, dict) and confirmed_sf.get("confirmed")):
        ds_info = per_doc.get("detailed_syllabus", {}).get("course_info")
        if isinstance(ds_info, dict) and isinstance(ds_info.get("confirmed_structure_facts"), dict):
            confirmed_sf = ds_info["confirmed_structure_facts"]
            ctx["confirmed_structure_facts"] = confirmed_sf
    if isinstance(confirmed_sf, dict) and confirmed_sf.get("confirmed"):
        sf_course = confirmed_sf.get("course") or {}
        if sf_course.get("vertical"):
            ctx["course"]["vertical"] = sf_course["vertical"]
        if sf_course.get("theory_hours") is not None:
            ctx["course"]["theory_hours"] = sf_course["theory_hours"]
        if sf_course.get("practical_hours") is not None:
            ctx["course"]["practical_hours"] = sf_course["practical_hours"]
        if sf_course.get("tutorial_hours") is not None:
            ctx["course"]["tutorial_hours"] = sf_course["tutorial_hours"]
        if sf_course.get("credits") is not None:
            ctx["course"]["credits"] = sf_course["credits"]
        if sf_course.get("preferred_semester") is not None:
            ctx["course"]["preferred_semester"] = sf_course["preferred_semester"]
        if confirmed_sf.get("paired_lab_course"):
            ctx["course"]["paired_lab_course"] = confirmed_sf["paired_lab_course"]
        if confirmed_sf.get("assessment"):
            ctx["course"]["structure_assessment"] = confirmed_sf["assessment"]
        if confirmed_sf.get("prerequisites_resolved"):
            ctx["course"]["prerequisites_resolved"] = confirmed_sf["prerequisites_resolved"]

    # Merge faculty_name / office_hours edited in aap.course_details section if present
    c_details = ctx.get("course_details")
    if isinstance(c_details, dict):
        cd_fac = c_details.get("faculty_name") or c_details.get("faculty_list")
        if cd_fac and str(cd_fac).strip() and str(cd_fac).strip().lower() not in ("course faculty", "faculty member", "na"):
            ctx["course"]["faculty_name"] = str(cd_fac).strip()
            ctx["course"]["faculty_list"] = str(cd_fac).strip()
            ctx["faculty_name"] = str(cd_fac).strip()
        if c_details.get("office_hours") is not None:
            ctx["office_hours"] = c_details["office_hours"]
            ctx["course"]["office_hours"] = c_details["office_hours"]


    from app.services.generators.base_generator import get_canonical_modules
    can_mods = get_canonical_modules(ctx)
    if can_mods:
        ctx["canonical_modules"] = can_mods
        ctx["modules"] = can_mods
        ctx["total_hours"] = sum(int(m.get("hours") or 0) for m in can_mods)

    # Verification Layer: ground external items (papers, books, MOOCs, links, companies, speakers)
    try:
        from app.services.external_verifier_service import get_or_create_verified_context
        c_id = str(course.id) if hasattr(course, "id") else str((ctx.get("course") or {}).get("course_id", "default"))
        verified_data = get_or_create_verified_context(
            c_id,
            ctx,
            db_session=db,
            allow_network=allow_external_network,
            allow_llm=allow_external_network,
        )
        if verified_data:
            ctx["verified_context"] = verified_data
            ctx["verification_audit"] = verified_data.get("audit_trail", [])
            for vk in [
                "textbooks",
                "research_papers",
                "problem_statements",
                "reference_books",
                "ebooks",
                "companies",
                "guest_speakers",
                "technical_competitions",
                "faculty_top_schools",
                "top_university_courses",
                "overlap_audit_table",
                "module_best_resources",
                "certifications",
                "refresher_training",
                "best_practices",
                "web_links",
                "mooc_courses",
                "activity_comparisons",
                "activity_comparison_logs",
                "prerequisites",
                "future_courses",
                "real_life_scenarios",
            ]:
                if vk in ("research_papers", "problem_statements"):
                    ctx[vk] = list(verified_data.get(vk) or [])
                elif verified_data.get(vk):
                    ctx[vk] = verified_data[vk]
    except Exception as exc:
        logger.warning("Could not run external verification layer: %s", exc)

    # Phase 3: If an Approved Detailed Syllabus is linked (or embedded in context_snapshot),
    # hydrate AAP / Handbook / Audit deterministically from confirmed_structure_facts + approved DS
    # so COs, modules, LOs, PIs, CO-PO, CO-PSO, scheme, marks, and Annexure are copied verbatim!
    approved_ds_content = ctx.get("approved_detailed_syllabus") if isinstance(ctx.get("approved_detailed_syllabus"), dict) else None
    if not approved_ds_content and db is not None and ctx.get("approved_detailed_syllabus_id"):
        try:
            import uuid as _uuid
            from app.models.detailed_syllabus import DetailedSyllabus
            ds_row = db.get(DetailedSyllabus, _uuid.UUID(str(ctx["approved_detailed_syllabus_id"])))
            if ds_row and ds_row.status == "Approved" and isinstance(ds_row.content, dict):
                approved_ds_content = ds_row.content
        except Exception as ds_exc:
            logger.debug("Could not load linked approved Detailed Syllabus: %s", ds_exc)

    if isinstance(confirmed_sf, dict) and confirmed_sf.get("confirmed") and isinstance(approved_ds_content, dict):
        from app.services.aap_deterministic_hydrator import hydrate_aap_context_deterministically
        ctx = hydrate_aap_context_deterministically(
            confirmed_structure_facts=confirmed_sf,
            approved_ds_content=approved_ds_content,
            faculty_details=ctx.get("faculty_details") if isinstance(ctx.get("faculty_details"), dict) else None,
            program=course.program or (ctx.get("course") or {}).get("program"),
            academic_year=course.academic_year or (ctx.get("course") or {}).get("academic_year"),
            existing_context=ctx,
        )

    # Review Hub faculty overrides (from editable aap.course_foundations, aap.section_4_resources, aap.course_details)
    # take precedence so faculty edits, additions, and deletions reflect in generated DOCX.
    if isinstance(c_details, dict):
        for link_k in ("vrefer_link", "v_refer_link", "teams_link", "microsite_link", "cluster_mentor"):
            v = c_details.get(link_k)
            if v is not None and str(v).strip() not in ("", "--", "NA"):
                ctx["course"][link_k] = str(v).strip()
    found_sec = ctx.get("course_foundations")
    if isinstance(found_sec, dict):
        is_f_ov = "course_foundations" in aap_override_keys
        for fk in ("prerequisites", "future_courses", "real_life_scenarios"):
            if fk in found_sec and isinstance(found_sec[fk], list) and (is_f_ov or found_sec[fk]):
                ctx[fk] = found_sec[fk]
    sec4_ed = ctx.get("section_4_resources")
    if isinstance(sec4_ed, dict):
        is_s4_ov = "section_4_resources" in aap_override_keys
        is_s4_faculty_ov = "section_4_resources" in aap_faculty_edited_keys
        from app.services.aap_section4_verifier import is_valid_4d_paper_record
        for sk in (
            "textbooks", "reference_books", "ebooks", "research_papers", "problem_statements",
            "companies", "guest_speakers", "technical_competitions", "faculty_top_schools",
            "top_university_courses", "certifications", "refresher_training",
            "best_practices", "web_links", "mooc_courses",
        ):
            if sk not in sec4_ed or not isinstance(sec4_ed[sk], list):
                continue
            if sk == "research_papers":
                valid_ed = [p for p in sec4_ed["research_papers"] if is_valid_4d_paper_record(p)]
                if is_s4_faculty_ov and valid_ed:
                    ctx["research_papers"] = valid_ed
                elif not ctx.get("verified_context") and valid_ed:
                    ctx["research_papers"] = valid_ed
            elif sk == "problem_statements":
                if is_s4_faculty_ov and sec4_ed["problem_statements"]:
                    ctx["problem_statements"] = sec4_ed["problem_statements"]
                elif not ctx.get("verified_context") and sec4_ed["problem_statements"]:
                    ctx["problem_statements"] = sec4_ed["problem_statements"]
            elif is_s4_ov or sec4_ed[sk]:
                ctx[sk] = sec4_ed[sk]
                if sk == "reference_books":
                    ctx["references"] = sec4_ed[sk]
    if isinstance(ctx.get("research_papers"), list):
        from app.services.aap_section4_verifier import is_valid_4d_paper_record
        ctx["research_papers"] = [p for p in ctx["research_papers"] if is_valid_4d_paper_record(p)]
    sec10_ed = ctx.get("section_10_activity_comparison")
    is_s10_ov = "section_10_activity_comparison" in aap_override_keys
    if isinstance(sec10_ed, dict) and isinstance(sec10_ed.get("activity_comparisons"), list):
        if is_s10_ov or sec10_ed["activity_comparisons"]:
            ctx["activity_comparisons"] = sec10_ed["activity_comparisons"]
    elif isinstance(sec10_ed, list) and (is_s10_ov or sec10_ed):
        ctx["activity_comparisons"] = sec10_ed

    from app.services.catalogue_service import get_catalogue
    from app.services.mapping_engine import compute_mappings
    prog = course.program or (ctx.get("course") or {}).get("program") or ctx.get("program")
    cat = get_catalogue(prog)
    # Preserve verbatim copied mappings from Approved Detailed Syllabus (DO NOT recompute!)
    already_copied = isinstance(ctx.get("derived_mappings"), dict) and ctx["derived_mappings"].get("copied_from_approved_detailed_syllabus")
    if not already_copied:
        mapping_sec = per_doc.get("mapping", {}).get("curriculum_mapping") or ctx.get("curriculum_mapping")
        if isinstance(mapping_sec, dict):
            chain = mapping_sec.get("chain") or (mapping_sec if "learning_outcomes" in mapping_sec else None)
            if chain:
                ctx["curriculum_mapping"] = chain
        if cat:
            derived = compute_mappings(ctx, cat)
            ctx["derived_mappings"] = derived
            ctx["catalogue"] = cat
        else:
            ctx["derived_mappings"] = None
            ctx["catalogue_missing"] = True
    elif cat:
        ctx["catalogue"] = cat

    return ctx



def get_faculty_name(course: Any, db: Any = None) -> str:
    """Return the faculty/user name for a course, or '' when unknown.
    Never reads a non-existent attribute directly on Course.
    Checks:
    1. course.context_snapshot / dict snapshot (faculty_name, faculty, faculty_list)
    2. Associated User record via course.user_id if db is provided
    """
    if not course:
        return ""

    # 1. If course is a dictionary
    if isinstance(course, dict):
        fn = course.get("faculty_name") or course.get("faculty") or course.get("faculty_list")
        if fn and str(fn).strip():
            return str(fn).strip()
        ctx = course.get("context_snapshot")
        if isinstance(ctx, dict):
            fn = ctx.get("faculty_name") or ctx.get("faculty") or ctx.get("faculty_list")
            if fn and str(fn).strip():
                return str(fn).strip()
            course_sub = ctx.get("course")
            if isinstance(course_sub, dict):
                fn = course_sub.get("faculty_name") or course_sub.get("faculty") or course_sub.get("faculty_list")
                if fn and str(fn).strip():
                    return str(fn).strip()

    # 2. If course is an object, check context_snapshot safely
    ctx = getattr(course, "context_snapshot", None)
    if isinstance(ctx, dict):
        fn = ctx.get("faculty_name") or ctx.get("faculty") or ctx.get("faculty_list")
        if fn and str(fn).strip():
            return str(fn).strip()
        course_sub = ctx.get("course")
        if isinstance(course_sub, dict):
            fn = course_sub.get("faculty_name") or course_sub.get("faculty") or course_sub.get("faculty_list")
            if fn and str(fn).strip():
                return str(fn).strip()

    # 3. Check associated User record via course.user_id
    user_id = getattr(course, "user_id", None)
    if not user_id and isinstance(course, dict):
        user_id = course.get("user_id")

    if db is not None and user_id:
        try:
            from app.models.user import User
            user = db.query(User).filter(User.id == user_id).first()
            if user and user.full_name and user.full_name.strip():
                return user.full_name.strip()
        except Exception:
            pass

    return ""


def is_paper_approved(paper: Any) -> bool:
    """Checks if a question paper is approved and has valid questions."""
    if not paper:
        return False
    questions = getattr(paper, "questions", None) if hasattr(paper, "questions") else (paper.get("questions") if isinstance(paper, dict) else None)
    if not questions:
        return False
    status = getattr(paper, "status", None) if hasattr(paper, "status") else (paper.get("status") if isinstance(paper, dict) else None)
    if status in ("Approved", "Exported"):
        return True
    has_flagged = any(
        q.get("needs_faculty_edit")
        or q.get("status") == "flagged"
        or "[Needs Faculty" in str(q.get("question_text", ""))
        or "INSUFFICIENT" in str(q.get("question_text", "")).upper()
        for q in questions if isinstance(q, dict)
    )
    if has_flagged:
        return False
    return all(q.get("status") == "approved" for q in questions if isinstance(q, dict))


def build_bundle_inputs(db, course: Course, *, wait_for_verification: bool = False) -> tuple[dict, dict, dict]:
    """Single place that builds (context, paper_dict, audit_dict) for the 5-document bundle,
    from the course record and the saved (approved) sections."""
    import os as _os
    from app.models.question_paper import QuestionPaper

    _net_flag = _os.getenv("COURSECRAFT_ALLOW_NETWORK", "").strip().lower()
    _net_enabled = (
        False
        if _net_flag in ("0", "false", "no")
        else (True if _net_flag in ("1", "true", "yes") else _os.getenv("COURSECRAFT_TESTING") != "1")
    )

    if wait_for_verification and _net_enabled:
        try:
            from app.services.external_verifier_service import wait_for_warming_if_active
            wait_for_warming_if_active(str(course.id), timeout_s=60.0)
        except Exception:
            pass

    sections = db.query(AAPSection).filter(AAPSection.course_id == course.id).all()
    allow_net = bool(wait_for_verification and _net_enabled)
    context = build_context_from_db(course, sections, allow_external_network=allow_net, db=db)
    if not wait_for_verification:
        context["_assembly_offline"] = True
    doc_sections = context.get("_document_sections") or {}

    papers = (
        db.query(QuestionPaper)
        .filter(QuestionPaper.course_id == course.id)
        .order_by(QuestionPaper.version.desc(), QuestionPaper.updated_at.desc())
        .all()
    )
    # Rule: use ONLY the approved paper for this course and version
    approved_paper = papers[0] if (papers and is_paper_approved(papers[0])) else None

    # Resolve header fields from course record (blank if unknown, never hardcoded)
    course_dept = (course.department or course.program or "").strip()
    course_sem = str(course.semester).strip() if course.semester is not None else ""

    if approved_paper:
        struct = approved_paper.structure_settings or {}
        p_details = struct.get("paper_details") or {}
        department = (p_details.get("department") or course_dept).strip()
        semester = str(p_details.get("semester") or course_sem).strip()
        exam_type = p_details.get("exam_type") or approved_paper.exam_type or ""
        exam_date = p_details.get("exam_date") or approved_paper.exam_date or ""
        duration = p_details.get("duration") or approved_paper.duration or ""
        total_marks = approved_paper.total_marks or 20
        raw_questions = approved_paper.questions or []

        # 1. Used Course Outcomes
        used_co_keys = set()
        for q in raw_questions:
            co_val = str(q.get("co_mapped") or "").strip().upper()
            for part in co_val.replace(";", ",").split(","):
                p = part.strip()
                if p:
                    used_co_keys.add(p)
        all_cos = context.get("course_outcomes", [])
        used_cos = [
            co for co in all_cos
            if str(co.get("code") or co.get("co_id") or co.get("no") or "").strip().upper() in used_co_keys
        ]
        if not used_cos and used_co_keys:
            used_cos = [{"code": k, "description": f"Course Outcome {k}"} for k in sorted(used_co_keys)]

        # 2. Module weights: prefer live audit_data from finalized paper, else compute from studio config
        aud_saved = dict(approved_paper.audit_data or {})
        mod_actual: dict[str, float] = {}
        for q in raw_questions:
            m = str(q.get("module_no") or q.get("unit") or "1")
            mod_actual[m] = mod_actual.get(m, 0.0) + float(q.get("marks") or 0.0)
        sum_actual = sum(mod_actual.values()) or float(total_marks)

        modules_cfg = struct.get("modules_config") or struct.get("weightage_config") or []
        if aud_saved.get("module_weights"):
            module_weights = aud_saved["module_weights"]
        elif modules_cfg:
            module_weights = []
            for m_idx, mc in enumerate(modules_cfg, 1):
                m_num = str(mc.get("module_no") or m_idx)
                actual = mod_actual.get(m_num, 0.0)
                mse_pct = round((actual / sum_actual) * 100.0, 1) if actual > 0 else 0.0
                aap_pct = float(mc.get("aap_pct") or mc.get("target_pct") or 0.0)
                equiv = float(mc.get("target_marks") or round((aap_pct / 100.0) * float(total_marks), 2)) if aap_pct else 0.0
                module_weights.append({
                    "module_no": m_num,
                    "aap_pct": aap_pct,
                    "mse_pct": mse_pct,
                    "equiv_marks": equiv,
                    "actual_marks": actual,
                })
        else:
            module_weights = []
            for m_num in range(1, 7):
                m_str = str(m_num)
                actual = mod_actual.get(m_str, 0.0)
                mse_pct = round((actual / sum_actual) * 100.0, 1) if actual > 0 else 0.0
                module_weights.append({
                    "module_no": m_num,
                    "aap_pct": 0.0,
                    "mse_pct": mse_pct,
                    "equiv_marks": 0.0,
                    "actual_marks": actual,
                })

        # 3. Bloom weights from saved live audit_data or question levels
        if aud_saved.get("bloom_weights"):
            bloom_weights = aud_saved["bloom_weights"]
        else:
            bloom_marks: dict[str, float] = {}
            for q in raw_questions:
                b = str(q.get("bloom_level") or "").strip().lower()
                bloom_marks[b] = bloom_marks.get(b, 0.0) + float(q.get("marks") or 0.0)
            bloom_weights = {}
            for b_key in ["remember", "understand", "apply", "analyze", "evaluate", "create"]:
                act = bloom_marks.get(b_key, 0.0)
                pct = round((act / sum_actual) * 100.0, 1) if act > 0 else 0.0
                bloom_weights[b_key] = {"pct": pct, "marks": act}

        # 4. 30/40/30 category counts
        cat_counts = {"assign": 0.0, "other": 0.0, "gate": 0.0}
        has_any_cat = False
        for q in raw_questions:
            cat = str(q.get("category") or "").strip().lower()
            if cat:
                has_any_cat = True
                m = float(q.get("marks") or 0.0)
                if "assign" in cat:
                    cat_counts["assign"] += m
                elif "other" in cat or "advanced" in cat:
                    cat_counts["other"] += m
                elif "gate" in cat or "thought" in cat:
                    cat_counts["gate"] += m

        # 5. Timing and signatures (blank unless faculty entered them)
        aud_meta = dict(approved_paper.audit_data or {})
        timing_in = aud_meta.get("model_solution_timing") or {}
        f_time = timing_in.get("from_time", "")
        if f_time in ("9:45am", "9:45 AM", "9:45"):
            f_time = ""
        t_time = timing_in.get("to_time", "")
        if t_time in ("10:45am", "10:45 AM", "10:45"):
            t_time = ""
        tot_time = timing_in.get("total_time", "")
        if tot_time in ("01:00", "1:00", "1 Hour"):
            tot_time = ""
        timing_clean = {
            "from_time": f_time,
            "to_time": t_time,
            "total_time": tot_time,
            "exam_duration": timing_in.get("exam_duration", ""),
        }

        paper_dict = {
            "is_approved": True,
            "course_name": p_details.get("subject") or course.course_name,
            "course_code": p_details.get("course_code") or course.course_code or "",
            "semester": semester,
            "department": department,
            "exam_type": exam_type,
            "exam_date": exam_date,
            "duration": duration,
            "total_marks": total_marks,
            "questions": raw_questions,
            "structure_settings": struct,
            "course_outcomes": used_cos,
        }

        faculty_name = get_faculty_name(course, db)
        audit_dict = {
            "has_approved_paper": True,
            "course": {
                "course_name": p_details.get("subject") or course.course_name,
                "course_code": p_details.get("course_code") or course.course_code or "",
                "semester": semester,
                "department": department,
                "faculty_name": faculty_name,
            },
            "total_marks": total_marks,
            "question_rows": raw_questions,
            "module_weights": module_weights,
            "bloom_weights": bloom_weights,
            "category_counts": cat_counts if has_any_cat else None,
            "model_solution_timing": timing_clean,
            "paper_setter": "",
            "cluster_mentor": "",
            "hod_name": "",
            "course_outcomes": used_cos,
        }
    else:
        # Check if question paper sections exist and have questions in review hub
        qp_secs = doc_sections.get("question_paper") or {}
        q_val = qp_secs.get("questions")
        raw_questions = []
        if isinstance(q_val, list) and len(q_val) > 0:
            raw_questions = q_val
        elif hasattr(q_val, "content") and isinstance(q_val.content, list) and len(q_val.content) > 0:
            raw_questions = q_val.content

        faculty_name = get_faculty_name(course, db)

        if raw_questions:
            # 1. Used Course Outcomes
            used_co_keys = set()
            for q in raw_questions:
                co_val = str(q.get("co_mapped") or "").strip().upper()
                for part in co_val.replace(";", ",").split(","):
                    p = part.strip()
                    if p:
                        used_co_keys.add(p)
            all_cos = context.get("course_outcomes", [])
            used_cos = [
                co for co in all_cos
                if str(co.get("code") or co.get("co_id") or co.get("no") or "").strip().upper() in used_co_keys
            ]
            if not used_cos and used_co_keys:
                used_cos = [{"code": k, "description": f"Course Outcome {k}"} for k in sorted(used_co_keys)]

            # 2. Module weights
            mod_actual: dict[str, float] = {}
            for q in raw_questions:
                m = str(q.get("module_no") or q.get("unit") or "1")
                mod_actual[m] = mod_actual.get(m, 0.0) + float(q.get("marks") or 0.0)
            sum_actual = sum(mod_actual.values()) or 20.0
            module_weights = []
            for m_num in range(1, 7):
                m_str = str(m_num)
                actual = mod_actual.get(m_str, 0.0)
                mse_pct = round((actual / sum_actual) * 100.0, 1) if actual > 0 else 0.0
                module_weights.append({
                    "module_no": m_str,
                    "aap_pct": 0.0,
                    "mse_pct": mse_pct,
                    "equiv_marks": 0.0,
                    "actual_marks": actual,
                })

            # 3. Bloom weights
            bloom_marks: dict[str, float] = {}
            for q in raw_questions:
                b = str(q.get("bloom_level") or "").strip().lower()
                bloom_marks[b] = bloom_marks.get(b, 0.0) + float(q.get("marks") or 0.0)
            bloom_weights = {}
            for b_key in ["remember", "understand", "apply", "analyze", "evaluate", "create"]:
                act = bloom_marks.get(b_key, 0.0)
                pct = round((act / sum_actual) * 100.0, 1) if act > 0 else 0.0
                bloom_weights[b_key] = {"pct": pct, "marks": act}

            # 4. Question rows for audit Part B
            audit_q_rows = []
            for q in raw_questions:
                audit_q_rows.append({
                    "question_number": q.get("question_number", 1),
                    "sub_letter": q.get("sub_letter", "A"),
                    "unit": str(q.get("module_no", "1")),
                    "question_text": q.get("question_text", ""),
                    "co_mapped": q.get("co_mapped", "CO1"),
                    "bloom_level": q.get("bloom_level", "Understand"),
                    "category": q.get("category", "40% Other than Assignments & Advanced"),
                    "marks": q.get("marks", 5),
                    "auditor_marks": q.get("marks", 5),
                })

            bp_sec = qp_secs.get("blueprint")
            bp_content = bp_sec if isinstance(bp_sec, dict) else (bp_sec.content if hasattr(bp_sec, "content") else {})
            hd_sec = qp_secs.get("header_details")
            hd_content = hd_sec if isinstance(hd_sec, dict) else (hd_sec.content if hasattr(hd_sec, "content") else {})

            total_marks = hd_content.get("max_marks") or bp_content.get("target_marks") or 20
            exam_type = hd_content.get("exam_name") or "Mid Semester Examination"
            duration = hd_content.get("duration") or "1 Hour"

            paper_dict = {
                "is_approved": True,
                "course_name": hd_content.get("course_name") or course.course_name,
                "course_code": hd_content.get("course_code") or course.course_code or "",
                "semester": str(hd_content.get("semester") or course_sem),
                "department": course_dept,
                "exam_type": exam_type,
                "exam_date": "",
                "duration": duration,
                "total_marks": total_marks,
                "questions": raw_questions,
                "blueprint": bp_content,
                "course_outcomes": used_cos,
            }
            audit_dict = {
                "has_approved_paper": True,
                "course": {
                    "course_name": course.course_name,
                    "course_code": course.course_code or "",
                    "semester": course_sem,
                    "department": course_dept,
                    "faculty_name": faculty_name,
                },
                "total_marks": total_marks,
                "question_rows": audit_q_rows,
                "module_weights": module_weights,
                "bloom_weights": bloom_weights,
                "category_counts": None,
                "model_solution_timing": {},
                "paper_setter": faculty_name,
                "cluster_mentor": "",
                "hod_name": "",
                "course_outcomes": used_cos,
            }
        else:
            paper_dict = {
                "is_approved": False,
                "course_name": course.course_name,
                "course_code": course.course_code or "",
                "semester": course_sem,
                "department": course_dept,
                "questions": [],
                "total_marks": "",
                "course_outcomes": [],
            }
            audit_dict = {
                "has_approved_paper": False,
                "course": {
                    "course_name": course.course_name,
                    "course_code": course.course_code or "",
                    "semester": course_sem,
                    "department": course_dept,
                    "faculty_name": "",
                },
                "total_marks": "",
                "question_rows": [],
                "module_weights": [],
                "bloom_weights": {},
                "category_counts": None,
                "model_solution_timing": {},
                "paper_setter": "",
                "cluster_mentor": "",
                "hod_name": "",
                "course_outcomes": [],
            }

    if doc_sections.get("question_paper"):
        paper_dict["question_paper_sections"] = doc_sections["question_paper"]
    if doc_sections.get("audit"):
        audit_dict["audit_sections"] = doc_sections["audit"]

    return context, paper_dict, audit_dict