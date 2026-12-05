"""
Regression tests for PEIT29T Review Hub completeness fixes:
- 2a: Parser scrubs header/footer lines from last module & synthesizes missing module topics ('generated - review')
- 2b: Handbook syllabus_table + Detailed Module Syllabus hydrated from DS with exact proportions (hours/total_hours),
      total=theory_hrs*15=30, and 6-8 'suggested' practicals when syllabus has none
- 2c: Verification failure / empty / skipped writes visible audit reason into verification_audit (never bare [])
- 2d: '--' and 'Faculty to enter...' map to faculty_only_warnings, NOT na_warnings
- 2e: Sem 5 PEIT29T prerequisite & future course resolution from programme structure + DS
"""

from __future__ import annotations

import uuid
from unittest.mock import patch

from app.core.database import SessionLocal
from app.models.aap_section import AAPSection
from app.models.course import Course
from app.models.user import User
from app.services.aap_deterministic_hydrator import (
    hydrate_aap_context_deterministically,
    resolve_prereq_and_future_rows,
)
from app.services.detailed_syllabus_parser import parse_syllabus_input
from app.services.document_prefill_service import (
    clean_leak_text,
    compute_section_diagnostics,
    prefill_all_documents_batch,
    prefill_detailed_syllabus_sections,
    prefill_handbook_sections,
)
from app.services.external_verifier_service import get_or_create_verified_context


PEIT29T_SYLLABUS_TEXT = """Course Code: PEIT29T | Theory | 2 Credits
Source: VIT official Third Year B.Tech Information Technology syllabus (R-2023), Detailed Syllabus, PEIT29T.

Module 1: Introduction to Probability & Graph Theory (4 hours)
Module 2: Bayesian Network Model and Inference (4 hours)
Module 3: Markov Network Model and Inference (4 hours)
Module 4: Hidden Markov Model and Inference (4 hours)
Module 5: Learning and Taking Actions and Decisions (4 hours)
Module 6: Applications (10 hours)
Course Code: PEIT29T | Theory | 2 Credits Source: VIT official Third Year B.Tech Information Technology syllabus (R-2023), Detailed Syllabus, PEIT29T.
"""


def test_2a_peit29t_parser_scrubs_header_and_generates_topics():
    parsed = parse_syllabus_input(
        raw_text=PEIT29T_SYLLABUS_TEXT,
        course_name="Probabilistic Graphical Model",
        course_code="PEIT29T",
        allow_llm=False,
    )
    mods = parsed["modules"]
    assert len(mods) == 6
    assert sum(int(m["hours"]) for m in mods) == 30

    for m in mods:
        assert m["topics"], f"Module {m['module_no']} should have generated topics"
        assert m["content"] and m["content"].upper() != "NA"
        assert m["topics_status"] == "generated - review"
        joined = (m["content"] + " " + " ".join(m["topics"])).lower()
        assert "course code:" not in joined
        assert "source: vit" not in joined


def test_2b_handbook_proportions_detailed_table_practicals_and_clean_leak():
    # Domain terms for Probabilistic Graphical Model must NOT be replaced with NA
    assert "Markov random fields" in clean_leak_text(
        "Bayesian networks and Markov random fields and Factor graphs",
        "Probabilistic Graphical Model",
        "PEIT29T",
    )

    sf = {
        "confirmed": True,
        "file_hash": "3a96c7d637313ccfb767bdc5dea70f338fcbe11496b8e776883a176fa3564376",
        "course": {
            "code": "PEIT29T",
            "title": "Probabilistic Graphical Model",
            "credits": 2,
            "vertical": "PC_PEC",
            "theory_hours": 2,
            "practical_hours": 0,
            "preferred_semester": 5,
        },
        "paired_lab_course": {
            "code": "PEIT29P",
            "title": "Probabilistic Graphical Model Lab",
            "credits": 1,
            "vertical": "PC_PEC",
            "practical_hours": 2,
            "preferred_semester": 7,
        },
        "assessment": {
            "theory": {"isa": 15, "mse": 20, "ese": 40, "total": 75},
            "practical": {"isa": 25, "ese": 25, "total": 50},
        },
    }
    # Deliberately polluted Module 6 + empty Modules 1-5 + empty practicals
    dirty_ds = {
        "header": {"course_code": "PEIT29T", "course_name": "Probabilistic Graphical Model", "recommended_semester": "5", "vertical": "PC_PEC"},
        "modules": [
            {"module_no": 1, "title": "Introduction to Probability & Graph Theory", "hours": 4, "content": "", "topics": []},
            {"module_no": 2, "title": "Bayesian Network Model and Inference", "hours": 4, "content": "", "topics": []},
            {"module_no": 3, "title": "Markov Network Model and Inference", "hours": 4, "content": "", "topics": []},
            {"module_no": 4, "title": "Hidden Markov Model and Inference", "hours": 4, "content": "", "topics": []},
            {"module_no": 5, "title": "Learning and Taking Actions and Decisions", "hours": 4, "content": "", "topics": []},
            {
                "module_no": 6,
                "title": "Applications",
                "hours": 10,
                "content": "Course Code: PEIT29T | Theory | 2 Credits Source: VIT official Third Year B.Tech Information Technology syllabus (R-2023), Detailed Syllabus, PEIT29T.",
                "topics": ["Course Code: PEIT29T | Theory | 2 Credits Source: VIT official Third Year B.Tech Information Technology syllabus (R-2023)"],
            },
        ],
        "course_outcomes": [
            {"co_id": f"CO{i}", "statement": f"Outcome {i}", "blooms_level": "Applying"} for i in range(1, 7)
        ],
        "learning_outcomes": [],
        "practicals": [],
    }

    ctx = hydrate_aap_context_deterministically(
        confirmed_structure_facts=sf,
        approved_ds_content=dirty_ds,
        program="B.Tech in Information Technology",
    )
    assert ctx["total_hours"] == 30
    assert len(ctx["practicals"]) >= 6
    assert all(p.get("status") == "suggested" for p in ctx["practicals"])

    dummy_course = Course(
        id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        course_name="Probabilistic Graphical Model",
        course_code="PEIT29T",
        semester="5",
        program="B.Tech in Information Technology",
    )
    hb = prefill_handbook_sections(dummy_course, ctx)
    st = hb["syllabus_table"]
    assert len(st) == 6
    for row in st:
        assert row["content"] != "NA"
        assert "course code:" not in row["content"].lower()
    assert st[0]["proportion"].startswith("13% (4 hours")
    assert st[5]["proportion"].startswith("33% (10 hours")

    ds_secs = prefill_detailed_syllabus_sections(dummy_course, ctx)
    assert sum(r["no_of_hours"] for r in ds_secs["detailed_syllabus_table"]) == 30
    assert all(r["content"] != "NA" and "course code:" not in r["content"].lower() for r in ds_secs["detailed_syllabus_table"])
    assert len(ds_secs["practicals"]) >= 6
    assert all(r["topic"] for r in ds_secs["practicals"])


def test_2c_verification_failure_writes_visible_reason_and_2d_diagnostics():
    # "--" & "Faculty to enter..." go to faculty_only_warnings, NOT na_warnings
    diag = compute_section_diagnostics({
        "course_name": "Probabilistic Graphical Model",
        "vrefer_link": "--",
        "teams_link": "--",
        "prerequisites": "Faculty to enter: Prerequisite",
        "real_empty": "NA",
    })
    assert len(diag["faculty_only_warnings"]) >= 2
    assert len(diag["na_warnings"]) == 1
    assert "real_empty" in diag["na_warnings"][0]

    # When verifier has network failure / exceptions, explicit audit rows with reason are produced (not [])
    ctx = {
        "course": {"course_name": "Probabilistic Graphical Model", "course_code": "PEIT29T"},
        "modules": [{"module_no": 1, "title": "Intro", "topics": ["Probability"]}],
        "textbooks": [],
    }
    with patch("app.services.external_verifier_service.fetch_and_verify_papers_strict", side_effect=TimeoutError("upstream timeout")):
        with patch("app.services.external_verifier_service.discover_and_verify_section4_entities", side_effect=RuntimeError("blocked")):
            with patch("app.services.external_verifier_service.discover_and_verify_section10_comparisons", side_effect=RuntimeError("no candidates")):
                ver = get_or_create_verified_context(
                    f"test_fail_{uuid.uuid4().hex[:6]}",
                    ctx,
                    force_refresh=True,
                    allow_network=True,
                    allow_llm=False,
                )
    assert ver["audit_trail"]
    reasons = " ".join(str(x.get("reason") or "") for x in ver["audit_trail"]).lower()
    assert "timeout" in reasons or "blocked" in reasons or "no candidates" in reasons


def test_2e_peit29t_prerequisites_and_future_courses():
    sf = {
        "confirmed": True,
        "file_hash": "3a96c7d637313ccfb767bdc5dea70f338fcbe11496b8e776883a176fa3564376",
        "course": {
            "code": "PEIT29T",
            "title": "Probabilistic Graphical Model",
            "vertical": "PC_PEC",
            "preferred_semester": 5,
        },
        "paired_lab_course": {
            "code": "PEIT29P",
            "title": "Probabilistic Graphical Model Lab",
            "vertical": "PC_PEC",
            "preferred_semester": 7,
        },
        "prerequisites_resolved": {"prerequisites": [], "prerequisite_for": []},
    }
    ds = {
        "header": {"course_code": "PEIT29T", "course_name": "Probabilistic Graphical Model", "recommended_semester": "5", "vertical": "PC_PEC"},
        "modules": [
            {"module_no": 1, "title": "Introduction to Probability & Graph Theory", "topics": ["Random variables", "Bayes theorem", "Graph theory"]},
            {"module_no": 2, "title": "Bayesian Network Model and Inference", "topics": ["Variable elimination", "D-separation"]},
        ],
    }
    prereqs, futures = resolve_prereq_and_future_rows(sf, ds)
    prereq_codes = {r["code"] for r in prereqs}
    future_codes = {r["code"] for r in futures}
    assert prereqs, "PEIT29T prerequisites must not be empty"
    assert prereq_codes & {"PCIT15T", "PCIT01T", "BSC07", "VSEC03"}
    assert "PEIT29P" in future_codes
    assert future_codes & {"PEIT37T", "PEIT41T", "PEIT38T", "PEIT25T", "PEIT26T"}
