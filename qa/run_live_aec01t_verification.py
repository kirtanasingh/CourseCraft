"""
Live Verification & Section 4 Evidence Script for AEC01T (Effective Communication, Sem 1).

Runs with LIVE network ON (`allow_network=True`, `allow_llm=True`), prints:
1. Per-row verification log (section, entity, url, status, name_found, source, kept, reason)
2. 4.k University syllabus overlap table (university, course_name, overlap_pct, included, matched_topics, quoted evidence)
3. Generates final AEC01T AAP & Detailed Syllabus DOCX files under qa/e2e_outputs/live_aec01t/
4. Prints every filled Section 2.b/2.c/2.d and Section 4 (4.a-4.p) table from the generated AAP.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
import docx

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

load_dotenv(BACKEND / ".env")
os.environ.setdefault("COURSECRAFT_QA", "1")
if "--live-tavily" in sys.argv:
    os.environ["ALLOW_LIVE_TAVILY"] = "1"

import logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

from app.services.programme_structure_scanner import scan_structure  # noqa: E402
from app.services.aap_deterministic_hydrator import hydrate_aap_context_deterministically  # noqa: E402
from app.services.external_verifier_service import get_or_create_verified_context  # noqa: E402
from app.services.generators.aap_generator import fill_aap_template  # noqa: E402
from app.services.generators.detailed_syllabus_studio_docx import build_studio_detailed_syllabus_docx  # noqa: E402
from app.services.export_service import get_missing_data_report  # noqa: E402


def main() -> None:
    out_dir = ROOT / "qa" / "e2e_outputs" / "live_aec01t"
    out_dir.mkdir(parents=True, exist_ok=True)

    pdf_path = Path(r"C:\Users\Kirtana Singh\Downloads\courseinput\INFT_NEP_R2023_Programme-Structure_1-June-2026.pdf")
    if pdf_path.exists():
        scan_res = scan_structure(pdf_path, "AEC01T")
        sf = {
            "confirmed": True,
            "file_hash": scan_res["file_hash"],
            "course": scan_res["course"],
            "paired_lab_course": scan_res.get("paired_lab_course"),
            "assessment": scan_res.get("assessment"),
            "prerequisites_resolved": scan_res.get("prerequisites_resolved"),
        }
    else:
        sf = {
            "confirmed": True,
            "course": {
                "code": "AEC01T",
                "title": "Effective Communication",
                "vertical": "HSSM_AEC",
                "preferred_semester": 1,
                "theory_hours": 2,
                "credits": 2,
            },
            "paired_lab_course": {"code": "AEC01P", "title": "Effective Communication Lab", "practical_hours": 2, "credits": 1},
            "assessment": {"theory": {"isa": 15, "mse": 20, "ese": 40, "total": 75}, "practical": {"isa": 25, "oral": 25, "total": 50}},
        }

    ds = {
        "header": {
            "course_code": "AEC01T",
            "course_name": "Effective Communication",
            "vertical": "HSSM_AEC",
            "recommended_semester": "1",
            "prerequisites": "None",
            "prerequisite_for": "AEC02 (Technical and Business Writing), AEC03 (Presentation Skills)",
        },
        "preamble": "This ability enhancement course equips first-semester undergraduates with oral, written, interpersonal, and professional communication competencies.",
        "objectives": [
            "Understand communication models, channels, and barriers in professional settings.",
            "Develop active listening, critical reading, and business/technical writing clarity.",
            "Deliver persuasive oral presentations and collaborate effectively in workplace discussions.",
        ],
        "modules": [
            {"module_no": 1, "title": "Fundamentals of Communication", "hours": 6, "topics": ["Communication process", "Barriers to communication", "Verbal and nonverbal communication"]},
            {"module_no": 2, "title": "Listening and Reading Comprehension", "hours": 6, "topics": ["Active listening skills", "Skimming and scanning techniques", "Critical reading and summarizing"]},
            {"module_no": 3, "title": "Technical and Business Writing", "hours": 6, "topics": ["Formal emails and memos", "Technical report writing", "Proposal drafting"]},
            {"module_no": 4, "title": "Presentation and Speaking Skills", "hours": 6, "topics": ["Slide design and visual aids", "Public speaking and voice modulation", "Audience adaptation"]},
            {"module_no": 5, "title": "Workplace and Interview Communication", "hours": 6, "topics": ["Group discussion strategies", "Resume and cover letter writing", "Professional interview skills"]},
        ],
        "course_outcomes": [
            {"co_id": "CO1", "statement": "Explain communication models and diagnose barriers in organizational contexts.", "blooms_level": "understand"},
            {"co_id": "CO2", "statement": "Apply active listening and critical reading strategies to workplace documents.", "blooms_level": "apply"},
            {"co_id": "CO3", "statement": "Create clear business correspondence, technical reports, and proposals.", "blooms_level": "create"},
            {"co_id": "CO4", "statement": "Deliver structured oral presentations and perform professionally in group discussions and interviews.", "blooms_level": "apply"},
        ],
        "learning_outcomes": [
            {"lo_id": "1.1", "module_no": 1, "co_id": "CO1", "statement": "Analyze sender-channel-receiver communication models and barriers."},
            {"lo_id": "2.1", "module_no": 2, "co_id": "CO2", "statement": "Practice active listening and structured reading comprehension."},
            {"lo_id": "3.1", "module_no": 3, "co_id": "CO3", "statement": "Draft professional emails, technical reports, and proposals."},
            {"lo_id": "4.1", "module_no": 4, "co_id": "CO4", "statement": "Prepare visual aids and deliver audience-adapted presentations."},
            {"lo_id": "5.1", "module_no": 5, "co_id": "CO4", "statement": "Construct resumes and participate effectively in group discussions."},
        ],
        "textbooks": [
            "M Ashraf Rizvi, Effective Technical Communication, McGraw Hill, 2nd Ed., 2017",
            "Meenakshi Raman and Sangeeta Sharma, Technical Communication: Principles and Practice, Oxford University Press, 3rd Ed., 2015",
        ],
        "reference_books": [
            "Courtland L. Bovee and John V. Thill, Business Communication Today, Pearson, 14th Ed., 2018",
            "Sanjay Kumar and Pushp Lata, Communication Skills, Oxford University Press, 2nd Ed., 2015",
        ],
        "online_references": [],
    }

    base_ctx = hydrate_aap_context_deterministically(
        confirmed_structure_facts=sf,
        approved_ds_content=ds,
        faculty_details={},
        program="B.Tech in Information Technology",
        academic_year="2026-27",
    )
    verified = get_or_create_verified_context(
        "live_aec01t_run",
        base_ctx,
        force_refresh=True,
        allow_network=True,
        allow_llm=True,
    )

    # Merge verified resources into both Detailed Syllabus and AAP contexts so books remain identical!
    merged_ctx = dict(base_ctx)
    for k, v in verified.items():
        if k not in ("prerequisites", "future_courses") or v:
            merged_ctx[k] = v
    if verified.get("reference_books"):
        merged_ctx["references"] = verified["reference_books"]
    merged_ctx["verified_context"] = verified

    # Sync verified books into ds copy for identical Detailed Syllabus output
    ds_live = dict(ds)
    if verified.get("textbooks"):
        ds_live["textbooks"] = verified["textbooks"]
    if verified.get("reference_books"):
        ds_live["reference_books"] = verified["reference_books"]
    if verified.get("web_links"):
        ds_live["online_references"] = [{"title": w["title"], "url": w["url"]} for w in verified["web_links"][:3]]

    aap_out = out_dir / "AEC01T_1_AAP_live.docx"
    ds_out = out_dir / "AEC01T_3_Detailed_Syllabus_live.docx"
    fill_aap_template(merged_ctx, aap_out)
    build_studio_detailed_syllabus_docx(ds_live, ds_out, sf)

    # Persist structured audit JSON artifacts
    logs = verified.get("audit_trail") or []
    ov_table = verified.get("overlap_audit_table") or []
    sec10a_rows = verified.get("activity_comparisons") or []
    sec10a_logs = verified.get("activity_comparison_logs") or []
    missing_panel = get_missing_data_report(merged_ctx)
    (out_dir / "verification_log.json").write_text(json.dumps(logs, indent=2), encoding="utf-8")
    (out_dir / "overlap_table.json").write_text(json.dumps(ov_table, indent=2), encoding="utf-8")
    (out_dir / "section10a_comparisons.json").write_text(json.dumps(sec10a_rows, indent=2), encoding="utf-8")
    (out_dir / "section10a_evidence_log.json").write_text(json.dumps(sec10a_logs, indent=2), encoding="utf-8")
    (out_dir / "missing_data_panel.json").write_text(json.dumps(missing_panel, indent=2), encoding="utf-8")

    # Render readable verification report
    report_lines = []
    report_lines.append("=== PER-ROW VERIFICATION LOG ===")
    for row in logs:
        report_lines.append(
            f"[{row.get('section', '-')}] kept={row.get('kept')} | status={row.get('status')} | name_found={row.get('name_found')} "
            f"| src={row.get('source')} | entity={row.get('entity')} | url={row.get('url')} | {row.get('reason')}"
        )

    report_lines.append("\n=== 4.k UNIVERSITY OVERLAP TABLE (>50% REQUIRED) ===")
    for ov in ov_table:
        report_lines.append(
            f"Uni={ov.get('university')} | Course={ov.get('course_name')} | Overlap={ov.get('overlap_pct')}% "
            f"({ov.get('matched_count')}/{ov.get('total_topics')}) | Included={ov.get('included')} | URL={ov.get('url')}"
        )
        for ev in (ov.get("evidence") or [])[:5]:
            report_lines.append(f"    topic='{ev.get('topic')}' <- quote=\"{ev.get('quote')}\" [{ev.get('method')}]")

    doc = docx.Document(str(aap_out))
    sec_tables = [
        (26, "2.b Prerequisites"),
        (28, "2.c Future Courses"),
        (30, "2.d Real-Life Scenarios"),
        (36, "4.a Textbooks"),
        (38, "4.b Reference Books"),
        (40, "4.c E-Books"),
        (42, "4.d Research Papers"),
        (44, "4.e Problem Statements"),
        (46, "4.f Companies"),
        (48, "4.g Guest Speakers"),
        (50, "4.h Competitions"),
        (52, "4.i Faculty at Top Schools"),
        (54, "4.j Module Best Resource"),
        (56, "4.k Top University Content (>50%)"),
        (58, "4.l Certifications"),
        (60, "4.m Refresher / Training"),
        (62, "4.n Best Practices"),
        (64, "4.o Web Links"),
        (66, "4.p MOOCs"),
        (82, "10 Uncovering Syllabus Activities (Official Template Table)"),
        (83, "10.A Comparison of Teaching & Learning Activities with Reputed Universities"),
    ]
    report_lines.append("\n=== 10.A EVIDENCE LOG ===")
    for lg in sec10a_logs:
        report_lines.append(
            f"[{lg.get('section', '-')}] kept={lg.get('kept')} | entity={lg.get('entity')} | url={lg.get('url')} | {lg.get('reason')}"
        )

    report_lines.append("\n=== FINAL AEC01T AAP TABLES ===")
    for t_idx, label in sec_tables:
        report_lines.append(f"\n--- Table {t_idx}: {label} ---")
        for r in doc.tables[t_idx].rows:
            report_lines.append(" | ".join(c.text.replace("\n", " / ").strip() for c in r.cells))

    report_text = "\n".join(report_lines)
    (out_dir / "live_report.txt").write_text(report_text, encoding="utf-8")
    print(report_text)


if __name__ == "__main__":
    main()
