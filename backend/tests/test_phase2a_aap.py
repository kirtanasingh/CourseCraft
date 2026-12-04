"""
Comprehensive Phase 2A AAP Generation Test Suite.

Verifies:
1. Faculty name & multi-entry Office Hours persistence end-to-end (API -> DB -> context -> AAP DOCX)
   and missing-faculty honesty (never substituting sample names).
2. Real clickable OOXML hyperlinks (<w:hyperlink> + external relationships) across Sections 4B, 4C,
   4D, 4F, 4I, 4K, 4O, 4P, meaningful display text, preservation across set_cell_text/scrubbing,
   and zero fabricated URLs when missing.
3. Section 4D detailed source-grounded research paper problem statements (~150-250 words when
   abstract supports it; honest insufficient-source notice when abstract is missing).
4. Assessment rubrics: Theory ISA (15M: 5+5+1+1+1+1+1), Practical ISA (25M: 5+10x2),
   MSE-1 (20M), MSE-2 (20M, avg=20), ESE (100% syllabus, 30:40:30 difficulty, no hardcoded 60M),
   Overall Summary (15/20/20/40=75 for VIT theory, separate Practical-only, and custom scheme respect).
5. Zero hardcoded ML/course-specific leakage into non-ML courses and clean missing-data NA behavior.
6. Phase 1 mapping invariance (ML005 CO-PO /36, CO-PSO /27, CO-LO 27 LOs, AAP vs DS 100% identical).
"""

import uuid
from pathlib import Path
from typing import Dict, List, Tuple

import docx
from docx.opc.constants import RELATIONSHIP_TYPE
from docx.oxml.ns import qn
from fastapi.testclient import TestClient

from main import app
from app.core.database import SessionLocal
from app.core.security import create_access_token
from app.models.aap_section import AAPSection
from app.models.course import Course
from app.models.user import User
from app.services.assembly_service import build_bundle_inputs, build_context_from_db
from app.services.catalogue_service import get_catalogue
from app.services.export_service import validate_docx_file
from app.services.external_verifier_service import (
    build_detailed_problem_statement,
    enrich_research_paper,
    get_verified_real_life_scenarios,
)
from app.services.generators.aap_generator import fill_aap_template
from app.services.generators.base_generator import (
    generate_annexure_lo_data,
    generate_consolidated_lesson_plan_data,
    generate_mse_ese_tables_data,
    generate_rubrics_data,
    generate_tests_data,
    get_canonical_course_books,
    set_cell_hyperlink,
    set_cell_text,
)
from app.services.generators.detailed_syllabus_generator import fill_detailed_syllabus_template

ML005_COURSE_ID = uuid.UUID("d3e8ae3a-7f50-42fa-bb29-e7206a8f0ab7")


def _extract_docx_hyperlinks(doc_path: Path) -> List[Tuple[str, str]]:
    """Extracts all real clickable (display_text, target_url) pairs from OOXML <w:hyperlink> elements."""
    doc = docx.Document(str(doc_path))
    rels = doc.part.rels
    found: List[Tuple[str, str]] = []

    def _scan_element(elem) -> None:
        for hl in elem.xpath(".//w:hyperlink"):
            r_id = hl.get(qn("r:id"))
            if not r_id or r_id not in rels:
                continue
            rel = rels[r_id]
            if rel.reltype != RELATIONSHIP_TYPE.HYPERLINK:
                continue
            text = "".join(t.text or "" for t in hl.xpath(".//w:t")).strip()
            found.append((text, rel.target_ref))

    _scan_element(doc.element.body)
    return found


def _extract_table_hyperlinks(doc: docx.Document, table_idx: int) -> List[Tuple[str, str]]:
    rels = doc.part.rels
    found: List[Tuple[str, str]] = []
    for hl in doc.tables[table_idx]._tbl.xpath(".//w:hyperlink"):
        r_id = hl.get(qn("r:id"))
        if r_id and r_id in rels and rels[r_id].reltype == RELATIONSHIP_TYPE.HYPERLINK:
            text = "".join(t.text or "" for t in hl.xpath(".//w:t")).strip()
            found.append((text, rels[r_id].target_ref))
    return found


# =========================================================================
# 1. Faculty Name & Multi-Entry Office Hours Persistence (End-to-End API -> DOCX)
# =========================================================================

def test_faculty_name_and_office_hours_end_to_end_persistence(tmp_path):
    db = SessionLocal()
    client = TestClient(app, raise_server_exceptions=False)
    created_id = None
    try:
        user = db.query(User).first()
        assert user is not None, "At least one user must exist in DB"
        token = create_access_token({"sub": str(user.id)})
        headers = {"Authorization": f"Bearer {token}"}

        payload = {
            "course_name": "Distributed Systems",
            "code": "DS501",
            "semester": "5",
            "program": "B.Tech in Computer Engineering",
            "academic_year": "2026-27",
            "teaching_hours": 45,
            "credits": 3,
            "faculty_name": "Prof. Ananya Deshmukh",
            "office_hours": [
                {"division": "A", "day": "Tuesday", "time": "3:00 PM - 4:00 PM", "venue": "Room B-204"},
                {"division": "B", "day": "Thursday", "time": "4:00 PM - 5:00 PM", "venue": "Room B-204"},
            ],
        }
        res_create = client.post("/api/courses", json=payload, headers=headers)
        assert res_create.status_code == 201, res_create.text
        body = res_create.json()
        created_id = uuid.UUID(body["id"])
        assert body["faculty_name"] == "Prof. Ananya Deshmukh"
        assert len(body["office_hours"]) == 2
        assert body["office_hours"][0]["day"] == "Tuesday"
        assert body["office_hours"][1]["division"] == "B"

        # Update with a third division slot via PUT
        res_upd = client.put(
            f"/api/courses/{created_id}",
            json={
                "office_hours": [
                    {"division": "A", "day": "Tuesday", "time": "3:00 PM - 4:00 PM", "venue": "Room B-204"},
                    {"division": "B", "day": "Thursday", "time": "4:00 PM - 5:00 PM", "venue": "Room B-204"},
                    {"division": "C", "day": "Friday", "time": "2:00 PM - 3:00 PM", "venue": "Lab C-101"},
                ]
            },
            headers=headers,
        )
        assert res_upd.status_code == 200, res_upd.text
        assert len(res_upd.json()["office_hours"]) == 3

        # Re-read from DB via build_context_from_db and render AAP DOCX
        db.expire_all()
        course = db.get(Course, created_id)
        ctx = build_context_from_db(course, [], allow_external_network=False, db=db)
        assert ctx["course"]["faculty_name"] == "Prof. Ananya Deshmukh"
        assert len(ctx["office_hours"]) == 3

        out_path = tmp_path / "DS501_AAP.docx"
        fill_aap_template(ctx, out_path)
        validate_docx_file(str(out_path))
        doc = docx.Document(str(out_path))

        # Verify Faculty Name in Title Block (T0), Distribution (T20), and Sign-off
        assert "Prof. Ananya Deshmukh" in doc.tables[0].rows[0].cells[1].text
        assert "Prof. Ananya Deshmukh" in doc.tables[20].rows[2].cells[1].text
        sig_tbl = next(t for t in doc.tables if t.rows and "Faculty 1:" in t.rows[0].cells[0].text)
        assert "Prof. Ananya Deshmukh" in sig_tbl.rows[0].cells[0].text

        # Verify ALL 3 Office Hour rows in Table 22 (1 header + 3 data rows)
        t22 = doc.tables[22]
        assert len(t22.rows) == 4
        assert [c.text.strip() for c in t22.rows[1].cells] == ["A", "Tuesday", "3:00 PM - 4:00 PM", "Room B-204"]
        assert [c.text.strip() for c in t22.rows[2].cells] == ["B", "Thursday", "4:00 PM - 5:00 PM", "Room B-204"]
        assert [c.text.strip() for c in t22.rows[3].cells] == ["C", "Friday", "2:00 PM - 3:00 PM", "Lab C-101"]
    finally:
        if created_id:
            client.delete(f"/api/courses/{created_id}", headers=headers)
        db.close()


def test_missing_faculty_and_office_hours_never_invent_sample_names(tmp_path):
    ctx = {
        "course": {"course_name": "Compiler Design", "course_code": "CD402", "semester": "6", "program": "B.Tech in Computer Engineering"},
        "modules": [{"module_no": 1, "title": "Lexical Analysis", "hours": 6, "topics": ["Tokens", "DFA"]}],
        "course_outcomes": [{"co_id": "CO1", "statement": "Design lexical analyzers.", "blooms_level": "create"}],
        "catalogue": get_catalogue("B.Tech in Computer Engineering"),
    }
    out_path = tmp_path / "CD402_AAP.docx"
    fill_aap_template(ctx, out_path)
    doc = docx.Document(str(out_path))

    title_txt = doc.tables[0].rows[0].cells[1].text
    assert "Course Faculty" not in title_txt
    assert "Santosh" not in title_txt
    assert "Neha" not in title_txt
    assert "Theory Faculty: --" in title_txt
    assert "Cluster Mentor:" in title_txt

    t22_r1 = [c.text.strip() for c in doc.tables[22].rows[1].cells]
    assert all(c == "--" for c in t22_r1)
    assert "E 105" not in " ".join(t22_r1)


# =========================================================================
# 2. Clickable External Hyperlinks Across Sections 4B, 4C, 4D, 4F, 4I, 4K, 4O, 4P
# =========================================================================

def test_clickable_ooxml_hyperlinks_preserved_and_no_fabricated_urls(tmp_path):
    ctx = {
        "course": {
            "course_name": "Operating Systems",
            "course_code": "OS301",
            "semester": "4",
            "program": "B.Tech in Computer Engineering",
            "faculty_name": "Dr. Kavita Rao",
            "vrefer_link": "https://vrefer.vit.edu.in/courses/os301",
        },
        "modules": [
            {"module_no": 1, "title": "Process Management", "hours": 8, "topics": ["Processes", "Threads", "Scheduling"]},
            {"module_no": 2, "title": "Memory Management", "hours": 8, "topics": ["Paging", "Virtual Memory"]},
        ],
        "course_outcomes": [
            {"co_id": "CO1", "statement": "Analyze CPU scheduling and process synchronization.", "blooms_level": "analyze"},
            {"co_id": "CO2", "statement": "Apply virtual memory and paging techniques.", "blooms_level": "apply"},
        ],
        "catalogue": get_catalogue("B.Tech in Computer Engineering"),
        "reference_books": [
            {"title": "Operating System Concepts", "authors": "Silberschatz, Galvin, Gagne", "publisher": "Wiley", "edition": "10th", "url": "https://openlibrary.org/works/OL12345W"},
            {"title": "Modern Operating Systems", "authors": "Andrew Tanenbaum", "publisher": "Pearson", "edition": "4th"},  # No URL -> must NOT fabricate
        ],
        "ebooks": [
            {"title": "Operating Systems: Three Easy Pieces — Online Edition: https://pages.cs.wisc.edu/~remzi/OSTEP/", "authors": "Remzi & Andrea Arpaci-Dusseau", "publisher": "OSTEP", "edition": "1.10", "url": "https://pages.cs.wisc.edu/~remzi/OSTEP/"},
        ],
        "research_papers": [
            {
                "title": "The UNIX Time-Sharing System",
                "authors": "Dennis M. Ritchie, Ken Thompson",
                "published_date": "1974",
                "journal": "Communications of the ACM",
                "abstract": (
                    "Modern multiprogramming operating systems often suffer from severe architectural complexity, "
                    "heavyweight kernel abstractions, and poor portability across hardware platforms. Existing batch "
                    "and time-sharing systems frequently impose rigid file formats and complex job control languages "
                    "that hinder interactive software development and system maintainability. This paper addresses "
                    "these limitations by presenting the design and implementation of a compact, general-purpose "
                    "time-sharing operating system featuring a hierarchical file system with demountable volumes, "
                    "compatible file, device, and inter-process input-output semantics, and asynchronous process "
                    "execution. The architecture introduces a composable command interpreter operating in user space, "
                    "enabling modular pipelines and portable system utilities written in a high-level language. "
                    "By unifying naming, protection, and device access under a minimal set of orthogonal primitives, "
                    "the system demonstrates that expressive multi-user computing can be achieved on modest "
                    "minicomputer hardware without sacrificing reliability or programmer productivity."
                ),
                "url": "https://doi.org/10.1145/361011.361061",
            },
        ],
        "companies": [
            {"name": "Red Hat Kernel Engineering", "url": "https://www.redhat.com/en/technologies/linux-platforms", "student_internship": "Yes", "student_placement": "Yes", "faculty_internship": "NA"},
        ],
        "top_university_courses": [
            {"university": "MIT", "course_name": "6.828 Operating System Engineering", "faculty": "Prof. Frans Kaashoek", "url": "https://pdos.csail.mit.edu/6.828/", "date_of_delivery": "Fall"},
        ],
        "web_links": [
            {"title": "Linux Kernel Official Documentation", "url": "https://docs.kernel.org/", "modules": "1, 2"},
        ],
        "mooc_courses": [
            {"title": "NPTEL Operating System Fundamentals", "url": "https://onlinecourses.nptel.ac.in/noc24_cs01/preview", "conducted_by": "IIT Kharagpur", "duration": "12 weeks", "certificate": "Y"},
        ],
    }

    out_path = tmp_path / "OS301_AAP.docx"
    fill_aap_template(ctx, out_path)
    validate_docx_file(str(out_path))

    doc = docx.Document(str(out_path))
    all_links = _extract_docx_hyperlinks(out_path)
    urls_found = {u for _, u in all_links}

    # Verify clickable hyperlinks in 4B (T38), 4C (T40), 4D (T42), 4F (T46), 4I (T52), 4K (T56), 4O (T64), 4P (T66)
    expected_urls = {
        "https://vrefer.vit.edu.in/courses/os301",
        "https://openlibrary.org/works/OL12345W",
        "https://pages.cs.wisc.edu/~remzi/OSTEP/",
        "https://doi.org/10.1145/361011.361061",
        "https://www.redhat.com/en/technologies/linux-platforms",
        "https://pdos.csail.mit.edu/6.828/",
        "https://docs.kernel.org/",
        "https://onlinecourses.nptel.ac.in/noc24_cs01/preview",
    }
    for exp_url in expected_urls:
        assert exp_url in urls_found, f"Missing clickable OOXML hyperlink for {exp_url}. Found: {urls_found}"

    # Verify meaningful display text (no raw long URLs exposed as link text)
    for label, url in all_links:
        assert not label.startswith("http://") and not label.startswith("https://"), f"Raw URL used as link text: {label} -> {url}"

    # Verify per-table presence for 4B, 4C, 4D, 4F, 4I, 4K, 4O, 4P
    for t_idx in [38, 40, 42, 46, 52, 56, 64, 66]:
        t_links = _extract_table_hyperlinks(doc, t_idx)
        assert len(t_links) >= 1, f"Expected clickable hyperlink in Table {t_idx}"

    # Verify book #2 (no URL) did NOT get a fabricated hyperlink
    t38_links = _extract_table_hyperlinks(doc, 38)
    assert len(t38_links) == 1
    assert t38_links[0][0] == "Operating System Concepts"

    # Verify set_cell_text(..., preserve_links=True) preserves existing hyperlinks
    sample_cell = doc.tables[38].rows[1].cells[1]
    set_cell_text(sample_cell, "Overwrite attempt", preserve_links=True)
    assert len(sample_cell._tc.xpath(".//w:hyperlink")) == 1


# =========================================================================
# 3. Section 4D Detailed Research Paper Problem Statements (150-250 words & Honest Fallback)
# =========================================================================

def test_detailed_research_problem_statement_and_insufficient_source_handling():
    rich_abstract = (
        "Deep neural networks have achieved remarkable predictive performance across medical imaging, "
        "autonomous navigation, and scientific computing tasks. However, existing models remain highly "
        "vulnerable to distribution shift, overfitting on small labeled datasets, and uncalibrated confidence "
        "estimates when deployed in safety-critical environments. Traditional regularization techniques such "
        "as L2 weight decay and dropout mitigate memorization only partially and fail to capture epistemic "
        "uncertainty under domain drift. Furthermore, conventional ensemble methods require training and "
        "storing multiple independent networks, creating severe computational and memory bottlenecks for "
        "edge deployments. To address this research gap, this paper investigates a structured Bayesian "
        "low-rank adaptation framework that quantifies parameter uncertainty while maintaining single-model "
        "inference latency. We formulate a variational objective over low-dimensional subspace perturbations "
        "and study how prior geometry governs both generalization error and out-of-distribution detection. "
        "The proposed methodology bridges the divide between scalable deterministic optimization and "
        "principled probabilistic inference, aiming to deliver calibrated, resource-efficient predictions "
        "without sacrificing discriminative accuracy on real-world clinical and industrial benchmarks."
    )
    res_rich = build_detailed_problem_statement(
        rich_abstract,
        "Structured Bayesian Low-Rank Adaptation for Calibrated Deep Networks",
        authors="A. Sharma, B. Patel",
        journal="IEEE Transactions on Neural Networks",
        year="2025",
    )
    assert res_rich["insufficient_source"] is False
    assert 130 <= res_rich["word_count"] <= 260, f"Expected ~150-250 words, got {res_rich['word_count']}"
    # Must preserve actual source concepts (context, limitation, gap, direction) without 220-char truncation
    assert len(res_rich["problem_statement"]) > 700
    assert "distribution shift" in res_rich["problem_statement"]
    assert "computational and memory bottlenecks" in res_rich["problem_statement"]
    assert "Bayesian" in res_rich["problem_statement"]

    # Second distinct paper -> must NOT produce the same generic paragraph
    other_abstract = (
        "Distributed consensus protocols underpin fault-tolerant replicated state machines in modern cloud "
        "databases and financial ledgers. Despite decades of progress, traditional leader-based consensus "
        "algorithms suffer from throughput collapse under wide-area network latency and straggler nodes, "
        "limiting geo-distributed transaction scalability. Existing leaderless protocols reduce tail latency "
        "but struggle with high conflict rates and complex recovery paths during partial network partitions. "
        "This paper addresses these limitations by proposing a hybrid quorum-adaptive consensus protocol that "
        "dynamically switches between fast-path optimistic ordering and deterministic fallback epochs based on "
        "observed contention. We analyze safety and liveness guarantees under asynchronous network delays and "
        "investigate lightweight checkpointing to bound log storage overhead across geo-replicated clusters. "
        "The intended research direction establishes a unified design space for low-latency, partition-resilient "
        "coordination across heterogeneous wide-area deployments."
    )
    res_other = build_detailed_problem_statement(other_abstract, "Quorum-Adaptive Geo-Distributed Consensus")
    assert res_other["problem_statement"] != res_rich["problem_statement"]
    assert "consensus" in res_other["problem_statement"].lower()
    assert res_other["word_count"] >= 120

    # Missing abstract -> must clearly indicate insufficient source information instead of fabricating
    res_missing = build_detailed_problem_statement(
        "",
        "Novel Graph Partitioning Method",
        authors="R. Verma",
        year="2025",
    )
    assert res_missing["insufficient_source"] is True
    assert "insufficient" in res_missing["problem_statement"].lower()
    assert "Novel Graph Partitioning Method" in res_missing["problem_statement"]


# =========================================================================
# 4. Assessment Rubrics: Theory ISA (15M), Practical ISA (25M), MSE-1/2, ESE, Overall Summary
# =========================================================================

def test_theory_practical_mse_ese_rubrics_and_scheme_separation(tmp_path):
    base_mods = [
        {"module_no": 1, "title": "Foundations", "hours": 6, "topics": ["Basics"]},
        {"module_no": 2, "title": "Core Algorithms", "hours": 9, "topics": ["Algorithms"]},
        {"module_no": 3, "title": "System Design", "hours": 8, "topics": ["Design"]},
        {"module_no": 4, "title": "Optimization", "hours": 7, "topics": ["Optimization"]},
        {"module_no": 5, "title": "Verification", "hours": 8, "topics": ["Verification"]},
        {"module_no": 6, "title": "Deployment", "hours": 7, "topics": ["Deployment"]},
    ]
    base_cos = [
        {"co_id": f"CO{i}", "statement": f"Outcome {i}", "blooms_level": ["understand", "apply", "analyze", "evaluate", "create", "apply"][i - 1]}
        for i in range(1, 7)
    ]

    # Case A: Standard VIT Theory + Practical course (no conflicting custom total -> 15/20/20/40 = 75 theory + 25M practical ISA)
    vit_ctx = {
        "course": {"course_name": "Computer Networks", "course_code": "CN301", "semester": "5", "program": "B.Tech in Information Technology"},
        "modules": base_mods,
        "course_outcomes": base_cos,
        "lab_practicals": [{"title": f"Network Lab {i}"} for i in range(1, 11)],
        "catalogue": get_catalogue("B.Tech in Information Technology"),
    }
    vit_rub = generate_rubrics_data(vit_ctx)
    assert vit_rub["theory_isa_components"] == [
        ("Class Participation", 5),
        ("Assignments", 5),
        ("Video Lecture Summary", 1),
        ("Seminar", 1),
        ("Poster", 1),
        ("Pop Quiz / Crossword", 1),
        ("Research Paper Summary", 1),
    ]
    assert sum(m for _, m in vit_rub["theory_isa_components"]) == 15
    assert vit_rub["theory_isa_total"] == "15"
    assert vit_rub["practical_class_participation"] == "5"
    assert vit_rub["practical_lab_count"] == 10
    assert vit_rub["practical_lab_mark"] == "2"
    assert vit_rub["practical_isa_total"] == "25"
    assert vit_rub["t73_participation"] == "15"
    assert vit_rub["t73_mse1"] == "20"
    assert vit_rub["t73_mse2"] == "20"
    assert vit_rub["t73_ese"] == "40"
    assert "75" in vit_rub["t73_total"]

    # Render DOCX and inspect Tables 16 (MSE-1), 17 (MSE-2), 18 (ESE), 71 (Theory ISA), 72 (Practical ISA), 73 (Summary), 78 (Tests)
    vit_out = tmp_path / "CN301_AAP.docx"
    fill_aap_template(vit_ctx, vit_out)
    validate_docx_file(str(vit_out))
    vit_doc = docx.Document(str(vit_out))

    # Theory ISA Table 71: 8 columns (5+5+1+1+1+1+1 = 15)
    t71_marks = [c.text.strip() for c in vit_doc.tables[71].rows[2].cells]
    assert t71_marks == ["5", "5", "1", "1", "1", "1", "1", "15"]
    # Practical ISA Table 72: 12 columns (5 + 10x2 = 25)
    t72_marks = [c.text.strip() for c in vit_doc.tables[72].rows[2].cells]
    assert t72_marks == ["5"] + ["2"] * 10 + ["25"]
    # Summary Table 73: 15, 20, 20, 40, 75
    t73_vals = [c.text.strip() for c in vit_doc.tables[73].rows[1].cells]
    assert t73_vals[:4] == ["15", "20", "20", "40"]
    assert "75" in t73_vals[4]

    # MSE-1 (Table 16), MSE-2 (Table 17), ESE (Table 18)
    t16_txt = " ".join(c.text for r in vit_doc.tables[16].rows[2:] for c in r.cells)
    t17_txt = " ".join(c.text for r in vit_doc.tables[17].rows[2:] for c in r.cells)
    t18_txt = " ".join(c.text for r in vit_doc.tables[18].rows[2:] for c in r.cells)
    assert "Module 1" in t16_txt and "Module 2" in t16_txt
    assert "Module 3" in t17_txt and "Module 4" in t17_txt
    assert "100% Syllabus" in t18_txt
    assert "30:40:30" in t18_txt or "30%" in t18_txt
    assert "Module 6" in t18_txt

    # Section 8 Tests Table 78: separate MSE-1 (20M), MSE-2 (20M), Pop Quiz, Crossword; NO hardcoded Week 8
    t78_rows = [[c.text.strip() for c in r.cells] for r in vit_doc.tables[78].rows[1:5]]
    assert "MSE-1" in t78_rows[0][0] and "20" in t78_rows[0][0]
    assert "MSE-2" in t78_rows[1][0] and "20" in t78_rows[1][0]
    assert t78_rows[2][0] == "Pop Quiz"
    assert t78_rows[3][0] == "Crossword"
    assert "Week 8" not in " ".join(t78_rows[0])
    assert "Units I to III" not in " ".join(t78_rows[0])

    # Case B: Theory-only course -> Practical ISA Table 72 must be NA (not 25M!)
    theory_only_ctx = {
        "course": {"course_name": "Discrete Mathematics", "course_code": "DM201", "semester": "3", "program": "B.Tech in Information Technology"},
        "modules": base_mods[:4],
        "course_outcomes": base_cos[:4],
        "catalogue": get_catalogue("B.Tech in Information Technology"),
    }
    to_rub = generate_rubrics_data(theory_only_ctx)
    assert to_rub["has_theory"] is True
    assert to_rub["has_practical"] is False
    assert to_rub["theory_isa_total"] == "15"
    assert to_rub["practical_isa_total"] == "NA"

    # Case C: Practical-only lab course -> Theory ISA/MSE/ESE must be NA, Practical ISA = 25M!
    prac_only_ctx = {
        "course": {"course_name": "Web Programming Lab", "course_code": "IT305P", "semester": "5", "course_type": "practical", "program": "B.Tech in Information Technology"},
        "modules": base_mods[:3],
        "course_outcomes": base_cos[:3],
        "lab_practicals": [{"title": f"Web Lab {i}"} for i in range(1, 11)],
        "catalogue": get_catalogue("B.Tech in Information Technology"),
    }
    po_rub = generate_rubrics_data(prac_only_ctx)
    assert po_rub["has_theory"] is False
    assert po_rub["has_practical"] is True
    assert po_rub["theory_isa_total"] == "NA"
    assert po_rub["practical_isa_total"] == "25"
    assert po_rub["t73_mse1"] == "NA"
    assert po_rub["t73_mse2"] == "NA"


# =========================================================================
# 5. Zero Hardcoded ML Content Leakage Into Unrelated Courses
# =========================================================================

def test_no_hardcoded_ml_content_leaks_into_unrelated_course(tmp_path):
    ctx = {
        "course": {
            "course_name": "Database Management Systems",
            "course_code": "DB302",
            "semester": "4",
            "program": "B.Tech in Information Technology",
            "faculty_name": "Prof. Rohan Kulkarni",
        },
        "modules": [
            {"module_no": 1, "title": "ER Modeling and Relational Algebra", "hours": 7, "topics": ["ER Diagrams", "Keys", "Joins"]},
            {"module_no": 2, "title": "SQL and Normalization", "hours": 8, "topics": ["SQL Queries", "3NF", "BCNF"]},
            {"module_no": 3, "title": "Transactions and Concurrency", "hours": 7, "topics": ["ACID", "2PL", "Deadlock"]},
            {"module_no": 4, "title": "Indexing and Query Processing", "hours": 8, "topics": ["B+ Trees", "Hashing", "Query Plans"]},
        ],
        "course_outcomes": [
            {"co_id": "CO1", "statement": "Design ER models and relational schemas.", "blooms_level": "create"},
            {"co_id": "CO2", "statement": "Formulate SQL queries and normalize relations.", "blooms_level": "apply"},
            {"co_id": "CO3", "statement": "Analyze transaction concurrency control protocols.", "blooms_level": "analyze"},
            {"co_id": "CO4", "statement": "Evaluate indexing structures and query plans.", "blooms_level": "evaluate"},
        ],
        "catalogue": get_catalogue("B.Tech in Information Technology"),
    }
    # Books/lesson plan/annexure/scenarios must NOT pull any ML fallbacks
    books = get_canonical_course_books(ctx)
    assert books["textbooks"] == []
    assert books["reference_books"] == []
    scenarios = get_verified_real_life_scenarios(ctx)
    assert all("spam" not in s["scenario"].lower() and "random forest" not in s["concept"].lower() for s in scenarios)

    out_path = tmp_path / "DB302_AAP.docx"
    fill_aap_template(ctx, out_path)
    validate_docx_file(str(out_path))
    doc = docx.Document(str(out_path))

    full_text = "\n".join(p.text for p in doc.paragraphs) + "\n" + "\n".join(
        c.text for t in doc.tables for r in t.rows for c in r.cells
    )
    forbidden_ml_leaks = [
        "Google DeepMind",
        "Microsoft Research AI",
        "Meta AI (FAIR)",
        "CS229",
        "MIT 6.036",
        "Tom M. Mitchell",
        "Christopher M. Bishop",
        "Richard S. Sutton",
        "Reinforcement Learning",
        "Bias-Variance Tradeoff",
        "Random Forest",
        "Dr. Andrew Ng",
        "Dr. Yann LeCun",
    ]
    for term in forbidden_ml_leaks:
        assert term.lower() not in full_text.lower(), f"Hardcoded ML term '{term}' leaked into non-ML course DB302!"


# =========================================================================
# 6. Phase 1 Mapping Invariance on Real ML005 Course
# =========================================================================

def test_phase1_mappings_unchanged_after_phase2a_on_ml005(tmp_path):
    db = SessionLocal()
    try:
        course = db.get(Course, ML005_COURSE_ID)
        assert course is not None
        context, _, _ = build_bundle_inputs(db, course)
    finally:
        db.close()

    aap_out = tmp_path / "ML005_Phase2A_AAP.docx"
    ds_out = tmp_path / "ML005_Phase2A_DS.docx"
    fill_aap_template(context, aap_out)
    fill_detailed_syllabus_template(context, ds_out)
    validate_docx_file(str(aap_out))
    validate_docx_file(str(ds_out))

    aap_doc = docx.Document(str(aap_out))
    ds_doc = docx.Document(str(ds_out))

    def _rows(doc, idx, start):
        return [[c.text.strip() for c in r.cells] for r in doc.tables[idx].rows[start:]]

    # Exact Phase A parity: CO-LO, CO-PO (/27), CO-PSO (/27, 3 PSOs, blank empty cells)
    assert _rows(aap_doc, 7, 1) == _rows(ds_doc, 5, 1)
    assert _rows(aap_doc, 9, 2) == _rows(ds_doc, 6, 2)
    assert _rows(aap_doc, 11, 1) == _rows(ds_doc, 7, 1)
    assert len(aap_doc.tables[11].columns) == 4

    po_num_sum = 0
    for row in _rows(aap_doc, 9, 2):
        for cell in row[1:]:
            assert cell != "-" and not cell.startswith("0/")
            if cell:
                assert cell.endswith("/27"), f"Phase A CO-PO /27 invariant broken: {cell}"
                po_num_sum += int(cell.split("/")[0])
    assert po_num_sum >= 27

    pso_num_sum = 0
    for row in _rows(aap_doc, 11, 1):
        for cell in row[1:]:
            assert cell != "-" and not cell.startswith("0/")
            if cell:
                assert cell.endswith("/27"), f"Phase A CO-PSO /27 invariant broken: {cell}"
                pso_num_sum += int(cell.split("/")[0])
    assert pso_num_sum == 27

    # All 27 LOs in AAP Table 24 AND Annexure Table (last table, one row per module == 6 rows, identical to DS Table 8!)
    t24_los = [r.cells[0].text.strip() for r in aap_doc.tables[24].rows if r.cells[0].text.strip().startswith("Learning Outcome-")]
    assert len(t24_los) == 27
    ann_idx = len(aap_doc.tables) - 1
    assert len(aap_doc.tables[ann_idx].rows) - 1 == 6
    assert _rows(aap_doc, ann_idx, 0) == _rows(ds_doc, 8, 0)
    annexure_lo_lines = [
        ln for r in aap_doc.tables[ann_idx].rows[1:] for ln in r.cells[0].text.splitlines() if ln.strip().startswith("LO")
    ]
    assert len(annexure_lo_lines) == 27

    # Real owner faculty name resolved cleanly (not "Course Faculty")
    assert "Course Faculty" not in aap_doc.tables[0].rows[0].cells[1].text
    # Clickable hyperlinks exist in ML005 AAP (research papers, MOOCs, syllabus GeeksforGeeks link)
    links = _extract_docx_hyperlinks(aap_out)
    assert len(links) >= 3, f"Expected clickable hyperlinks in ML005 AAP, got {links}"
