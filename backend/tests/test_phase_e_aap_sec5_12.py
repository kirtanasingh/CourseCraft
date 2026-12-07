"""Phase E tests — AAP Sections 5-12 (15-week Lesson Plan, MSE rows, Lab rows, Exact Rubrics,
Weekly Assignments + Analysis, Section 8 Tests, Topic-Matched Practicals, Sections 10-12, Annexure parity).
"""

from __future__ import annotations

from pathlib import Path
import re
from typing import Any, Dict

import docx

from app.services.catalogue_service import get_catalogue
from app.services.generators.aap_generator import fill_aap_template
from app.services.generators.detailed_syllabus_generator import fill_detailed_syllabus_template


def test_phase_e_lesson_plan_2credit_mse_lab_rubrics_and_topic_matched_practicals(tmp_path: Path):
    cat = get_catalogue("B.Tech in Information Technology")
    ctx: Dict[str, Any] = {
        "course": {
            "course_code": "OS301",
            "course_name": "Operating Systems",
            "semester": "6",
            "program": "B.Tech in Information Technology",
            "department": "Information Technology",
            "credits": 2,
            "theory_hours_per_week": 2,
            "faculty_name": "Prof. Meera Deshmukh",
        },
        "semester_duration": {"from_date": "2026-07-13", "to_date": "2026-10-23", "total_weeks": 15},
        "modules": [
            {"module_no": 1, "title": "OS Architecture", "hours": 4, "topics": ["Kernel structures", "System calls"]},
            {"module_no": 2, "title": "CPU Scheduling", "hours": 6, "topics": ["Round Robin", "Priority scheduling", "Threads"]},
            {"module_no": 3, "title": "Synchronization and Deadlocks", "hours": 6, "topics": ["POSIX semaphores", "Banker algorithm"]},
            {"module_no": 4, "title": "Virtual Memory", "hours": 6, "topics": ["Paging", "LRU page replacement", "Thrashing"]},
            {"module_no": 5, "title": "File Systems and Disk I/O", "hours": 4, "topics": ["Inode allocation", "SCAN disk scheduling"]},
            {"module_no": 6, "title": "Security and Protection", "hours": 4, "topics": ["Access control matrix", "Buffer overflow"]},
        ],
        "course_outcomes": [
            {"co_id": "CO1", "statement": "Explain OS kernel architecture and system calls.", "blooms_level": "understand"},
            {"co_id": "CO2", "statement": "Analyze CPU scheduling and multithreading.", "blooms_level": "analyze"},
            {"co_id": "CO3", "statement": "Apply synchronization primitives and Banker algorithm.", "blooms_level": "apply"},
            {"co_id": "CO4", "statement": "Evaluate paging and LRU page replacement algorithms.", "blooms_level": "evaluate"},
            {"co_id": "CO5", "statement": "Analyze inode file systems and SCAN disk scheduling.", "blooms_level": "analyze"},
            {"co_id": "CO6", "statement": "Design access control matrix and security policies.", "blooms_level": "create"},
        ],
        # Intentionally scrambled practical order to PROVE topic-matching (not row-index matching!)
        "practicals": [
            {"title": "Implement LRU page replacement and simulate thrashing"},            # Must match M4 -> CO4!
            {"title": "Simulate access control matrix and buffer overflow defense"},        # Must match M6 -> CO6!
            {"title": "Implement Banker algorithm for deadlock avoidance using semaphores"},# Must match M3 -> CO3!
            {"title": "Compare Round Robin and Priority CPU scheduling algorithms"},        # Must match M2 -> CO2!
            {"title": "Explore Linux kernel system calls and /proc filesystem"},            # Must match M1 -> CO1!
            {"title": "Build SCAN disk scheduling and inode allocation simulator project"}, # Must match M5 -> CO5 + PBL=Yes!
        ],
        "catalogue": cat,
    }

    aap_p = tmp_path / "OS301_PhaseE_AAP.docx"
    ds_p = tmp_path / "OS301_PhaseE_DS.docx"
    fill_aap_template(ctx, aap_p)
    fill_detailed_syllabus_template(ctx, ds_p)

    aap = docx.Document(str(aap_p))
    ds = docx.Document(str(ds_p))

    # 1. Section 5 Lesson Plan (T68 & T69): 15 weeks, 15 x 2-hr theory lectures (=30 hrs), MSE-1 W6 & MSE-2 W11 with NO mod/CO, and ZERO lab/practical rows!
    assert aap.tables[68].rows[1].cells[1].text.strip() == "2026-07-13"
    assert aap.tables[68].rows[1].cells[2].text.strip() == "2026-10-23"
    assert aap.tables[68].rows[1].cells[3].text.strip() == "15"

    t69_rows = [[c.text.strip() for c in r.cells] for r in aap.tables[69].rows[2:]]
    lec_rows = [r for r in t69_rows if not r[1].startswith("MSE-") and re.match(r"^\d", r[1])]
    lab_rows = [r for r in t69_rows if "lab" in r[1].lower() or r[3].lower().startswith(("lab", "practical"))]
    mse_rows = [r for r in t69_rows if r[1].startswith("MSE-")]

    assert len(lec_rows) == 15, f"2-credit 30h course should have 15 x 2-hr lecture rows, got {len(lec_rows)}"
    assert len(lab_rows) == 0, f"Table 5 Lesson Plan must contain theory lectures only, found lab rows: {lab_rows}"
    assert len(mse_rows) == 2
    assert all("(2 hrs)" in r[1] for r in lec_rows), f"Expected 2 theory hrs/week in lec col: {[r[1] for r in lec_rows]}"
    # MSE rows must have NO module, NO CO, NO Bloom, NO LMS, NO Reference
    for mr in mse_rows:
        assert mr[2] == "" and mr[5] == "" and mr[6] == "" and mr[7] == "" and mr[8] == "", f"MSE row has non-blank fields: {mr}"
    # No invented chapter/page numbers when syllabus has no chapters
    for lr in lec_rows:
        assert lr[8] == "T1", f"Invented chapter/page in reading col: {lr[8]}"
        assert lr[7] == "--"

    # 2. Section 7 Assignments (T75 & T76): weekly spaced real calendar dates + exact 1-to-1 sync
    assert len(aap.tables[75].rows) - 1 == 12
    assert len(aap.tables[76].rows) - 2 == 12
    assert "13 Jul 2026" in aap.tables[75].rows[1].cells[4].text
    assert "20 Jul 2026" in aap.tables[75].rows[1].cells[5].text

    # 3. Section 8 Tests (T78): synced with Lesson Plan MSE weeks (W6, W11) & dated Pop Quiz / Crossword
    assert "Week 6" in aap.tables[78].rows[1].cells[1].text
    assert "Week 11" in aap.tables[78].rows[2].cells[1].text
    assert "Week 4" in aap.tables[78].rows[3].cells[1].text
    assert "Week 9" in aap.tables[78].rows[4].cells[1].text

    # 4. Section 9 Practicals (T80): TOPIC MATCHING verified against scrambled input + ALL PBL ("Yes")!
    t80_rows = [[c.text.strip() for c in r.cells] for r in aap.tables[80].rows[2:]]
    assert len(t80_rows) == 6
    mod_co_pairs = [(r[1], r[6]) for r in t80_rows]
    assert mod_co_pairs == [
        ("4", "CO4"),  # LRU page replacement -> Module 4
        ("6", "CO6"),  # Access control matrix -> Module 6
        ("3", "CO3"),  # Banker algorithm -> Module 3
        ("2", "CO2"),  # Round Robin CPU scheduling -> Module 2
        ("1", "CO1"),  # Kernel system calls -> Module 1
        ("5", "CO5"),  # SCAN disk scheduling + inode -> Module 5
    ], f"Topic matching failed: {mod_co_pairs}"
    assert all(r[3] == "Yes" for r in t80_rows), f"All Table 9 practicals must be PBL='Yes': {t80_rows}"
    assert all(any(k in r[2].lower() for k in ("problem", "solve", "challenge")) for r in t80_rows)
    assert all(r[4] in ("Yes", "No") for r in t80_rows)

    # 5. Sections 10-12: T82 ticked activities from plan (distinct rows, no vMerge overwrite); V-refer = "--"
    assert len(aap.tables[82].rows) >= 4
    t82_types = [r.cells[1].text.strip() for r in aap.tables[82].rows[1:]]
    assert all("✔" in t for t in t82_types)
    assert len(set(t82_types)) == len(t82_types), f"Duplicate vMerge cells in T82: {t82_types}"
    vrefer_tables = [t for t in aap.tables if t.rows and len(t.rows[0].cells) >= 5 and "Uploaded on V-refer" in t.rows[0].cells[3].text]
    assert len(vrefer_tables) == 2
    assert vrefer_tables[0].rows[1].cells[4].text.strip() == "--"
    assert vrefer_tables[1].rows[1].cells[4].text.strip() == "--"

    # 6. Annexure identical to Detailed Syllabus; zero mapping-rule text
    aap_ann = [[c.text.strip() for c in r.cells] for r in aap.tables[-1].rows]
    ds_ann = [[c.text.strip() for c in r.cells] for r in ds.tables[8].rows]
    assert aap_ann == ds_ann
    assert "assumed hours-based" not in " ".join(c for r in aap_ann for c in r).lower()


def test_table5_3credit_45h_theory_only_and_table9_pbl_exclusive(tmp_path: Path):
    """Verifies 3-theory-hour distribution (45 hrs across 15 weeks), zero labs in T69, and 100% PBL in T80."""
    from app.services.aap_deterministic_hydrator import hydrate_aap_context_deterministically

    sf = {
        "confirmed": True,
        "course": {"code": "PEIT41T", "title": "Natural Language Processing", "credits": 3, "theory_hours": 3, "tutorial_hours": 0, "practical_hours": 0, "preferred_semester": 6},
        "paired_lab_course": {"code": "PEIT41P", "title": "NLP Lab", "credits": 1, "practical_hours": 2},
        "assessment": {"theory": {"isa": 20, "mse": 30, "ese": 50, "total": 100}, "practical": {"isa": 25, "ese": 25, "total": 50}},
    }
    ds = {
        "modules": [
            {"module_no": 1, "title": "Morphology & Language Modeling", "hours": 9, "topics": ["Morphology", "N-gram Models", "Smoothing"]},
            {"module_no": 2, "title": "Word Embeddings", "hours": 9, "topics": ["Word2Vec", "GloVe", "TF-IDF"]},
            {"module_no": 3, "title": "Syntactic Parsing", "hours": 9, "topics": ["HMM Tagging", "PCFG Parsing", "Dependency Parsing"]},
            {"module_no": 4, "title": "Transformers & Attention", "hours": 9, "topics": ["Seq2Seq", "Self-Attention", "BERT"]},
            {"module_no": 5, "title": "NLP Applications", "hours": 9, "topics": ["Sentiment Analysis", "Summarization", "Machine Translation"]},
        ],
        "course_outcomes": [{"co_id": f"CO{i}", "statement": f"Apply NLP module {i}", "blooms_level": "Apply"} for i in range(1, 6)],
        "practicals": [
            {"title": "Tokenization and Stemming", "pbl": "No"},
            {"title": "Word2Vec Classifier"},
            {"title": "Dependency Parser"},
        ],
    }
    ctx = hydrate_aap_context_deterministically(
        confirmed_structure_facts=sf,
        approved_ds_content=ds,
        faculty_details={"faculty_names": "Prof. A. Rao"},
        program="B.Tech in Information Technology",
        academic_year="2026-27",
    )
    out = tmp_path / "PEIT41T_45h_AAP.docx"
    fill_aap_template(ctx, out)
    aap = docx.Document(str(out))

    t69_rows = [[c.text.strip() for c in r.cells] for r in aap.tables[69].rows[2:]]
    lec_rows = [r for r in t69_rows if not r[1].startswith("MSE-")]
    assert len(lec_rows) == 15
    assert lec_rows[0][1] == "1-3 (3 hrs)"
    assert lec_rows[-1][1] == "43-45 (3 hrs)"
    for lr in lec_rows:
        assert "(3 hrs)" in lr[1]
        assert "lab" not in lr[1].lower() and "lab" not in lr[3].lower() and "lab manual" not in lr[8].lower()
        assert "practical" not in lr[3].lower()

    t80_rows = [[c.text.strip() for c in r.cells] for r in aap.tables[80].rows[2:]]
    assert len(t80_rows) == 3
    for row in t80_rows:
        assert row[3] == "Yes", f"Expected PBL='Yes' even when input said No: {row}"
        assert any(k in row[2].lower() for k in ("problem", "solve", "challenge"))
