"""Phase B tests — Detailed Syllabus matching R24NEP_PCIT03T_Computer Graphics_ST.docx."""

from __future__ import annotations

import re
import zipfile
from pathlib import Path
from typing import Any, Dict

import docx

from app.services.catalogue_service import get_catalogue
from app.services.generators.aap_generator import fill_aap_template
from app.services.generators.base_generator import (
    classify_bloom_from_verb,
    format_course_code_name_list,
    normalize_vertical_subvertical,
)
from app.services.generators.detailed_syllabus_generator import fill_detailed_syllabus_template


def test_phase_b_header_vertical_prereqs_and_bloom_from_verb():
    # Vertical never outputs programme name
    assert normalize_vertical_subvertical("B.Tech in Computer Engineering", "ML005") == "PC_PCC"
    assert normalize_vertical_subvertical("B.Tech in Information Technology", "PEIT34T") == "PE_PEC"
    assert normalize_vertical_subvertical("PC_PCC", "PCIT03T") == "PC_PCC"

    # Prerequisites formatted strictly as "CODE (Course Name)" or "Faculty to enter: ..."
    assert (
        format_course_code_name_list(
            [{"course_name": "Data Structures and Algorithms (CE2021)"}], "Pre-requisite required"
        )
        == "CE2021 (Data Structures and Algorithms)"
    )
    assert format_course_code_name_list([], "Pre-requisite for").startswith("Faculty to enter:")

    # Bloom's level strictly from CO action verb (NOT CO number!)
    assert classify_bloom_from_verb("Define core database terminology and schemas.") == "Remembering"
    assert classify_bloom_from_verb("Explain the architecture of operating systems.") == "Understanding"
    assert classify_bloom_from_verb("Implement Dijkstra's algorithm for shortest paths.") == "Applying"
    assert classify_bloom_from_verb("Analyze time and space complexity of sorting algorithms.") == "Analysing"
    assert classify_bloom_from_verb("Evaluate model generalization using cross-validation.") == "Evaluating"
    assert classify_bloom_from_verb("Design a distributed fault-tolerant storage service.") == "Creating"


def test_phase_b_detailed_syllabus_structure_2credit_and_interview_exclusion(tmp_path: Path):
    cat = get_catalogue("B.Tech in Information Technology")
    ctx: Dict[str, Any] = {
        "course": {
            "course_code": "PCIT03T",
            "course_name": "Computer Graphics",
            "semester": "5",
            "vertical": "B.Tech in Information Technology",  # must be normalized to PC_PCC!
            "program": "B.Tech in Information Technology",
            "department": "Information Technology",
            "credits": 2,
            "theory_hours_per_week": 2,
            "course_type": "theory",
        },
        "prerequisites": [{"course_name": "Structured Programming (VSEC01T)"}],
        "future_courses": [{"course_code": "IT68T", "course_name": "UX Design, Evaluation and ARVR"}],
        "modules": [
            {"module_no": 1, "title": "Graphics Systems", "hours": 4, "topics": ["Raster scan", "Coordinate systems"], "self_learning_topics": "GPU display history"},
            {"module_no": 2, "title": "Raster Algorithms", "hours": 6, "topics": ["DDA line", "Bresenham circle"]},
            {"module_no": 3, "title": "Transformations", "hours": 6, "topics": ["2D matrices", "Homogeneous coordinates"]},
            {"module_no": 4, "title": "Hidden Surfaces", "hours": 6, "topics": ["Z-buffer", "Shading models"]},
            {"module_no": 5, "title": "Clipping & Viewing", "hours": 4, "topics": ["Cohen-Sutherland", "Viewport mapping"]},
            {"module_no": 6, "title": "Curves & Fractals", "hours": 4, "topics": ["Bezier curves", "B-Splines"]},
        ],
        "course_outcomes": [
            {"co_id": "CO1", "statement": "Explain core concepts of computer graphics and display systems.", "blooms_level": "apply"},
            {"co_id": "CO2", "statement": "Implement line, circle, and polygon scan conversion algorithms.", "blooms_level": "understand"},
            {"co_id": "CO3", "statement": "Apply 2D and 3D geometric transformations.", "blooms_level": "remember"},
            {"co_id": "CO4", "statement": "Analyze hidden surface removal and shading algorithms.", "blooms_level": "apply"},
            {"co_id": "CO5", "statement": "Evaluate clipping algorithms and viewing transformations.", "blooms_level": "apply"},
            {"co_id": "CO6", "statement": "Design curve and fractal models for graphical applications.", "blooms_level": "apply"},
        ],
        "textbooks": [
            "Hearn & Baker, Computer Graphics C version, 2nd Edition, Pearson",
            "Foley, van Dam, Feiner, Hughes, Computer Graphics Principles and Practice, Pearson",
            "Samit Bhattacharya, Computer Graphics, Oxford",
        ],
        "references": [
            "D. Rogers, Procedural Elements for Computer Graphics, McGraw-Hill",
            "Xiang & Plastock, Computer Graphics, Schaum's Outlines",
            "Rajesh K. Maurya, Computer Graphics, Wiley India",
            "F. S. Hill, Computer Graphics using OpenGL, 3rd Ed., Pearson",
            "GeeksforGeeks — Computer Graphics Interview Questions, https://www.geeksforgeeks.org/interview-questions/",
        ],
        "mooc_courses": [
            {"title": "Interactive Computer Graphics", "url": "https://www.classcentral.com/course/interactivegraphics-2067", "verified": True},
            {"title": "MIT OCW Computer Graphics", "url": "https://ocw.mit.edu/courses/6-837-computer-graphics-fall-2012/", "verified": True},
            {"title": "NPTEL Computer Graphics", "url": "https://nptel.ac.in/courses/106106090", "verified": True},
        ],
        "catalogue": cat,
    }

    ds_out = tmp_path / "PCIT03T_DS.docx"
    aap_out = tmp_path / "PCIT03T_AAP.docx"
    fill_detailed_syllabus_template(ctx, ds_out)
    fill_aap_template(ctx, aap_out)

    ds = docx.Document(str(ds_out))
    aap = docx.Document(str(aap_out))

    # 1. Header checks
    assert ds.paragraphs[0].text == "Course Name: Computer Graphics"
    assert ds.paragraphs[1].text == "Course Code: PCIT03T"
    assert ds.paragraphs[2].text == "Vertical/ Sub-Vertical: PC_PCC"
    assert "B.Tech" not in ds.paragraphs[2].text
    assert ds.paragraphs[3].text == "K-S-A Mapping: Knowledge"
    assert ds.paragraphs[4].text == "Pre-requisite required: VSEC01T (Structured Programming)"
    assert ds.paragraphs[5].text == "Pre-requisite for: IT68T (UX Design, Evaluation and ARVR)"
    assert ds.paragraphs[6].text == "Recommended Semester: 5"

    # 2. Theory-only scheme: T0 has 3 rows (no Practical row), T1 has 2 rows (15/20/40/75)
    assert len(ds.tables[0].rows) == 3
    assert [c.text.strip() for c in ds.tables[0].rows[2].cells] == ["PCIT03T", "2", "--", "2", "--"]
    assert len(ds.tables[1].rows) == 2
    assert "75" in ds.tables[1].rows[1].cells[4].text

    # 3. CO Bloom's levels derived strictly from action verb (overriding wrong stored levels!)
    co_blooms = [r.cells[2].text.strip() for r in ds.tables[2].rows[1:]]
    assert co_blooms == ["Understanding", "Applying", "Applying", "Analysing", "Evaluating", "Creating"]

    # 4. Detailed Syllabus Table T3: 5 columns with "CO's Mapped", total hours == 30 (2 credits * 15), Self-Learning Topics shown only on M1
    assert len(ds.tables[3].columns) == 5
    assert ds.tables[3].rows[0].cells[4].text.strip() == "CO's Mapped"
    assert ds.tables[3].rows[-1].cells[3].text.strip() == "30"
    assert "Self-Learning Topics: GPU display history" in ds.tables[3].rows[1].cells[2].text
    assert "Self-Learning Topics:" not in ds.tables[3].rows[2].cells[2].text
    assert ds.tables[3].rows[1].cells[4].text.strip() == "CO1"

    # 5. Interview questions omitted; 4 reference books kept; 3 clickable online reference links rendered
    full_text = "\n".join(p.text for p in ds.paragraphs)
    assert "interview questions" not in full_text.lower()
    assert "F. S. Hill" in full_text
    with zipfile.ZipFile(ds_out) as z:
        rels_xml = z.read("word/_rels/document.xml.rels").decode("utf-8", errors="ignore")
    assert "ocw.mit.edu" in rels_xml
    assert "nptel.ac.in" in rels_xml

    # 6. CO-LO table T5 header is "CO", each LO on its own line with PI code
    assert ds.tables[5].rows[0].cells[0].text.strip() == "CO"
    for r in ds.tables[5].rows[1:]:
        lines = [ln.strip() for ln in r.cells[1].text.splitlines() if ln.strip()]
        assert all(re.match(r"^LO\d+\.\d+\s+.+\d+\.\d+\.\d+", ln) for ln in lines), f"Bad CO-LO format: {lines}"

    # 7. Annexure T8: one row per module (6 rows), real assessment criteria (no paraphrase/mapping rule), identical to AAP T88
    assert len(ds.tables[8].rows) == 7  # header + 6 modules
    ds_annex = [[c.text.strip() for c in r.cells] for r in ds.tables[8].rows]
    aap_annex = [[c.text.strip() for c in r.cells] for r in aap.tables[88].rows]
    assert ds_annex == aap_annex
    for r in ds.tables[8].rows[1:]:
        crit_txt = r.cells[1].text.strip()
        assert "•" in crit_txt
        assert "The Learner can explain" not in crit_txt
        assert "assumed hours-based" not in crit_txt.lower()
        assert r.cells[2].text.strip() in ("ISA/MSE/ESE", "ISA/ESE")
