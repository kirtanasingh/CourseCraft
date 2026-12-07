"""
Rule 13 Automated Test Suite — AEC01T & PCIT15T Quality, URL Hygiene, Overlap >50%, and Stubbed-Fetch Verification.
"""

from __future__ import annotations

import json
import re
import zipfile
from pathlib import Path
from typing import Any, Dict, List
from unittest.mock import MagicMock

import docx
import pytest

from app.services.aap_deterministic_hydrator import hydrate_aap_context_deterministically
from app.services.aap_section4_verifier import (
    compare_university_activities_with_plan,
    compute_university_course_overlap,
    discover_and_verify_section10_comparisons,
    evaluate_university_courses_overlap,
    fetch_and_verify_papers_strict,
    verify_and_enrich_books,
    verify_live_web_entity,
)
from app.services.export_service import get_missing_data_report
from app.services.generators.aap_generator import fill_aap_template
from app.services.generators.base_generator import strip_tracking_params
from app.services.generators.detailed_syllabus_studio_docx import build_studio_detailed_syllabus_docx


def _extract_rels_urls(docx_path: Path) -> List[str]:
    with zipfile.ZipFile(docx_path) as zf:
        rels = zf.read("word/_rels/document.xml.rels").decode("utf-8", errors="ignore")
    return re.findall(r'Target="(https?://[^"]+)"', rels)


def _table_has_hyperlink(table: Any) -> bool:
    for row in table.rows:
        for cell in row.cells:
            if cell._tc.xpath(".//w:hyperlink"):
                return True
    return False


def _extract_all_table_text(doc: docx.Document) -> str:
    parts: List[str] = [p.text for p in doc.paragraphs]
    for tbl in doc.tables:
        for row in tbl.rows:
            for cell in row.cells:
                parts.append(cell.text)
    return "\n".join(parts)


def _mock_response(status_code: int = 200, text: str = "", url: str = "https://example.org", json_data: Any = None) -> MagicMock:
    r = MagicMock()
    r.status_code = status_code
    r.text = text
    r.url = url
    if json_data is not None:
        r.json.return_value = json_data
    return r


def _build_aec01t_fixtures() -> tuple[Dict[str, Any], Dict[str, Any]]:
    sf = {
        "confirmed": True,
        "course": {
            "code": "AEC01T",
            "title": "Effective Communication",
            "vertical": "HSSM_AEC",
            "preferred_semester": 1,
            "preferred_semester_raw": "Any",
            "theory_hours": 2,
            "practical_hours": 0,
            "tutorial_hours": 0,
            "credits": 2,
        },
        "paired_lab_course": {
            "code": "AEC01P",
            "title": "Effective Communication Lab",
            "vertical": "HSSM_AEC",
            "preferred_semester": 1,
            "preferred_semester_raw": "Any",
            "practical_hours": 2,
            "credits": 1,
        },
        "assessment": {
            "theory": {"isa": 15, "mse": 20, "ese": 40, "total": 75},
            "practical": {"isa": 25, "ese": None, "oral": 25, "total": 50},
        },
        "prerequisites_resolved": {
            "prerequisites": [],
            "prerequisite_for": [
                {"input": "AEC02", "code": "AEC02", "title": "Technical and Business Writing", "semester": None, "found": True},
                {"input": "AEC03", "code": "AEC03", "title": "Presentation Skills", "semester": 3, "found": True},
            ],
        },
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
        "preamble": "Course developing oral, written, interpersonal, and workplace communication skills.",
        "objectives": [
            "Understand principles and barriers of organizational and interpersonal communication.",
            "Demonstrate active listening, nonverbal clarity, and technical writing proficiency.",
            "Deliver persuasive presentations and collaborate in group discussions.",
        ],
        "modules": [
            {"module_no": 1, "title": "Fundamentals of Communication", "hours": 6, "topics": ["Communication process", "Barriers to communication", "Verbal and nonverbal cues"]},
            {"module_no": 2, "title": "Listening and Reading Comprehension", "hours": 6, "topics": ["Active listening techniques", "Skimming and scanning", "Critical reading"]},
            {"module_no": 3, "title": "Technical and Business Writing", "hours": 6, "topics": ["Formal emails and memos", "Technical report structure", "Proposal writing"]},
            {"module_no": 4, "title": "Presentation and Speaking Skills", "hours": 6, "topics": ["Slide design and visual aids", "Public speaking delivery", "Audience adaptation"]},
            {"module_no": 5, "title": "Workplace and Interview Communication", "hours": 6, "topics": ["Group discussion strategies", "Resume and cover letter drafting", "Professional interview etiquette"]},
        ],
        "course_outcomes": [
            {"co_id": "CO1", "statement": "Explain communication models and overcome organizational barriers.", "blooms_level": "understand"},
            {"co_id": "CO2", "statement": "Apply active listening and critical reading strategies to workplace texts.", "blooms_level": "apply"},
            {"co_id": "CO3", "statement": "Create structured technical reports, proposals, and business correspondence.", "blooms_level": "create"},
            {"co_id": "CO4", "statement": "Deliver audience-adapted presentations and participate professionally in interviews.", "blooms_level": "apply"},
        ],
        "learning_outcomes": [
            {"lo_id": "1.1", "module_no": 1, "co_id": "CO1", "statement": "Analyze sender-receiver encoding models and communication barriers."},
            {"lo_id": "2.1", "module_no": 2, "co_id": "CO2", "statement": "Demonstrate active listening and critical comprehension."},
            {"lo_id": "3.1", "module_no": 3, "co_id": "CO3", "statement": "Compose formal technical reports, memos, and proposals."},
            {"lo_id": "4.1", "module_no": 4, "co_id": "CO4", "statement": "Design visual aids and deliver persuasive oral presentations."},
            {"lo_id": "5.1", "module_no": 5, "co_id": "CO4", "statement": "Draft professional resumes and execute group discussion strategies."},
        ],
        "textbooks": [
            {
                "title": "Effective Technical Communication",
                "authors": "M Ashraf Rizvi",
                "publisher": "McGraw Hill",
                "edition": "2nd Ed. (2017)",
                "year": "2017",
                "modules": "1, 2, 3",
                "url": "https://openlibrary.org/works/OL15129024W?utm_source=test&msockid=xyz123",
                "available_in_library": "--",
            },
            {
                "title": "Technical Communication: Principles and Practice",
                "authors": "Meenakshi Raman, Sangeeta Sharma",
                "publisher": "Oxford University Press",
                "edition": "3rd Ed. (2015)",
                "year": "2015",
                "modules": "1, 3, 4, 5",
                "url": "https://openlibrary.org/works/OL2000001W?gclid=abc",
                "available_in_library": "--",
            },
        ],
        "reference_books": [
            {
                "title": "Business Communication Today",
                "authors": "Courtland L. Bovee, John V. Thill",
                "publisher": "Pearson",
                "edition": "14th Ed. (2018)",
                "year": "2018",
                "modules": "3, 4, 5",
                "url": "https://openlibrary.org/works/OL2100002W?fbclid=track9",
                "available_in_library": "--",
            },
        ],
        "online_references": [
            {"title": "NPTEL Soft Skills", "url": "https://nptel.ac.in/courses/109104107?utm_medium=email"},
        ],
    }
    return sf, ds


def _inject_verified_section4(ctx: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(ctx)
    out.update({
        "ebooks": [
            {
                "title": "Technical Writing Essentials",
                "authors": "Suzan Last",
                "publisher": "BCcampus Open Education",
                "edition": "Online Edition",
                "modules": "3, 4",
                "url": "https://pressbooks.bccampus.ca/technicalwriting/?utm_source=test",
                "available_in_library": "--",
            }
        ],
        "research_papers": [
            {
                "paper_name": "Developing Technical Writing and Presentation Skills in First-Year Engineering",
                "title": "Developing Technical Writing and Presentation Skills in First-Year Engineering",
                "authors": "A. Rao, S. Nair",
                "published_date": "2023",
                "journal": "IEEE Transactions on Professional Communication",
                "abstract": "This study investigates how structured technical report writing and slide design rubrics improve presentation delivery and audience adaptation among undergraduate students.",
                "problem_statement": "Evaluate how structured technical report rubrics improve oral presentation delivery for engineering undergraduates.",
                "url": "https://doi.org/10.1109/TPC.2023.100001?utm_campaign=test",
                "available_in_library": "--",
            }
        ],
        "companies": [
            {
                "name": "Zoho Corporation",
                "url": "https://www.zoho.com/careers/?msockid=123",
                "student_internship": "Yes (Internships)",
                "student_placement": "Yes (Early Career / Placement)",
                "faculty_internship": "--",
            }
        ],
        "guest_speakers": [
            {
                "name": "Dr. Ananya Sharma",
                "designation": "Lead Technical Writer",
                "company": "Atlassian",
                "url": "https://www.atlassian.com/company/people/ananya-sharma?gclid=99",
            }
        ],
        "technical_competitions": [
            {
                "name": "Smart India Hackathon (SIH)",
                "relevance": "Applies structured technical pitching, proposal writing, and oral communication.",
                "organized_by": "Ministry of Education & AICTE",
                "date": "Dates on official site",
                "url": "https://sih.gov.in/?utm_source=abc",
                "verified": True,
            },
            {
                "name": "Kaggle Competitions (NLP & Discourse Analytics)",
                "relevance": "Evaluates written discourse clarity and argumentation datasets.",
                "organized_by": "Kaggle",
                "date": "Held annually (see official site)",
                "url": "https://www.kaggle.com/competitions",
                "verified": True,
            },
        ],
        "faculty_top_schools": [
            {
                "university": "MIT",
                "course_name": "21W.735 Writing and Reading the Essay",
                "faculty": "Prof. Edward Schiappa",
                "url": "https://ocw.mit.edu/courses/21w-735/?utm_term=ocw",
            }
        ],
        "top_university_courses": [
            {
                "university": "IIT Kanpur (NPTEL)",
                "course_name": "Developing Soft Skills and Personality",
                "faculty": "Prof. T. Ravichandran",
                "date_of_delivery": "Dates on official site",
                "overlap_pct": 66.7,
                "remarks": "66.7% match: Communication process, Active listening techniques, Public speaking delivery",
                "url": "https://nptel.ac.in/courses/109104107?fbclid=xyz",
            }
        ],
        "certifications": [
            {
                "course": "Technical Writing",
                "agency": "Coursera / Moscow Institute",
                "hours": "18 hours",
                "introductory": "✔",
                "advanced": "--",
                "done_on": "--",
                "proposed_on": "Weeks 4–12 of Semester",
                "remarks": "Recommended: covers Formal emails and memos, Technical report structure",
                "url": "https://www.coursera.org/learn/technical-writing?utm_source=course",
            }
        ],
        "refresher_training": [
            {
                "course": "Outcome Based Education & Communication Pedagogy",
                "agency": "NPTEL / AICTE FDP",
                "done_on": "--",
                "proposed_on": "Weeks 4–12 of Semester",
                "remarks": "Recommended faculty refresher (8 weeks)",
                "url": "https://onlinecourses.nptel.ac.in/noc24_ge01/preview",
            }
        ],
        "web_links": [
            {"title": "NPTEL Effective Communication Lecture 1", "url": "https://nptel.ac.in/courses/109104107", "modules": "1"},
            {"title": "MIT OCW Technical Writing Notes", "url": "https://ocw.mit.edu/courses/21w-735/", "modules": "3"},
        ],
        "mooc_courses": [
            {
                "title": "Improving Communication Skills",
                "conducted_by": "Coursera",
                "duration": "4 weeks",
                "certificate": "Y",
                "url": "https://www.coursera.org/learn/wharton-communication-skills?utm_campaign=cc",
            },
            # Intentionally invalid search URL & Top-N roundup that MUST be filtered by aap_generator
            {
                "title": "Top 10 Best Communication Courses",
                "conducted_by": "Aggregator",
                "duration": "4 weeks",
                "certificate": "Y",
                "url": "https://www.coursera.org/search?query=communication",
            },
        ],
    })
    return out


def test_tracking_param_stripping():
    dirty = "https://example.org/course/ml?utm_source=chatgpt&utm_medium=web&msockid=abc&gclid=123&fbclid=xyz&page=2"
    clean = strip_tracking_params(dirty)
    assert clean == "https://example.org/course/ml?page=2"
    assert not any(tok in clean.lower() for tok in ("utm_", "msockid", "gclid", "fbclid"))


def test_stubbed_fetch_pass_and_fail_verification():
    # Pass: HTTP 200 and entity name found on page
    ok, reason, meta = verify_live_web_entity(
        "https://mit.edu/course?utm_source=test",
        entity_name="Effective Communication",
        fetch_fn=lambda u: _mock_response(200, "<html><title>Effective Communication | MIT</title><body>Syllabus and lectures.</body></html>", url=u),
    )
    assert ok is True
    assert meta["status"] == 200
    assert meta["name_found"] == "yes"
    assert "utm_source" not in meta["url"]

    # Fail: HTTP 200 without entity name
    ok2, reason2, meta2 = verify_live_web_entity(
        "https://example.org/unrelated",
        entity_name="Effective Communication",
        fetch_fn=lambda u: _mock_response(200, "<html><title>Quantum Thermodynamics</title><body>Physics course.</body></html>", url=u),
    )
    assert ok2 is False
    assert meta2["name_found"] == "no"

    # Fail: HTTP 404
    ok3, _, meta3 = verify_live_web_entity(
        "https://example.org/missing",
        entity_name="Effective Communication",
        fetch_fn=lambda u: _mock_response(404, "Not Found", url=u),
    )
    assert ok3 is False
    assert meta3["status"] == 404

    # Fail: MOOC search URL rejected when reject_listing=True
    ok4, _, _ = verify_live_web_entity(
        "https://www.coursera.org/search?query=communication",
        entity_name="Communication",
        reject_listing=True,
        fetch_fn=lambda u: _mock_response(200, "<html><title>Communication Courses</title></html>", url=u),
    )
    assert ok4 is False


def test_stubbed_book_and_paper_filters():
    modules = [
        {"module_no": 1, "title": "Communication Fundamentals", "topics": ["Communication process", "Barriers to communication"]},
        {"module_no": 2, "title": "Technical Writing", "topics": ["Technical report structure", "Proposal writing"]},
    ]

    # Book stub: accepts verified OpenLibrary match & drops unverified book
    def fake_book_fetch(url: str) -> MagicMock:
        if "openlibrary.org/search.json" in url and "Technical" in url:
            return _mock_response(200, json_data={
                "docs": [{
                    "title": "Effective Technical Communication",
                    "author_name": ["M Ashraf Rizvi"],
                    "publisher": ["McGraw Hill"],
                    "first_publish_year": 2017,
                    "key": "/works/OL15129024W",
                }]
            }, url=url)
        return _mock_response(200, json_data={"docs": [], "items": [], "message": {"items": []}}, url=url)

    tbs, refs, ebs, logs = verify_and_enrich_books(
        ["Effective Technical Communication", "Nonexistent Fake Book Title XYZ"],
        [],
        [],
        course_name="Effective Communication",
        modules=modules,
        allow_network=True,
        allow_llm=False,
        fetch_fn=fake_book_fetch,
    )
    assert len(tbs) == 1
    assert tbs[0]["title"] == "Effective Technical Communication"
    assert "(suggested)" not in tbs[0]["title"].lower()
    assert tbs[0]["available_in_library"] == "--"

    # Paper stub: rejects books and <2 topic matches, keeps >=2 topic journal paper with <=30 word statement
    def fake_paper_fetch(url: str) -> MagicMock:
        if "openalex.org" in url:
            return _mock_response(200, json_data={
                "results": [
                    {
                        "title": "A Handbook Book of Random Essays",
                        "type": "book",
                        "doi": "https://doi.org/10.1000/book1",
                        "primary_location": {"source": {"type": "book", "display_name": "Publisher"}},
                        "abstract_inverted_index": {"Communication": [0], "process": [1], "Proposal": [2], "writing": [3]},
                    },
                    {
                        "title": "Improving Communication Process and Technical Report Structure in Engineering",
                        "type": "article",
                        "publication_year": 2024,
                        "doi": "https://doi.org/10.1000/jpc2024?utm_source=oa",
                        "authorships": [{"author": {"display_name": "R. Patel"}}],
                        "primary_location": {"source": {"type": "journal", "display_name": "IEEE Trans. Prof. Comm."}},
                        "abstract_inverted_index": {
                            "Students": [0], "overcome": [1], "barriers": [2], "to": [3], "communication": [4],
                            "and": [5], "master": [6], "technical": [7], "report": [8], "structure": [9], "and": [10], "proposal": [11], "writing": [12],
                        },
                    },
                    {
                        "title": "Unrelated Quantum Lattice Notes",
                        "type": "article",
                        "doi": "https://doi.org/10.1000/q1",
                        "primary_location": {"source": {"type": "journal", "display_name": "Physics Journal"}},
                        "abstract_inverted_index": {"Quantum": [0], "lattice": [1]},
                    },
                ]
            }, url=url)
        return _mock_response(200, json_data={"message": {"items": []}}, url=url)

    papers, pstmts, _ = fetch_and_verify_papers_strict(
        course_name="Effective Communication",
        modules=modules,
        allow_network=True,
        allow_llm=False,
        fetch_fn=fake_paper_fetch,
    )
    assert len(papers) == 1
    assert papers[0]["topic_score"] >= 2
    assert "utm_source" not in papers[0]["url"]
    assert len(pstmts) == 1
    assert len(pstmts[0]["statement"].split()) <= 30
    assert "insufficient source" not in pstmts[0]["statement"].lower()
    assert "source paper:" not in pstmts[0]["statement"].lower()


def test_4k_university_overlap_threshold_excludes_50_or_below():
    ds_topics = [
        "Communication process",
        "Barriers to communication",
        "Active listening techniques",
        "Technical report structure",
    ]

    # 2/4 = 50.0% -> must be EXCLUDED (strictly > 50% required)
    low_ov = compute_university_course_overlap(
        ds_topics,
        "Week 1: Communication process basics\nWeek 2: Active listening techniques practice",
        allow_llm=False,
        use_embeddings=False,
    )
    assert low_ov["overlap_pct"] == 50.0
    assert low_ov["included"] is False

    # 3/4 = 75.0% -> must be INCLUDED with quoted evidence
    high_ov = compute_university_course_overlap(
        ds_topics,
        "Module 1: Communication process\nModule 2: Barriers to communication\nModule 3: Technical report structure",
        allow_llm=False,
        use_embeddings=False,
    )
    assert high_ov["overlap_pct"] == 75.0
    assert high_ov["included"] is True
    assert len(high_ov["evidence"]) == 3

    # End-to-end evaluator with stubbed syllabus text
    included, table, _ = evaluate_university_courses_overlap(
        [
            {"university": "LowUni", "course_name": "Intro", "url": "https://low.edu/c1", "_prefetched_syllabus_text": "Communication process\nActive listening techniques"},
            {"university": "HighUni", "course_name": "Tech Comm", "url": "https://high.edu/c2", "_prefetched_syllabus_text": "Communication process\nBarriers to communication\nTechnical report structure"},
        ],
        [{"module_no": 1, "title": "All", "topics": ds_topics}],
        allow_llm=False,
        use_embeddings=False,
    )
    assert len(included) == 1
    assert included[0]["university"] == "HighUni"
    assert included[0]["remarks"].startswith("75.0% content match. Matched topics:")
    assert "Source: https://high.edu/c2" in included[0]["remarks"]
    assert len(table) == 2


def test_aec01t_and_pcit15t_zero_faculty_to_hyperlinks_parity_and_no_leaks(tmp_path: Path):
    sf_aec, ds_aec = _build_aec01t_fixtures()
    hydrated_aec = hydrate_aap_context_deterministically(
        confirmed_structure_facts=sf_aec,
        approved_ds_content=ds_aec,
        faculty_details={},  # Missing faculty-only fields -> must show '--' and be listed in missing report!
        program="B.Tech in Information Technology",
        academic_year="2026-27",
    )
    ctx_aec = _inject_verified_section4(hydrated_aec)

    aap_aec = tmp_path / "AEC01T_1_AAP.docx"
    ds_aec_path = tmp_path / "AEC01T_3_Detailed_Syllabus.docx"
    fill_aap_template(ctx_aec, aap_aec)
    build_studio_detailed_syllabus_docx(ds_aec, ds_aec_path, sf_aec)

    aap_doc = docx.Document(str(aap_aec))
    ds_doc = docx.Document(str(ds_aec_path))

    # 1. Zero "Faculty to" in both AEC01T AAP & Detailed Syllabus
    aap_txt = _extract_all_table_text(aap_doc)
    ds_txt = _extract_all_table_text(ds_doc)
    assert "faculty to" not in aap_txt.lower()
    assert "faculty to" not in ds_txt.lower()
    assert "(suggested)" not in aap_txt.lower()
    assert "applied engineering analysis and decision-making using" not in aap_txt.lower()
    assert "insufficient source" not in aap_txt.lower()
    assert "source paper:" not in aap_txt.lower()

    # 2. 2.b Sem 1 -> None (first-semester course); 2.c has AEC01P & AEC02/AEC03
    t26_txt = "\n".join(c.text for r in aap_doc.tables[26].rows for c in r.cells)
    t28_txt = "\n".join(c.text for r in aap_doc.tables[28].rows for c in r.cells)
    assert "None (first-semester course)" in t26_txt
    assert "AEC01P" in t28_txt and "AEC02" in t28_txt and "AEC03" in t28_txt

    # 3. Books in Detailed Syllabus == Books in AAP 4.a & 4.b
    aap_tb_titles = [r.cells[1].text.strip() for r in aap_doc.tables[36].rows[1:]]
    aap_rb_titles = [r.cells[1].text.strip() for r in aap_doc.tables[38].rows[1:]]
    for title in aap_tb_titles + aap_rb_titles:
        assert title in ds_txt, f"Book missing from Detailed Syllabus: {title}"
    assert aap_doc.tables[36].rows[1].cells[6].text.strip() == "--"

    # 4. Hyperlinks present in 4.a-4.i, 4.k, 4.o, 4.p; NO tracking params anywhere
    for tbl_idx in (36, 38, 40, 42, 46, 48, 50, 52, 56, 64, 66):
        assert _table_has_hyperlink(aap_doc.tables[tbl_idx]), f"Expected clickable hyperlink in AAP Table {tbl_idx}"

    all_urls = _extract_rels_urls(aap_aec) + _extract_rels_urls(ds_aec_path)
    assert len(all_urls) > 10
    for u in all_urls:
        assert not any(bad in u.lower() for bad in ("utm_", "msockid", "gclid", "fbclid")), f"Tracking param leaked into DOCX URL: {u}"

    # 5. No search URL or Top-N listing in 4.p MOOCs
    t66_txt = "\n".join(c.text for r in aap_doc.tables[66].rows for c in r.cells)
    assert "Improving Communication Skills" in t66_txt
    assert "Top 10" not in t66_txt
    assert "/search" not in t66_txt

    # 6. Missing-data panel lists faculty-only '--' fields once with (field, section, ui_location)
    rep = get_missing_data_report(ctx_aec)
    assert "faculty_fields" in rep and len(rep["faculty_fields"]) > 0
    for ff in rep["faculty_fields"]:
        assert {"field", "section", "ui_location"}.issubset(ff.keys())

    # 7. Also verify PCIT15T (Sem 5) generates cleanly with zero "Faculty to" and zero leaks
    sf_ml = {
        "confirmed": True,
        "course": {"code": "PCIT15T", "title": "Machine Learning", "vertical": "PC_PCC", "preferred_semester": 5, "theory_hours": 3, "credits": 3},
        "paired_lab_course": {"code": "PCIT15P", "title": "Machine Learning Lab", "preferred_semester": 5, "practical_hours": 2, "credits": 1},
        "assessment": {"theory": {"isa": 15, "mse": 20, "ese": 40, "total": 75}, "practical": {"isa": 25, "oral": 25, "total": 50}},
        "prerequisites_resolved": {"prerequisites": [{"input": "PCIT01T", "code": "PCIT01T", "title": "Data Structure & Analysis", "semester": 3, "found": True}], "prerequisite_for": []},
    }
    ds_ml = {
        "header": {"course_code": "PCIT15T", "course_name": "Machine Learning", "vertical": "PC_PCC", "recommended_semester": "5", "prerequisites": "PCIT01T"},
        "modules": [{"module_no": 1, "title": "Supervised Learning", "hours": 9, "topics": ["Linear Regression", "Logistic Regression"]}],
        "course_outcomes": [{"co_id": "CO1", "statement": "Apply regression models to prediction tasks.", "blooms_level": "apply"}],
        "textbooks": [{"title": "Pattern Recognition and Machine Learning", "authors": "Christopher Bishop", "publisher": "Springer", "edition": "2006", "modules": "1", "url": "https://openlibrary.org/works/OL2634643W"}],
        "reference_books": [{"title": "The Elements of Statistical Learning", "authors": "Hastie, Tibshirani", "publisher": "Springer", "edition": "2nd Ed.", "modules": "1", "url": "https://openlibrary.org/works/OL15129000W"}],
    }
    ctx_ml = hydrate_aap_context_deterministically(confirmed_structure_facts=sf_ml, approved_ds_content=ds_ml)
    ml_aap = tmp_path / "PCIT15T_1_AAP.docx"
    ml_ds = tmp_path / "PCIT15T_3_Detailed_Syllabus.docx"
    fill_aap_template(ctx_ml, ml_aap)
    build_studio_detailed_syllabus_docx(ds_ml, ml_ds, sf_ml)

    assert "faculty to" not in _extract_all_table_text(docx.Document(str(ml_aap))).lower()
    assert "faculty to" not in _extract_all_table_text(docx.Document(str(ml_ds))).lower()


def test_review_hub_row_edit_add_remove_flows_to_aap_docx(tmp_path: Path):
    """Rule 12: verifies Review Hub sections (course_foundations & section_4_resources)
    expose every generated row and support faculty edit, add, and remove reflected in AAP DOCX."""
    import uuid
    from app.core.database import SessionLocal
    from app.models.user import User
    from app.models.course import Course
    from app.models.aap_section import AAPSection
    from app.services.document_schemas import AAP_SECTIONS
    from app.services.document_prefill_service import prefill_all_documents_batch
    from app.services.assembly_service import build_context_from_db

    aap_keys = [s["key"] for s in AAP_SECTIONS]
    assert "course_foundations" in aap_keys
    assert "section_4_resources" in aap_keys

    sf_aec, ds_aec = _build_aec01t_fixtures()
    db = SessionLocal()
    try:
        uid = uuid.uuid4()
        user = User(id=uid, email=f"revhub_{uid}@vit.edu", hashed_password="x", full_name="Prof. Review", token_version=1)
        db.add(user)
        db.flush()

        course = Course(
            id=uuid.uuid4(),
            user_id=uid,
            course_name="Effective Communication",
            course_code="AEC01T",
            semester="1",
            program="B.Tech in Information Technology",
            context_snapshot={
                "confirmed_structure_facts": sf_aec,
                "approved_detailed_syllabus": ds_aec,
                **_inject_verified_section4({}),
            },
        )
        db.add(course)
        db.commit()

        loaded = prefill_all_documents_batch(db, course, ["aap"])
        by_key = {s.section_key: s for s in loaded["aap"]}
        assert "course_foundations" in by_key
        assert "section_4_resources" in by_key
        assert "section_10_activity_comparison" in by_key

        # Faculty edits one competition, adds a MOOC row, and removes default company
        sec4 = dict(by_key["section_4_resources"].content)
        sec4["companies"] = []  # remove
        sec4["mooc_courses"] = list(sec4.get("mooc_courses") or []) + [
            {
                "title": "Business English Communication",
                "conducted_by": "Coursera / Arizona State University",
                "duration": "5 weeks",
                "certificate": "Y",
                "url": "https://www.coursera.org/specializations/business-english",
            }
        ]
        by_key["section_4_resources"].content = sec4
        sec10 = dict(by_key["section_10_activity_comparison"].content)
        sec10["activity_comparisons"] = [
            {
                "university": "MIT (OCW)",
                "course_name": "Science Communication",
                "course_url": "https://ocw.mit.edu/courses/sts-034/",
                "activity": "2-Minute Elevator Pitch Workshop",
                "evidence_quote": "Come to class prepared to speak informally and briefly (maximum 2 minutes).",
                "url": "https://ocw.mit.edu/courses/sts-034/pages/assignments/",
                "relevance": "Module 4 (Presentation and Speaking Skills): Audience adaptation",
                "suggested_implementation": "Suggested: Pilot as a 15-minute warm-up speaking exercise.",
            }
        ]
        by_key["section_10_activity_comparison"].content = sec10
        found = dict(by_key["course_foundations"].content)
        found["real_life_scenarios"] = [
            {
                "scenario": "Engineering teams draft executive project status memos before quarterly release reviews. Clear audience framing ensures stakeholders act on risks without ambiguity.",
                "concept": "Module 1: Fundamentals of Communication",
            }
        ]
        by_key["course_foundations"].content = found
        db.commit()

        all_aap = db.query(AAPSection).filter(AAPSection.course_id == course.id).all()
        rebuilt_ctx = build_context_from_db(course, all_aap, allow_external_network=False, db=db)
        out = tmp_path / "AEC01T_revhub_edited.docx"
        fill_aap_template(rebuilt_ctx, out)
        d = docx.Document(str(out))
        assert d.tables[46].rows[2].cells[0].text.strip() == "--"  # company removed
        t66_txt = "\n".join(c.text for r in d.tables[66].rows for c in r.cells)
        assert "Business English Communication" in t66_txt  # MOOC added
        t30_txt = "\n".join(c.text for r in d.tables[30].rows for c in r.cells)
        assert "executive project status memos" in t30_txt  # scenario edited
        t10a_txt = "\n".join(c.text for r in d.tables[83].rows for c in r.cells)
        assert "2-Minute Elevator Pitch Workshop" in t10a_txt
        assert _table_has_hyperlink(d.tables[83])
    finally:
        db.close()


def test_section_10a_university_activity_comparison_evidence_and_aec01t_pcit15t(tmp_path: Path):
    """Section 10.A checks:
    - Reuses 4.k courses & expands across >= 3 universities using stubbed HTML subpages
    - Drops any candidate lacking a source URL or verbatim quoted evidence line
    - Produces >= 5 balanced rows with real clickable hyperlinks in AAP directly after Table 82
    - Works cleanly for both AEC01T and PCIT15T without cross-subject leakage
    """
    aec_pages = {
        "https://ocw.mit.edu/courses/comm101/syllabus": (
            "<html><title>Technical Communication | MIT OCW</title><body>"
            "<a href='https://ocw.mit.edu/courses/comm101/assignments'>Assignments</a>"
            "</body></html>"
        ),
        "https://ocw.mit.edu/courses/comm101/assignments": (
            "<html><title>Assignments | MIT OCW</title><body>"
            "<p>Workshop: 2-minute informal elevator pitch on technical concepts with peer feedback.</p>"
            "<p>Op-Ed Drafting Assignment: Come to class with a draft technical op-ed under 800 words.</p>"
            "</body></html>"
        ),
        "https://engineering.stanford.edu/comm202": (
            "<html><title>Engineering Communication | Stanford</title><body>"
            "<p>Individualized Weekly Writing Conference: One-on-one coaching on technical proposals and memos.</p>"
            "<p>Personal Project Presentation Lab: Deliver a structured slide briefing and CV/resume walkthrough.</p>"
            "</body></html>"
        ),
        "https://mse.cmu.edu/comm603/syllabus": (
            "<html><title>Communications for Leaders | CMU</title><body>"
            "<p>Case Study Assignment: Analyze four stakeholder communication scenarios in engineering teams.</p>"
            "<p>In-class Impromptu Speaking Drill: Respond briefly under time pressure to executive prompts.</p>"
            "</body></html>"
        ),
    }

    ml_pages = {
        "https://ocw.mit.edu/courses/ml6867/syllabus": (
            "<html><title>Machine Learning | MIT OCW</title><body>"
            "<a href='https://ocw.mit.edu/courses/ml6867/labs'>Labs</a>"
            "<p>Problem Set 1: Derive closed-form linear regression and implement gradient descent classifiers.</p>"
            "</body></html>"
        ),
        "https://ocw.mit.edu/courses/ml6867/labs": (
            "<html><title>Labs | MIT OCW</title><body>"
            "<p>Regularization Coding Lab: Compare L1 and L2 penalty curves on validation accuracy benchmarks.</p>"
            "</body></html>"
        ),
        "https://cs229.stanford.edu/syllabus": (
            "<html><title>CS229 Machine Learning | Stanford</title><body>"
            "<p>Project Milestone Submission: Submit a 3-page empirical benchmark and baseline model evaluation.</p>"
            "<p>Poster Presentation Session: Present ensemble learning and SVM experimental error analysis.</p>"
            "</body></html>"
        ),
        "https://www.cs.cmu.edu/~mgormley/courses/10601/syllabus": (
            "<html><title>Introduction to Machine Learning | CMU</title><body>"
            "<p>Weekly Programming Coding Lab: Build Decision Trees and Adaboost classifiers from scratch in Python.</p>"
            "<p>Concept Quiz Series: Short programming and theory quizzes on K-Means clustering and PCA variance.</p>"
            "</body></html>"
        ),
    }

    def _run_for(code: str, cname: str, pages_map: Dict[str, str], sf: Dict[str, Any], ds: Dict[str, Any], uni_4k: List[Dict[str, Any]]):
        def fake_fetch(url: str):
            html = pages_map.get(url)
            return _mock_response(200 if html else 404, html or "", url=url)

        rows, logs = discover_and_verify_section10_comparisons(
            course_name=cname,
            modules=ds["modules"],
            existing_4k=uni_4k,
            assignments=[{"title": "Analyze core concepts"}],
            practicals=[{"title": "Lab 1"}],
            pedagogical_activities=[{"type": "Assignments"}],
            allow_network=False,
            allow_llm=False,
            fetch_fn=fake_fetch,
        )
        assert len(rows) >= 5, f"{code} expected >= 5 rows, got {len(rows)}: {rows}"
        assert len({r["university"] for r in rows}) >= 3, f"{code} expected >= 3 universities"
        for r in rows:
            assert r.get("url") and r["url"].startswith("http")
            assert r.get("evidence_quote") and len(r["evidence_quote"]) >= 12
            assert "suggested" in r["suggested_implementation"].lower()

        # Verify dropping candidate without verbatim evidence quote
        dropped_rows, drop_logs = compare_university_activities_with_plan(
            course_name=cname,
            modules=ds["modules"],
            grounded_activities=[
                {"university": "NoUrlUni", "course_name": "X", "activity_title": "Ghost Activity", "activity_type": "Lab", "evidence_quote": "Valid quote", "url": ""},
                {"university": "NoQuoteUni", "course_name": "Y", "activity_title": "Blank Quote", "activity_type": "Lab", "evidence_quote": "", "url": "https://example.edu/lab"},
            ],
            allow_llm=False,
        )
        assert dropped_rows == []
        assert len(drop_logs) == 0

        ctx = hydrate_aap_context_deterministically(confirmed_structure_facts=sf, approved_ds_content=ds)
        ctx["activity_comparisons"] = rows
        out_p = tmp_path / f"{code}_sec10a.docx"
        fill_aap_template(ctx, out_p)
        doc = docx.Document(str(out_p))
        all_txt = _extract_all_table_text(doc)
        assert "10.A Comparison of teaching and learning activities with reputed universities" in all_txt
        # Official Section 10 table stays at index 82; 10.A sits directly after at index 83
        assert "Type of the Activity" in doc.tables[82].rows[0].cells[1].text
        t10a = doc.tables[83]
        assert "University" in t10a.rows[0].cells[0].text
        assert "Suggested implementation" in t10a.rows[0].cells[4].text
        assert len(t10a.rows) - 1 == len(rows)
        assert _table_has_hyperlink(t10a)
        for u in _extract_rels_urls(out_p):
            assert not any(bad in u.lower() for bad in ("utm_", "msockid", "gclid", "fbclid"))
        return all_txt

    sf_aec, ds_aec = _build_aec01t_fixtures()
    aec_txt = _run_for(
        "AEC01T",
        "Effective Communication",
        aec_pages,
        sf_aec,
        ds_aec,
        [
            {"university": "MIT (OCW)", "course_name": "Technical Communication", "url": "https://ocw.mit.edu/courses/comm101/syllabus"},
            {"university": "Stanford University", "course_name": "Engineering Communication", "url": "https://engineering.stanford.edu/comm202"},
            {"university": "Carnegie Mellon University", "course_name": "Communications for Leaders", "url": "https://mse.cmu.edu/comm603/syllabus"},
        ],
    )
    assert "decision trees" not in aec_txt.lower()

    sf_ml = {
        "confirmed": True,
        "course": {"code": "PCIT15T", "title": "Machine Learning", "vertical": "PC_PCC", "preferred_semester": 5, "theory_hours": 3, "credits": 3},
        "paired_lab_course": {"code": "PCIT15P", "title": "Machine Learning Lab", "preferred_semester": 5, "practical_hours": 2, "credits": 1},
        "assessment": {"theory": {"isa": 15, "mse": 20, "ese": 40, "total": 75}, "practical": {"isa": 25, "oral": 25, "total": 50}},
        "prerequisites_resolved": {"prerequisites": [], "prerequisite_for": []},
    }
    ds_ml = {
        "header": {"course_code": "PCIT15T", "course_name": "Machine Learning", "vertical": "PC_PCC", "recommended_semester": "5"},
        "modules": [
            {"module_no": 1, "title": "Supervised Learning", "hours": 10, "topics": ["Linear Regression", "Gradient Descent", "Regularization"]},
            {"module_no": 2, "title": "Ensemble & Unsupervised Learning", "hours": 10, "topics": ["Decision Trees", "Adaboost", "K-Means clustering", "PCA"]},
        ],
        "course_outcomes": [{"co_id": "CO1", "statement": "Apply supervised and unsupervised models.", "blooms_level": "apply"}],
        "textbooks": [{"title": "Pattern Recognition and Machine Learning", "authors": "Christopher Bishop", "publisher": "Springer", "edition": "2006", "modules": "1, 2", "url": "https://openlibrary.org/works/OL2634643W"}],
    }
    ml_txt = _run_for(
        "PCIT15T",
        "Machine Learning",
        ml_pages,
        sf_ml,
        ds_ml,
        [
            {"university": "MIT (OCW)", "course_name": "Machine Learning", "url": "https://ocw.mit.edu/courses/ml6867/syllabus"},
            {"university": "Stanford University", "course_name": "CS229 Machine Learning", "url": "https://cs229.stanford.edu/syllabus"},
            {"university": "Carnegie Mellon University", "course_name": "Introduction to Machine Learning", "url": "https://www.cs.cmu.edu/~mgormley/courses/10601/syllabus"},
        ],
    )
    assert "elevator pitch" not in ml_txt.lower()

