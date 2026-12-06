from __future__ import annotations

import os
import re
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List

import fitz
import pytest
from docx import Document

from app.services.generators.aap_generator import fill_aap_template
from app.services.generators.audit_generator import fill_audit_template
from app.services.generators.base_generator import render_docx_to_pdf
from app.services.generators.detailed_syllabus_generator import fill_detailed_syllabus_template
from app.services.generators.detailed_syllabus_studio_docx import build_studio_detailed_syllabus_docx
from app.services.generators.handbook_generator import fill_handbook_template
from app.services.generators.question_paper_generator import fill_question_paper_template

NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}


def _make_course_context(code: str, name: str, sem: str) -> Dict[str, Any]:
    mods = [
        {
            "module_no": i,
            "title": f"Module {i}: Foundations of {name}",
            "hours": 6,
            "content": f"Topics for module {i} in {name}",
            "topics": [f"{name} Concept {i}.1", f"{name} Concept {i}.2"],
            "co_mapped": [f"CO{min(i, 4)}"],
        }
        for i in range(1, 7)
    ]
    cos = [
        {
            "co_id": f"CO{i}",
            "statement": f"Demonstrate and evaluate {name} competence {i}.",
            "blooms_level": "Analyze",
        }
        for i in range(1, 5)
    ]
    los = [
        {"lo_id": f"LO{i}.1", "co_id": f"CO{min(i, 4)}", "statement": f"Explain {name} unit {i}."}
        for i in range(1, 7)
    ]
    return {
        "course": {
            "course_code": code,
            "course_name": name,
            "semester": sem,
            "program": "B.Tech in Information Technology",
            "department": "Information Technology",
            "academic_year": "2026-27",
            "faculty_name": "Prof. Meera Iyer",
            "credits": 3,
            "theory_hours": 3,
        },
        "modules": mods,
        "course_outcomes": cos,
        "learning_outcomes": los,
        "textbooks": [
            {"title": f"Principles of {name}", "authors": "A. Author", "publisher": "Springer", "edition": "2nd"}
        ],
        "reference_books": [
            {"title": f"Applied {name}", "authors": "B. Author", "publisher": "MIT Press", "edition": "1st"}
        ],
        "questions": [
            {
                "q_no": f"Q{i}",
                "part": "A" if i <= 3 else "B",
                "question_text": f"Explain and analyze {name} topic {i} with diagram.",
                "marks": 10,
                "co_id": f"CO{(i % 4) + 1}",
                "module_no": ((i - 1) % 6) + 1,
                "blooms_level": "Analyze",
            }
            for i in range(1, 7)
        ],
        "exam_type": "End Semester Examination (ESE)",
        "total_marks": 60,
        "duration": "2.5 Hours",
        "exam_date": "15/12/2026",
    }


def _assert_ooxml_footer_valid(docx_path: Path, expect_first_page_blank: bool) -> None:
    doc = Document(str(docx_path))
    assert len(doc.sections) >= 1
    assert doc.sections[0].different_first_page_header_footer == expect_first_page_blank
    for idx, sec in enumerate(doc.sections[1:], start=1):
        assert sec.footer.is_linked_to_previous is True, f"{docx_path.name} section {idx} not linked to previous"

    with zipfile.ZipFile(docx_path) as z:
        doc_xml = ET.fromstring(z.read("word/document.xml"))
        for sp in doc_xml.findall(".//w:sectPr", NS):
            pg_num = sp.find("w:pgNumType", NS)
            if pg_num is not None:
                assert "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}start" not in pg_num.attrib

        footer_instrs: List[str] = []
        for fn in z.namelist():
            if fn.startswith("word/footer") and fn.endswith(".xml"):
                f_root = ET.fromstring(z.read(fn))
                footer_instrs.extend(
                    (i.text or "").strip().upper()
                    for i in f_root.findall(".//w:instrText", NS)
                    if i.text
                )
        assert any("PAGE" in instr for instr in footer_instrs), f"{docx_path.name} missing real PAGE XML field"


@pytest.mark.parametrize(
    "code,name,sem",
    [
        ("PCIT15T", "Machine Learning", "5"),
        ("AEC01T", "Effective Communication", "2"),
    ],
)
def test_all_five_documents_real_page_numbers_and_handbook_toc(
    tmp_path: Path, code: str, name: str, sem: str
) -> None:
    ctx = _make_course_context(code, name, sem)
    specs = [
        ("aap", False, lambda p: fill_aap_template(ctx, p)),
        ("handbook", False, lambda p: fill_handbook_template(ctx, p)),
        ("detailed_syllabus_template", True, lambda p: fill_detailed_syllabus_template(ctx, p)),
        (
            "detailed_syllabus_studio",
            False,
            lambda p: build_studio_detailed_syllabus_docx(
                {
                    "header": {
                        "course_code": code,
                        "course_name": name,
                        "recommended_semester": sem,
                        "vertical": "Core",
                        "ksa_mapping": "Knowledge & Skill",
                    },
                    "confirmed_structure_facts": {
                        "confirmed": True,
                        "course": {"code": code, "title": name, "credits": 3, "theory_hours": 3},
                        "assessment": {"theory": {"isa": 20, "mse": 30, "ese": 50, "total": 100}},
                    },
                    "preamble": f"Preamble for {name}.",
                    "objectives": [f"Objective {i} for {name}" for i in range(1, 4)],
                    "course_outcomes": ctx["course_outcomes"],
                    "modules": ctx["modules"],
                    "learning_outcomes": ctx["learning_outcomes"],
                    "textbooks": ctx["textbooks"],
                    "reference_books": ctx["reference_books"],
                    "online_references": [{"title": "NPTEL Portal", "url": "https://nptel.ac.in"}],
                    "matrices": {},
                    "assessment_criteria": [],
                },
                p,
            ),
        ),
        ("audit", False, lambda p: fill_audit_template(ctx, p)),
        ("question_paper", False, lambda p: fill_question_paper_template(ctx, p)),
    ]

    for doc_kind, first_page_blank, builder in specs:
        docx_path = tmp_path / f"{code}_{doc_kind}.docx"
        builder(docx_path)
        assert docx_path.exists()
        _assert_ooxml_footer_valid(docx_path, expect_first_page_blank=first_page_blank)

        pdf_path = render_docx_to_pdf(docx_path, docx_path.with_suffix(".pdf"), timeout_s=60)
        if pdf_path is None:
            pytest.skip("Neither LibreOffice nor Microsoft Word PDF renderer is available on host")

        pdf = fitz.open(str(pdf_path))
        try:
            assert len(pdf) >= 1
            for page_idx, page in enumerate(pdf, start=1):
                rect = page.rect
                footer_clip = fitz.Rect(0, rect.height * 0.88, rect.width, rect.height)
                footer_txt = " ".join(page.get_text("text", clip=footer_clip).split())
                if first_page_blank and page_idx == 1:
                    assert "Page |" not in footer_txt, f"{docx_path.name} p1 unexpectedly has footer: {footer_txt!r}"
                    continue

                # Extract footer "Page | N" (also tolerate PyMuPDF reading bottom text cleanly)
                m = re.search(r"Page\s*\|\s*(\d+)\b", footer_txt)
                assert m is not None, f"{docx_path.name} page {page_idx} missing 'Page | N' in footer: {footer_txt!r}"
                assert int(m.group(1)) == page_idx, (
                    f"{docx_path.name} page {page_idx} printed Page | {m.group(1)} ({footer_txt!r})"
                )

            if doc_kind == "handbook":
                raw_pages = [re.sub(r"\s+", " ", p.get_text("text")).strip().lower() for p in pdf]
                body_start_0 = next(
                    (i for i, txt in enumerate(raw_pages) if i > 0 and "1. module overview" in txt),
                    3,
                )
                hb_doc = Document(str(docx_path))
                t0 = hb_doc.tables[0]
                for row in t0.rows[1:]:
                    c0 = row.cells[0].text.strip()
                    c1 = row.cells[1].text.strip()
                    title = row.cells[2].text.strip()
                    pg_txt = row.cells[3].text.strip()
                    if not title or not pg_txt.isdigit():
                        continue
                    toc_pg = int(pg_txt)
                    assert body_start_0 + 1 <= toc_pg <= len(pdf), (
                        f"Handbook TOC '{c0 or c1} {title}' page {toc_pg} out of body bounds [{body_start_0+1}..{len(pdf)}]"
                    )
                    body_txt = raw_pages[toc_pg - 1]
                    # Verify heading/title actually appears on that real PDF page
                    m_top = re.match(r"Topic\s+(\d+)", c0 or c1, flags=re.IGNORECASE)
                    if m_top:
                        k = m_top.group(1)
                        assert f"topic {k} :" in body_txt or f"topic {k}:" in body_txt
                    elif title.lower() in ("syllabus", "assessment"):
                        assert ("proportion" in body_txt or "syllabus" in body_txt or "assessment" in body_txt or "theory marks" in body_txt)
                    elif title.lower() in ("lectures", "laboratory session", "private study"):
                        assert ("pedagogic approach" in body_txt or "during these sessions" in body_txt or "private study" in body_txt)
                    elif title.lower().startswith("learning outcomes"):
                        assert "learning outcomes" in body_txt
                    elif title.lower() == "resources":
                        assert "lecturer guide" in body_txt or "resources" in body_txt
                    elif "guidance" in title.lower():
                        assert "guidance" in body_txt
                    else:
                        snippet = re.sub(r"\s+", " ", title).strip().lower()[:22]
                        assert snippet in body_txt, (
                            f"Handbook TOC '{c0 or c1} {title}' -> page {toc_pg}, but '{snippet}' not found on page {toc_pg}"
                        )
        finally:
            pdf.close()
