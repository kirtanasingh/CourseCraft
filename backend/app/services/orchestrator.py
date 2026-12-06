

import logging
import os
import time
import uuid
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy.orm import Session
from sqlalchemy import select

from app.agents.base import AgentError, reset_agent_metrics, get_agent_metrics

logger = logging.getLogger("coursecraft.orchestrator")
from app.agents.parser_agents import SyllabusParserAgent, MarkingSchemeParserAgent
from app.agents.generation_agents import (
    CourseObjectiveAgent,
    COGeneratorAgent,
    COPOMapperAgent,
    LessonPlannerAgent,
    AssignmentGeneratorAgent,
    AssessmentPlannerAgent,
    LabActivityAgent,
    RubricBuilderAgent,
)
from app.agents.search_agents import (
    ResearchPaperAgent,
    IndustryMapperAgent,
    MOOCAgent,
    GuestSpeakerAgent,
    CompetitionFinderAgent,
)
from app.agents.compliance_agent import NBAComplianceAgent
from app.agents.assembly_agent import DocumentAssemblerAgent
from app.schemas.aap_context import AAPContext, CourseMeta
from app.models.generation_job import GenerationJob
from app.models.aap_section import AAPSection
from app.models.course import Course
from app.services.search_service import (
    get_search_run,
    reset_global_quota_state,
    reset_search_run,
    search_run_scope,
)

LAYER3_AGENT_FIELDS: dict[str, str] = {
    "A11_ResearchPaper": "research_papers",
    "A12_IndustryMapper": "industry_map",
    "A13_MOOC": "mooc_recommendations",
    "A14_GuestSpeaker": "guest_speakers",
    "A15_CompetitionFinder": "competitions",
}


class OrchestratorError(Exception):
    def __init__(self, failed_agents: list[str]):
        self.failed_agents = failed_agents
        super().__init__(f"Agents failed: {', '.join(failed_agents)}")

SECTION_KEYS = [
    "course_objectives", "course_outcomes", "co_po_mapping", "co_pso_mapping",
    "learning_outcomes", "lesson_plan", "assignments", "assessment_plan",
    "lab_practicals", "research_papers", "industry_map", "mooc_recommendations",
    "references", "nba_annexure",
]


def _save_sections(
    context,
    course_id: uuid.UUID,
    db: Session,
    keys: Optional[list[str]] = None,
) -> None:
    """Persists populated sections to aap_sections in a single batched query
    (eliminating 14 sequential SELECT round-trips per stage)."""
    target_keys = keys or SECTION_KEYS
    to_write = {}
    for key in target_keys:
        value = context.section_content(key)
        if value:
            to_write[key] = value
    if not to_write:
        return

    existing_rows = (
        db.query(AAPSection)
        .filter(
            AAPSection.course_id == course_id,
            AAPSection.document_type == "aap",
            AAPSection.section_key.in_(list(to_write.keys())),
        )
        .all()
    )
    existing_map = {row.section_key: row for row in existing_rows}

    new_rows = []
    for key, value in to_write.items():
        existing = existing_map.get(key)
        if existing:
            existing.content = value
            existing.status = "generated"
        else:
            new_rows.append(AAPSection(
                course_id=course_id,
                document_type="aap",
                section_key=key,
                content=value,
                status="generated",
            ))
    if new_rows:
        db.add_all(new_rows)
    db.commit()


def run_pipeline(
    db: Session,
    job_id: uuid.UUID,
    course_meta: CourseMeta,
) -> tuple[AAPContext, Optional[str]]:
    """Dependency-driven DAG pipeline executor.

    Each agent is dispatched the moment its exact data prerequisites finish,
    so long Tavily searches (A11, A13, A14, A15) overlap completely with the
    core Groq generation chain (A3 -> A4 -> A5/A6/A8/A9 -> A7/A16 -> A10).
    """
    pipeline_start = time.perf_counter()
    job = db.get(GenerationJob, job_id)
    job.status = "running"
    job.started_at = datetime.now(timezone.utc)
    job.completed_at = None
    job.error = None
    job.progress = {}
    db.commit()

    context = AAPContext(course=course_meta)
    all_failed: list[str] = []
    profile_rows: list[dict] = []

    # Phase 3: Check if this course has confirmed Programme Structure facts + Approved Detailed Syllabus.
    # If so, hydrate deterministic sections (parsed_syllabus, parsed_marking_scheme, COs, LOs, PIs,
    # CO-PO, CO-PSO, Annexure) directly and SKIP agents that would invent/regenerate them (A1, A2, A4, A5).
    try:
        course_uuid_pre = uuid.UUID(course_meta.course_id)
        course_pre = db.get(Course, course_uuid_pre)
        pre_snap = course_pre.context_snapshot if (course_pre and isinstance(course_pre.context_snapshot, dict)) else {}
        hydrated_fixed: Optional[dict] = None
        approved_ds_content: Optional[dict] = None
        approved_ds_id = pre_snap.get("approved_detailed_syllabus_id")
        if approved_ds_id:
            try:
                from app.models.detailed_syllabus import DetailedSyllabus
                ds_row = db.get(DetailedSyllabus, uuid.UUID(str(approved_ds_id)))
                if ds_row and ds_row.status == "Approved" and isinstance(ds_row.content, dict):
                    approved_ds_content = ds_row.content
            except Exception as ds_load_err:
                logger.warning("Could not load approved DetailedSyllabus %s: %s", approved_ds_id, ds_load_err)
                approved_ds_content = None

        confirmed_sf_pre = pre_snap.get("confirmed_structure_facts")
        if not (isinstance(confirmed_sf_pre, dict) and confirmed_sf_pre.get("confirmed")) and approved_ds_content:
            emb = approved_ds_content.get("confirmed_structure_facts")
            if isinstance(emb, dict) and emb.get("confirmed"):
                confirmed_sf_pre = emb

        if confirmed_sf_pre and approved_ds_content:
            from app.services.aap_deterministic_hydrator import (
                hydrate_aap_context_deterministically,
                map_item_to_module_and_co,
            )
            from app.schemas.aap_context import (
                CourseOutcome,
                POPSOMapping,
                ParsedMarkingScheme,
                ParsedSyllabus,
            )

            hydrated_fixed = hydrate_aap_context_deterministically(
                confirmed_structure_facts=confirmed_sf_pre,
                approved_ds_content=approved_ds_content,
                faculty_details=pre_snap.get("faculty_details") if isinstance(pre_snap.get("faculty_details"), dict) else {},
                program=course_pre.program if course_pre else None,
                academic_year=course_pre.academic_year if course_pre else None,
                existing_context=pre_snap,
            )

            def _book_list_to_strs(items: Any) -> list[str]:
                out: list[str] = []
                for it in (items or []):
                    if isinstance(it, str) and it.strip():
                        out.append(it.strip())
                    elif isinstance(it, dict):
                        parts = [
                            str(it.get("title") or "").strip(),
                            str(it.get("authors") or it.get("author") or "").strip(),
                            str(it.get("publisher") or "").strip(),
                        ]
                        joined = ", ".join(p for p in parts if p)
                        if joined:
                            out.append(joined)
                return out

            def _cell_to_corr_int(val: Any) -> Optional[int]:
                if isinstance(val, int) and val > 0:
                    return min(3, val)
                s = str(val or "").strip()
                if not s or s in ("-", "NA", "0"):
                    return None
                if "/" in s:
                    try:
                        num, den = s.split("/", 1)
                        n, d = float(num.strip()), float(den.strip())
                        if n <= 0 or d <= 0:
                            return None
                        ratio = n / d
                        if ratio >= 0.15:
                            return 3
                        if ratio >= 0.08:
                            return 2
                        return 1
                    except Exception:
                        return 1
                try:
                    iv = int(float(s))
                    return min(3, max(1, iv)) if iv > 0 else None
                except Exception:
                    return None

            # Seed FIXED context fields with exact AAPContext Pydantic models so every
            # downstream LLM agent receives approved facts & Detailed Syllabus cleanly.
            ps_dict = hydrated_fixed.get("parsed_syllabus") or {}
            raw_units = []
            keywords: list[str] = []
            for m in (hydrated_fixed.get("modules") or []):
                if not isinstance(m, dict):
                    continue
                m_topics = [str(t).strip() for t in (m.get("topics") or []) if str(t).strip()]
                raw_units.append({
                    "module_number": m.get("module_no") or m.get("module_number"),
                    "title": str(m.get("title") or "").strip(),
                    "hours": int(m.get("hours") or 0),
                    "topics": m_topics,
                    "content": str(m.get("content") or "").strip(),
                })
                if m.get("title"):
                    keywords.append(str(m["title"]).strip())
                keywords.extend(m_topics[:4])

            context.parsed_syllabus = ParsedSyllabus(
                raw_units=raw_units,
                textbooks=_book_list_to_strs(ps_dict.get("textbooks")),
                references=_book_list_to_strs(ps_dict.get("references")),
                prerequisites=[str(p).strip() for p in (ps_dict.get("prerequisites") or []) if str(p).strip()],
                keywords=list(dict.fromkeys(keywords))[:30],
            )

            pms_dict = hydrated_fixed.get("parsed_marking_scheme") or {}
            context.parsed_marking_scheme = ParsedMarkingScheme(
                components=list(pms_dict.get("components") or []),
                total_marks=pms_dict.get("total_marks"),
                passing_criteria=str(pms_dict.get("passing_criteria") or "") or None,
            )

            context.course_outcomes = [
                CourseOutcome(
                    co_id=str(c.get("co_id") or f"CO{i+1}").upper(),
                    statement=str(c.get("statement") or ""),
                    blooms_level=str(c.get("blooms_level") or c.get("bloom_level") or "apply").lower()[:16],
                )
                for i, c in enumerate(hydrated_fixed.get("course_outcomes") or [])
                if isinstance(c, dict)
            ]

            context.learning_outcomes = [
                (
                    str(lo.get("formatted") or f"{lo.get('id', '')} {lo.get('text', '')}".strip())
                    if isinstance(lo, dict)
                    else str(lo).strip()
                )
                for lo in (hydrated_fixed.get("learning_outcomes") or [])
                if lo
            ]

            derived_m = hydrated_fixed.get("derived_mappings") or {}
            co_po_src = derived_m.get("co_po_matrix") or derived_m.get("co_po") or {}
            co_pso_src = derived_m.get("co_pso_matrix") or derived_m.get("co_pso") or {}
            context.co_po_mapping = [
                POPSOMapping(
                    co_id=str(co),
                    mappings={
                        str(k): lvl
                        for k, v in (row.items() if isinstance(row, dict) else [])
                        if (lvl := _cell_to_corr_int(v)) is not None
                    },
                )
                for co, row in co_po_src.items()
            ]
            context.co_pso_mapping = [
                POPSOMapping(
                    co_id=str(co),
                    mappings={
                        str(k): lvl
                        for k, v in (row.items() if isinstance(row, dict) else [])
                        if (lvl := _cell_to_corr_int(v)) is not None
                    },
                )
                for co, row in co_pso_src.items()
            ]
    except Exception as setup_err:
        logger.exception("Pipeline setup / hydration failed for job %s: %s", job_id, setup_err)
        job.status = "failed"
        job.error = f"Pipeline setup failed ({type(setup_err).__name__}): {setup_err}"
        job.completed_at = datetime.now(timezone.utc)
        db.commit()
        raise

    # True dependency DAG matching each agent's exact reads from AAPContext
    if hydrated_fixed is not None:
        # Phase 3 DAG: A1, A2, A4, A5 are deterministic copies (NO LLM regeneration of credits/hours/COs/LOs/PIs/matrices!)
        dag_spec = [
            (CourseObjectiveAgent(), []),
            (ResearchPaperAgent(), []),
            (MOOCAgent(), []),
            (GuestSpeakerAgent(), []),
            (CompetitionFinderAgent(), []),
            (IndustryMapperAgent(), []),
            (LessonPlannerAgent(), []),
            (AssessmentPlannerAgent(), []),
            (LabActivityAgent(), []),
            (AssignmentGeneratorAgent(), ["A6_LessonPlanner"]),
            (RubricBuilderAgent(), ["A7_AssignmentGenerator", "A9_LabActivity"]),
            (NBAComplianceAgent(), ["A8_AssessmentPlanner"]),
        ]
        skipped_agents: set[str] = {
            "A1_SyllabusParser",
            "A2_MarkingSchemeParser",
            "A4_COGenerator",
            "A5_COPOMapper",
        }
        completed: set[str] = set(skipped_agents)
        job.progress = {
            name: "skipped (from approved Detailed Syllabus)"
            for name in sorted(skipped_agents)
        }
        db.commit()
    else:
        dag_spec = [
            (SyllabusParserAgent(db), []),
            (MarkingSchemeParserAgent(db), []),
            (CourseObjectiveAgent(), ["A1_SyllabusParser"]),
            (ResearchPaperAgent(), ["A1_SyllabusParser"]),
            (MOOCAgent(), ["A1_SyllabusParser"]),
            (GuestSpeakerAgent(), ["A1_SyllabusParser"]),
            (CompetitionFinderAgent(), ["A1_SyllabusParser"]),
            (COGeneratorAgent(), ["A1_SyllabusParser", "A3_CourseObjective"]),
            (COPOMapperAgent(), ["A4_COGenerator"]),
            (IndustryMapperAgent(), ["A1_SyllabusParser", "A4_COGenerator"]),
            (LessonPlannerAgent(), ["A1_SyllabusParser", "A4_COGenerator"]),
            (AssessmentPlannerAgent(), ["A2_MarkingSchemeParser", "A4_COGenerator"]),
            (LabActivityAgent(), ["A1_SyllabusParser", "A4_COGenerator"]),
            (AssignmentGeneratorAgent(), ["A4_COGenerator", "A6_LessonPlanner"]),
            (RubricBuilderAgent(), ["A7_AssignmentGenerator", "A9_LabActivity"]),
            (NBAComplianceAgent(), ["A4_COGenerator", "A5_COPOMapper", "A8_AssessmentPlanner"]),
        ]
        completed = set()

    agents_by_name = {agent.name: agent for agent, _ in dag_spec}
    deps_by_name = {agent.name: set(deps) for agent, deps in dag_spec}
    pending = set(agents_by_name.keys())
    running_futures: dict = {}
    search_run_id = f"course_{course_meta.course_id}"
    reset_search_run(search_run_id)
    degraded_agents: dict[str, str] = {}
    layer3_audit_entries: list[dict] = []

    def _run_instrumented(agent, ctx_copy):
        reset_agent_metrics()
        t0 = time.perf_counter()
        with search_run_scope(search_run_id):
            try:
                res = agent.run(ctx_copy)
                dur_ms = (time.perf_counter() - t0) * 1000.0
                return res, dur_ms, get_agent_metrics(), None
            except AgentError as err:
                dur_ms = (time.perf_counter() - t0) * 1000.0
                return None, dur_ms, get_agent_metrics(), err
            except Exception as err:
                dur_ms = (time.perf_counter() - t0) * 1000.0
                return None, dur_ms, get_agent_metrics(), AgentError(agent.name, f"{type(err).__name__}: {err}")

    with search_run_scope(search_run_id) as search_sess:
        with ThreadPoolExecutor(max_workers=8) as pool:
            while pending or running_futures:
                # Dispatch every pending agent whose prerequisites have all completed
                ready = [name for name in list(pending) if deps_by_name[name].issubset(completed)]
                if ready and not all_failed:
                    progress_copy = dict(job.progress or {})
                    for name in ready:
                        pending.remove(name)
                        progress_copy[name] = "running"
                        fut = pool.submit(_run_instrumented, agents_by_name[name], context.model_copy(deep=True))
                        running_futures[fut] = name
                    job.current_agent = ready[0]
                    job.progress = progress_copy
                    db.commit()

                if not running_futures:
                    break

                done, _ = wait(list(running_futures.keys()), return_when=FIRST_COMPLETED)
                progress_copy = dict(job.progress or {})
                for fut in done:
                    name = running_futures.pop(fut)
                    result, dur_ms, metrics, err = fut.result()
                    is_layer3 = name in LAYER3_AGENT_FIELDS
                    search_degraded = bool(metrics.get("search_degraded"))
                    search_reason = str(metrics.get("search_reason") or "").strip()
                    search_provider = str(metrics.get("search_provider") or "").strip()

                    status_str = "complete"
                    if err is not None:
                        if is_layer3:
                            err_low = str(err).lower()
                            if any(k in err_low for k in ("quota", "usage limit", "429", "402", "not configured")):
                                search_reason = "Search service quota reached - no results"
                            else:
                                search_reason = f"Search fallback unavailable - {err}"
                            status_str = "degraded"
                        else:
                            status_str = "failed"
                    elif is_layer3 and search_degraded:
                        status_str = "degraded"
                        if not search_reason:
                            field_val = getattr(result, LAYER3_AGENT_FIELDS[name], None) if result is not None else None
                            search_reason = (
                                "Search service quota reached - used fallback sources"
                                if field_val
                                else "Search service quota reached - no results"
                            )

                    row = {
                        "agent": name,
                        "duration_ms": round(dur_ms, 1),
                        "wait_ms": round(metrics["throttle_wait_ms"], 1),
                        "api_ms": round(metrics["api_latency_ms"], 1),
                        "search_ms": round(metrics["search_ms"], 1),
                        "llm_calls": metrics["llm_calls"],
                        "prompt_tokens": metrics["prompt_tokens"],
                        "completion_tokens": metrics["completion_tokens"],
                        "total_tokens": metrics["total_tokens"],
                        "api_retries": metrics["api_retries"],
                        "json_retries": metrics["json_retries"],
                        "json_repairs": metrics["json_repairs"],
                        "status": status_str,
                    }
                    profile_rows.append(row)
                    logger.info(
                        "[AGENT_PROFILE] agent=%s status=%s total=%.1fms wait=%.1fms api=%.1fms search=%.1fms tok=%d(p=%d,c=%d) retries=(api=%d,json=%d) repairs=%d",
                        name, row["status"], dur_ms, metrics["throttle_wait_ms"],
                        metrics["api_latency_ms"], metrics["search_ms"], metrics["total_tokens"],
                        metrics["prompt_tokens"], metrics["completion_tokens"],
                        metrics["api_retries"], metrics["json_retries"], metrics["json_repairs"],
                    )

                    if err is None:
                        updated = result[0] if isinstance(result, tuple) else result
                        for field in updated.model_fields_set:
                            setattr(context, field, getattr(updated, field))
                        completed.add(name)
                        if status_str == "degraded":
                            progress_copy[name] = f"degraded: {search_reason}"
                            degraded_agents[name] = search_reason
                            layer3_audit_entries.append({
                                "section": f"Layer 3 ({name})",
                                "entity": name,
                                "url": "",
                                "status": "degraded",
                                "name_found": "yes" if getattr(context, LAYER3_AGENT_FIELDS[name], None) else "no",
                                "source": search_provider or "fallback",
                                "kept": bool(getattr(context, LAYER3_AGENT_FIELDS[name], None)),
                                "reason": search_reason,
                            })
                        else:
                            progress_copy[name] = "complete"
                        job.current_agent = name
                    elif is_layer3:
                        # Layer 3 failures never abort the pipeline; preserve empty list & continue to Layer 4
                        setattr(context, LAYER3_AGENT_FIELDS[name], [])
                        completed.add(name)
                        progress_copy[name] = f"degraded: {search_reason}"
                        degraded_agents[name] = search_reason
                        layer3_audit_entries.append({
                            "section": f"Layer 3 ({name})",
                            "entity": name,
                            "url": "",
                            "status": "degraded",
                            "name_found": "no",
                            "source": "fallback",
                            "kept": False,
                            "reason": search_reason,
                        })
                        job.current_agent = name
                    else:
                        all_failed.append(name)
                        progress_copy[name] = f"failed: {err}"

                job.progress = progress_copy
                db.commit()

                if all_failed and not running_futures:
                    break

        search_summary = search_sess.summary()

    t_save = time.perf_counter()
    _save_sections(context, uuid.UUID(context.course.course_id), db)
    save_ms = (time.perf_counter() - t_save) * 1000.0

    if all_failed:
        job.status = "failed"
        job.error = f"Agents failed: {', '.join(all_failed)}"
        job.completed_at = datetime.now(timezone.utc)
        db.commit()
        raise OrchestratorError(all_failed)

    t_asm = time.perf_counter()
    job.current_agent = "A17_DocumentAssembler"
    job.progress = {**(job.progress or {}), "A17_DocumentAssembler": "running"}
    db.commit()

    course_uuid = uuid.UUID(context.course.course_id)
    course = db.get(Course, course_uuid)
    prev_snap = course.context_snapshot if isinstance(course.context_snapshot, dict) else {}
    prev_course_sub = prev_snap.get("course") if isinstance(prev_snap.get("course"), dict) else {}
    snapshot = context.model_dump(mode="json")
    # Preserve faculty_name and office_hours entered during upload across pipeline runs
    preserved_faculty = prev_course_sub.get("faculty_name") or prev_snap.get("faculty_name")
    preserved_oh = prev_snap.get("office_hours") if prev_snap.get("office_hours") is not None else prev_course_sub.get("office_hours")
    if preserved_faculty:
        snapshot["faculty_name"] = preserved_faculty
        snapshot.setdefault("course", {})["faculty_name"] = preserved_faculty
    if preserved_oh is not None:
        snapshot["office_hours"] = preserved_oh
        snapshot.setdefault("course", {})["office_hours"] = preserved_oh
    # Preserve faculty-confirmed Programme Structure facts, Approved Detailed Syllabus, and faculty details
    preserved_structure = prev_snap.get("confirmed_structure_facts")
    if isinstance(preserved_structure, dict) and preserved_structure.get("confirmed"):
        snapshot["confirmed_structure_facts"] = preserved_structure
        cf_course = preserved_structure.get("course") or {}
        if cf_course.get("vertical"):
            snapshot.setdefault("course", {})["vertical"] = cf_course.get("vertical")
        if preserved_structure.get("paired_lab_course"):
            snapshot.setdefault("course", {})["paired_lab_course"] = preserved_structure.get("paired_lab_course")
        if preserved_structure.get("assessment"):
            snapshot.setdefault("course", {})["structure_assessment"] = preserved_structure.get("assessment")
    if prev_snap.get("approved_detailed_syllabus_id"):
        snapshot["approved_detailed_syllabus_id"] = prev_snap["approved_detailed_syllabus_id"]
    if isinstance(prev_snap.get("faculty_details"), dict):
        snapshot["faculty_details"] = prev_snap["faculty_details"]

    # If hydrated from Approved Detailed Syllabus + confirmed structure facts, enforce fixed deterministic fields
    # and map generated assignments / practicals strictly by topic overlap to module & CO (never by row index).
    if hydrated_fixed is not None:
        from app.services.aap_deterministic_hydrator import map_item_to_module_and_co
        approved_mods = hydrated_fixed.get("modules") or []
        mod_co_map = (approved_ds_content or {}).get("module_co_map") or {}
        for item in (snapshot.get("assignments") or []):
            if isinstance(item, dict):
                txt = str(item.get("title") or item.get("description") or "")
                m_no, co_id = map_item_to_module_and_co(txt, approved_mods, mod_co_map, preferred_module_no=item.get("module_no"))
                item["module_no"] = m_no
                item["co_id"] = co_id
                item["co_mapped"] = co_id
        for item in (snapshot.get("lab_practicals") or []):
            if isinstance(item, dict):
                txt = f"{item.get('title') or item.get('experiment_name') or item.get('topic') or ''} {item.get('objective') or ''}".strip()
                m_no, co_id = map_item_to_module_and_co(txt, approved_mods, mod_co_map, preferred_module_no=item.get("module_no"))
                item["module_no"] = m_no
                item["co_id"] = co_id
                item["co_mapped"] = co_id
        for fixed_k in (
            "confirmed_structure_facts",
            "approved_detailed_syllabus",
            "derived_mappings",
            "approved_annexure",
            "prerequisites",
            "future_courses",
            "weekly_plan",
            "modules",
            "canonical_modules",
            "course_outcomes",
            "learning_outcomes",
            "total_hours",
            "semester_duration",
            "cluster_mentor",
            "past_results",
            "vrefer_link",
            "teams_link",
            "library_availability",
            "certifications_done",
        ):
            if fixed_k in hydrated_fixed:
                snapshot[fixed_k] = hydrated_fixed[fixed_k]
        snapshot["course"] = {**(snapshot.get("course") or {}), **(hydrated_fixed.get("course") or {})}

    # Record search budget, quota status, and Layer 3 audit entries in snapshot + Sources & Verification
    snapshot["search_status"] = {
        **search_summary,
        "degraded_agents": degraded_agents,
        "has_degraded": bool(degraded_agents),
        "banner": (
            "Search quota reached: some research sections use free sources"
            if (degraded_agents or search_summary.get("quota_exhausted"))
            else ""
        ),
    }
    if layer3_audit_entries:
        existing_audit = list(snapshot.get("verification_audit") or [])
        snapshot["verification_audit"] = existing_audit + layer3_audit_entries
        va_sec = (
            db.query(AAPSection)
            .filter(
                AAPSection.course_id == course_uuid,
                AAPSection.document_type == "aap",
                AAPSection.section_key == "verification_audit",
            )
            .first()
        )
        if va_sec:
            cur_rows = list(va_sec.content) if isinstance(va_sec.content, list) else []
            va_sec.content = cur_rows + layer3_audit_entries
        else:
            db.add(AAPSection(
                id=uuid.uuid4(),
                course_id=course_uuid,
                document_type="aap",
                section_key="verification_audit",
                content=snapshot["verification_audit"],
                status="approved",
                approved=True,
                version=1,
            ))

    course.context_snapshot = snapshot
    job.progress = {**(job.progress or {}), "A17_DocumentAssembler": "complete"}
    job.status = "complete"
    job.current_agent = None
    job.completed_at = datetime.now(timezone.utc)
    db.commit()

    # Warm external verification (Section 4, Section 10.A, Sources & Verification) asynchronously in background
    # so A17_DocumentAssembler completes in ~10s instead of blocking the pipeline UI on live web scraping.
    _net_flag = os.getenv("COURSECRAFT_ALLOW_NETWORK", "").strip().lower()
    _allow_net = (
        False
        if _net_flag in ("0", "false", "no")
        else (True if _net_flag in ("1", "true", "yes") else os.getenv("COURSECRAFT_TESTING") != "1")
    )
    if _allow_net:
        try:
            from app.services.external_verifier_service import warm_verified_context_async
            warm_verified_context_async(str(course_uuid), snapshot)
        except Exception as ver_err:
            logger.warning("Background verification kickoff failed for %s: %s", course_uuid, ver_err)

    asm_ms = (time.perf_counter() - t_asm) * 1000.0
    total_ms = (time.perf_counter() - pipeline_start) * 1000.0

    tot_wait = sum(r["wait_ms"] for r in profile_rows)
    tot_api = sum(r["api_ms"] for r in profile_rows)
    tot_search = sum(r["search_ms"] for r in profile_rows)
    tot_tokens = sum(r["total_tokens"] for r in profile_rows)
    tot_api_ret = sum(r["api_retries"] for r in profile_rows)
    tot_json_ret = sum(r["json_retries"] for r in profile_rows)
    tot_repairs = sum(r["json_repairs"] for r in profile_rows)
    logger.info(
        "[PIPELINE_PROFILE_SUMMARY] course=%s wall=%.1fms asm=%.1fms db_save=%.1fms sum_agent_wait=%.1fms sum_agent_api=%.1fms sum_agent_search=%.1fms total_tokens=%d retries=(api=%d,json=%d) repairs=%d",
        course_meta.course_code, total_ms, asm_ms, save_ms, tot_wait, tot_api, tot_search,
        tot_tokens, tot_api_ret, tot_json_ret, tot_repairs,
    )

    return context, None


# ---------------------------------------------------------------------------
# Single-section regeneration (used by Phase 3's POST /sections/.../regenerate)
# ---------------------------------------------------------------------------

# Maps a section_key (as stored in aap_sections) to the agent(s) that produce
# it. Some agents write more than one section at once (A5 writes both PO and
# PSO mappings, A4 writes both course_outcomes and learning_outcomes) — in
# those cases every affected section_key is re-persisted, not just the one
# the faculty member clicked "regenerate" on, so the pair never drifts out
# of sync with each other.
def _build_section_agent_map(db: Session) -> dict[str, tuple]:
    from app.agents.parser_agents import SyllabusParserAgent
    from app.agents.generation_agents import (
        CourseObjectiveAgent,
        COGeneratorAgent,
        COPOMapperAgent,
        LessonPlannerAgent,
        AssignmentGeneratorAgent,
        AssessmentPlannerAgent,
        LabActivityAgent,
    )
    from app.agents.search_agents import ResearchPaperAgent, IndustryMapperAgent, MOOCAgent
    from app.agents.compliance_agent import NBAComplianceAgent

    return {
        "course_objectives": (CourseObjectiveAgent(), ["course_objectives"]),
        "course_outcomes": (COGeneratorAgent(), ["course_outcomes", "learning_outcomes"]),
        "learning_outcomes": (COGeneratorAgent(), ["course_outcomes", "learning_outcomes"]),
        "co_po_mapping": (COPOMapperAgent(), ["co_po_mapping", "co_pso_mapping"]),
        "co_pso_mapping": (COPOMapperAgent(), ["co_po_mapping", "co_pso_mapping"]),
        "lesson_plan": (LessonPlannerAgent(), ["lesson_plan"]),
        "assignments": (AssignmentGeneratorAgent(), ["assignments"]),
        "assessment_plan": (AssessmentPlannerAgent(), ["assessment_plan"]),
        "lab_practicals": (LabActivityAgent(), ["lab_practicals"]),
        "references": (SyllabusParserAgent(db), ["references"]),
        "research_papers": (ResearchPaperAgent(), ["research_papers"]),
        "industry_map": (IndustryMapperAgent(), ["industry_map"]),
        "mooc_recommendations": (MOOCAgent(), ["mooc_recommendations"]),
        "nba_annexure": (NBAComplianceAgent(), ["nba_annexure"]),
    }


class RegenerationError(Exception):
    pass


def run_single_agent(
    db: Session,
    course_id: uuid.UUID,
    section_key: str,
    instruction: Optional[str] = None,
) -> dict[str, object]:
    """Re-runs just the agent responsible for `section_key`, using the
    course's saved context_snapshot as input (falls back to raising if no
    full generation has ever completed — there's no context to regenerate
    from). Returns {section_key: new_content} for every section the agent
    touched, so the caller can persist each one.
    """
    course = db.get(Course, course_id)
    if not course or not course.context_snapshot:
        raise RegenerationError(
            "No prior generation found for this course — run full AAP generation "
            "at least once before regenerating an individual section."
        )

    context = AAPContext(**course.context_snapshot)

    agent_map = _build_section_agent_map(db)
    if section_key not in agent_map:
        raise RegenerationError(f"No agent mapped for section_key '{section_key}'")

    agent, affected_keys = agent_map[section_key]
    agent.instruction = instruction

    try:
        context = agent.run(context)
    except AgentError as e:
        raise RegenerationError(str(e))

    # Save the updated snapshot so the next regenerate (of this or any other
    # section) builds on the latest state rather than the last full run.
    prev_regen_snap = course.context_snapshot if isinstance(course.context_snapshot, dict) else {}
    new_snap = context.model_dump(mode="json")
    if isinstance(prev_regen_snap.get("confirmed_structure_facts"), dict):
        new_snap["confirmed_structure_facts"] = prev_regen_snap["confirmed_structure_facts"]
    if prev_regen_snap.get("faculty_name"):
        new_snap["faculty_name"] = prev_regen_snap["faculty_name"]
    if prev_regen_snap.get("office_hours") is not None:
        new_snap["office_hours"] = prev_regen_snap["office_hours"]
    course.context_snapshot = new_snap
    db.commit()

    return {key: context.section_content(key) for key in affected_keys}


def retry_layer3_research(
    db: Session,
    course_id: uuid.UUID,
) -> dict[str, Any]:
    """Re-runs ONLY Layer 3 research agents (A11-A15) against the existing course context,
    updating AAP sections, Sources & Verification audit trail, and latest job progress."""
    course = db.get(Course, course_id)
    if not course or not course.context_snapshot:
        raise RegenerationError(
            "No prior AAP generation found for this course — run generation before retrying research."
        )

    reset_global_quota_state()
    run_id = f"retry_{course_id}_{uuid.uuid4().hex[:8]}"
    reset_search_run(run_id)

    snap_payload = dict(course.context_snapshot)
    course_meta_dict = {
        "course_id": str(course.id),
        "course_name": course.course_name,
        "course_code": course.course_code,
        "semester": str(course.semester or ""),
        "credits": course.credits,
        "department": course.department,
        "program": course.program,
        **(snap_payload.get("course") or {}),
    }
    snap_payload["course"] = course_meta_dict
    base_context = AAPContext(**snap_payload)
    layer3_agents = [
        ResearchPaperAgent(),
        IndustryMapperAgent(),
        MOOCAgent(),
        GuestSpeakerAgent(),
        CompetitionFinderAgent(),
    ]

    degraded_agents: dict[str, str] = {}
    layer3_progress: dict[str, str] = {}
    audit_entries: list[dict] = []

    def _run_l3(agent):
        reset_agent_metrics()
        with search_run_scope(run_id):
            try:
                res = agent.run(base_context.model_copy(deep=True))
                return agent.name, res, get_agent_metrics(), None
            except Exception as exc:
                return agent.name, None, get_agent_metrics(), exc

    with search_run_scope(run_id) as search_sess:
        with ThreadPoolExecutor(max_workers=5) as pool:
            for name, res, metrics, err in pool.map(_run_l3, layer3_agents):
                field_name = LAYER3_AGENT_FIELDS[name]
                if err is None and res is not None:
                    val = getattr(res, field_name, [])
                    setattr(base_context, field_name, val)
                    if metrics.get("search_degraded"):
                        reason = str(metrics.get("search_reason") or (
                            "Search service quota reached - used fallback sources"
                            if val
                            else "Search service quota reached - no results"
                        ))
                        layer3_progress[name] = f"degraded: {reason}"
                        degraded_agents[name] = reason
                    else:
                        layer3_progress[name] = "complete"
                    audit_entries.append({
                        "section": f"Layer 3 ({name})",
                        "entity": name,
                        "url": "",
                        "status": "degraded" if metrics.get("search_degraded") else "verified",
                        "name_found": "yes" if val else "no",
                        "source": str(metrics.get("search_provider") or "search"),
                        "kept": bool(val),
                        "reason": layer3_progress[name],
                    })
                else:
                    setattr(base_context, field_name, [])
                    reason = "Search service quota reached - no results"
                    layer3_progress[name] = f"degraded: {reason}"
                    degraded_agents[name] = reason
                    audit_entries.append({
                        "section": f"Layer 3 ({name})",
                        "entity": name,
                        "url": "",
                        "status": "degraded",
                        "name_found": "no",
                        "source": "fallback",
                        "kept": False,
                        "reason": reason,
                    })

        search_summary = search_sess.summary()

    _save_sections(base_context, course.id, db, keys=["research_papers", "industry_map", "mooc_recommendations"])

    snap = dict(course.context_snapshot)
    for fname in LAYER3_AGENT_FIELDS.values():
        snap[fname] = base_context.model_dump(mode="json").get(fname, [])

    snap["search_status"] = {
        **search_summary,
        "degraded_agents": degraded_agents,
        "has_degraded": bool(degraded_agents),
        "banner": (
            "Search quota reached: some research sections use free sources"
            if (degraded_agents or search_summary.get("quota_exhausted"))
            else ""
        ),
    }
    snap["verification_audit"] = [
        r for r in (snap.get("verification_audit") or [])
        if not str((r or {}).get("section") or "").startswith("Layer 3")
    ] + audit_entries
    course.context_snapshot = snap

    va_sec = (
        db.query(AAPSection)
        .filter(
            AAPSection.course_id == course.id,
            AAPSection.document_type == "aap",
            AAPSection.section_key == "verification_audit",
        )
        .first()
    )
    if va_sec:
        existing_rows = [
            r for r in (va_sec.content if isinstance(va_sec.content, list) else [])
            if not str((r or {}).get("section") or "").startswith("Layer 3")
        ]
        va_sec.content = existing_rows + audit_entries

    latest_job = (
        db.query(GenerationJob)
        .filter(GenerationJob.course_id == course.id)
        .order_by(GenerationJob.created_at.desc())
        .first()
    )
    if latest_job:
        latest_job.progress = {**(latest_job.progress or {}), **layer3_progress}

    db.commit()

    return {
        "status": "complete",
        "progress": layer3_progress,
        "degraded_agents": degraded_agents,
        "has_degraded": bool(degraded_agents),
        "search_banner": snap["search_status"]["banner"],
        "search_status": snap["search_status"],
    }
