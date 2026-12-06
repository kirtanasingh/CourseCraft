"""
Tests for Detailed Syllabus Studio parser, hours validation, empty-parse hints,
structure-PDF prerequisites (Sem 1 + PEIT41T), and shared AAP 4.a-4.c resource finder.
"""
from __future__ import annotations

import io
import uuid
from dataclasses import dataclass
from typing import Any
from unittest.mock import patch

import docx
import pymupdf
from fastapi.testclient import TestClient

from main import app
from app.core.database import SessionLocal
from app.core.security import create_access_token
from app.models.user import User
from app.services import aap_section4_verifier as s4v
from app.services import search_service
from app.services.detailed_syllabus_agents import (
    build_header_from_confirmed_facts,
    run_detailed_syllabus_agents,
    verify_resources,
)
from app.services.detailed_syllabus_parser import (
    parse_syllabus_input,
    validate_and_propose_module_hours,
)

client = TestClient(app)


@dataclass
class _FakeHTTPResp:
    status_code: int
    payload: Any = None
    text: str = ""

    def json(self) -> Any:
        return self.payload


def _auth_headers(db):
    user = User(
        id=uuid.uuid4(),
        email=f"ds_parser_{uuid.uuid4().hex[:6]}@vit.edu",
        hashed_password="test-password-hash",
        full_name="Prof. Syllabus Tester",
        department="Information Technology",
        roles=["faculty"],
    )
    db.add(user)
    db.commit()
    token = create_access_token({"sub": str(user.id), "tv": user.token_version})
    return {"Authorization": f"Bearer {token}"}


def test_parse_all_four_layouts_os_and_nlp_plus_header_stripping():
    # Layout 1: Number before Module + en dash + no hours + lowercase topics + header + last-module header leakage
    os_numbered_en_dash = """Course Code: PCIT201 | Course Name: Operating Systems | Credits: 3 | Theory: 2
1. Module 1 \u2013 Overview of Operating System
Introduction, OS structure, OS services, system calls, system programs, OS design and implementation, booting.
2. Module 2 \u2013 Process Management
Process concept, PCB, scheduling queues, context switch, threads.
3. Module 3 \u2013 Memory Management and Storage
Virtual memory, paging, segmentation, page replacement, disk scheduling.
Source: VIT Official Syllabus | Page 1 of 1"""

    p1 = parse_syllabus_input(raw_text=os_numbered_en_dash, course_name="Operating Systems", course_code="PCIT201")
    mods1 = p1["modules"]
    assert len(mods1) == 3
    assert [m["title"] for m in mods1] == [
        "Overview of Operating System",
        "Process Management",
        "Memory Management and Storage",
    ]
    assert "system calls" in [t.lower() for t in mods1[0]["topics"]]
    assert "booting" in [t.lower() for t in mods1[0]["topics"]]
    # Header/footer never leaks into first or last module
    for m in mods1:
        blob = f"{m['title']} {m['content']} {' '.join(m['topics'])}".lower()
        assert "course code" not in blob
        assert "source: vit" not in blob
        assert "page 1 of 1" not in blob

    # No-hours distribution for theory_hours=2 -> 30 hrs proportional to topic counts, "proposed - please confirm"
    val1 = validate_and_propose_module_hours(mods1, theory_hours_per_week=2)
    assert val1["status"] == "proposed"
    assert sum(m["hours"] for m in val1["proposed_modules"]) == 30
    assert all(m["hours_status"] == "proposed - please confirm" for m in val1["proposed_modules"])
    # Module 1 has 7 topics vs 5 each in Modules 2 & 3 -> should receive >= Module 2 hours
    assert val1["proposed_modules"][0]["hours"] >= val1["proposed_modules"][1]["hours"]

    # Layout 2: Roman numerals + Unit + em/en dash + trailing hours variants
    nlp_roman_unit = """Course Name: Natural Language Processing | Credits: 2
Module I \u2013 Text Processing and Morphology (5 hrs)
Tokenization, lemmatization, morphological analysis, regular expressions.
Unit II - Syntactic Parsing [6]
Context-free grammars, CKY parsing, dependency trees, PCFG.
Unit 3: Semantic Representation - 4 Hrs
WordNet, distributional semantics, word embeddings, transformers."""

    p2 = parse_syllabus_input(raw_text=nlp_roman_unit)
    mods2 = p2["modules"]
    assert len(mods2) == 3
    assert [m["module_no"] for m in mods2] == [1, 2, 3]
    assert [m["hours"] for m in mods2] == [5, 6, 4]
    assert mods2[0]["title"] == "Text Processing and Morphology"
    assert mods2[1]["title"] == "Syntactic Parsing"
    assert mods2[2]["title"] == "Semantic Representation"

    # Layout 3: "1) Title", "2. Title", and one-line "Module 3: Title - topic, topic"
    os_mixed_one_line = """1) Processes and Scheduling (5 hrs)
CPU bursts, FCFS, SJF, Round Robin, multilevel queues.
2. Deadlocks [5]
Resource allocation graph, Banker's algorithm, prevention, detection.
Module 3: File Systems and I/O - Directory structure, allocation methods, free-space management, RAID (5 hrs)"""

    p3 = parse_syllabus_input(raw_text=os_mixed_one_line)
    mods3 = p3["modules"]
    assert len(mods3) == 3
    assert mods3[0]["title"] == "Processes and Scheduling" and mods3[0]["hours"] == 5
    assert mods3[1]["title"] == "Deadlocks" and mods3[1]["hours"] == 5
    assert mods3[2]["title"] == "File Systems and I/O" and mods3[2]["hours"] == 5
    assert "Directory structure" in mods3[2]["topics"]

    # Layout 4: Table layout ("Module | Content | Hours") + TXT / DOCX / PDF round-trips
    nlp_table = """Module | Content | Hours
Module 1: NLP Foundations | Tokenization, stemming, lemmatization, edit distance | 5
Module 2: Language Modeling | N-grams, smoothing, perplexity, neural LMs | 5
Module 3: Sequence Tagging | HMM, Viterbi, POS tagging, NER, CRF | 5"""

    p4 = parse_syllabus_input(raw_text=nlp_table)
    mods4 = p4["modules"]
    assert len(mods4) == 3
    assert [m["title"] for m in mods4] == ["NLP Foundations", "Language Modeling", "Sequence Tagging"]
    assert [m["hours"] for m in mods4] == [5, 5, 5]
    assert "lemmatization" in [t.lower() for t in mods4[0]["topics"]]

    # Verify .docx and .pdf files also parse Layout 1 accurately
    d = docx.Document()
    for line in os_numbered_en_dash.splitlines():
        d.add_paragraph(line)
    buf_docx = io.BytesIO()
    d.save(buf_docx)
    p_docx = parse_syllabus_input(file_bytes=buf_docx.getvalue(), filename="os_syllabus.docx")
    assert len(p_docx["modules"]) == 3

    pdf_doc = pymupdf.open()
    page = pdf_doc.new_page()
    page.insert_text((50, 50), os_numbered_en_dash, fontsize=10)
    pdf_bytes = pdf_doc.tobytes()
    pdf_doc.close()
    p_pdf = parse_syllabus_input(file_bytes=pdf_bytes, filename="os_syllabus.pdf")
    assert len(p_pdf["modules"]) == 3


def test_parse_input_endpoint_empty_returns_hint_without_required_30_error():
    db = SessionLocal()
    try:
        headers = _auth_headers(db)
        resp = client.post(
            "/api/detailed-syllabus/parse-input",
            headers=headers,
            data={"raw_text": "Random unstructured prose with no headings at all.", "theory_hours_per_week": "2"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["modules"] == []
        assert data["parse_hint"]
        assert "Random unstructured prose" in data["raw_text_preview"]
        hv = data["hours_validation"]
        assert hv["status"] == "empty"
        assert hv["error"] is None
    finally:
        db.close()


def test_header_prerequisites_and_shared_resources_peit41t_no_faculty_to():
    # Sem 1 -> Prerequisites must be "None", never "Faculty to enter"
    sem1_facts = {
        "confirmed": True,
        "course": {"code": "AEC01T", "title": "Professional Communication", "vertical": "AEC", "preferred_semester": 1, "theory_hours": 2},
        "prerequisites_resolved": {"prerequisites": [], "prerequisite_for": []},
    }
    sem1_hdr = build_header_from_confirmed_facts(sem1_facts)
    assert sem1_hdr["prerequisites"] == "None"
    assert "faculty to" not in str(sem1_hdr).lower()

    # PEIT41T (Sem 8 NLP) with empty prerequisites_resolved -> derives PCIT15T (Machine Learning) from structure index!
    peit41t_facts = {
        "confirmed": True,
        "file_hash": "3a96c7d637313ccfb767bdc5dea70f338fcbe11496b8e776883a176fa3564376",
        "course": {
            "code": "PEIT41T",
            "title": "Natural Language Processing",
            "credits": 2,
            "vertical": "PC_PEC",
            "preferred_semester": 8,
            "theory_hours": 2,
            "practical_hours": 0,
        },
        "paired_lab_course": {
            "code": "PEIT41P",
            "title": "Natural Language Processing Lab",
            "credits": 1,
            "preferred_semester": 8,
            "practical_hours": 2,
        },
        "prerequisites_resolved": {"prerequisites": [], "prerequisite_for": []},
    }
    nlp_mods = [
        {"module_no": 1, "title": "Text Processing and Language Models", "content": "Tokenization, n-grams", "topics": ["Tokenization", "N-grams"], "hours": 15},
        {"module_no": 2, "title": "Neural NLP and Transformers", "content": "Embeddings, sequence models", "topics": ["Word Embeddings", "Transformers"], "hours": 15},
    ]

    # Mock Open Library + Google Books + search_service so no live network call is needed
    def _fake_book_fetch(url: str):
        u = url.lower()
        if "openlibrary.org/search.json" in u:
            return _FakeHTTPResp(200, {
                "docs": [
                    {
                        "title": "Speech and Language Processing",
                        "key": "/works/OL101W",
                        "author_name": ["Daniel Jurafsky", "James H. Martin"],
                        "publisher": ["Pearson"],
                        "first_publish_year": 2023,
                    }
                ]
            })
        if "googleapis.com/books" in u:
            return _FakeHTTPResp(200, {
                "items": [
                    {
                        "volumeInfo": {
                            "title": "Foundations of Statistical Natural Language Processing",
                            "authors": ["Christopher D. Manning", "Hinrich Schütze"],
                            "publisher": "MIT Press",
                            "publishedDate": "1999",
                            "infoLink": "https://books.google.com/books?id=nlp123",
                        },
                        "accessInfo": {"webReaderLink": "https://books.google.com/books/reader?id=nlp123"},
                    }
                ]
            })
        return _FakeHTTPResp(200, text="<html><title>Stanford CS224N NLP</title></html>")

    def _fake_search(query: str, max_results: int = 5, category: str = "general", **kwargs):
        return search_service.SearchResponse(
            results=[{"title": "Stanford CS224N NLP with Deep Learning", "url": "https://web.stanford.edu/class/cs224n/", "content": "Course", "source": "MIT OCW"}],
            provider="fallback:ocw",
            degraded=True,
        )

    # Verify shared book finder produces identical books for Detailed Syllabus & AAP 4.a-4.c
    with (
        patch.object(s4v, "_groq_json", return_value=None),
        patch.object(s4v, "_verify_book_crossref_full", return_value=None),
        patch.object(search_service, "search_web", side_effect=_fake_search),
    ):
        aap_tb, aap_ref, _aap_eb, _ = s4v.verify_and_enrich_books(
            [], [], [], course_name="Natural Language Processing", modules=nlp_mods, allow_network=True, allow_llm=False, fetch_fn=_fake_book_fetch
        )
        ds_out = run_detailed_syllabus_agents(
            confirmed_structure_facts=peit41t_facts,
            modules=nlp_mods,
            program="B.Tech in Information Technology",
            textbooks=[],
            reference_books=[],
            online_references=[],
            allow_llm=False,
            allow_network=False,
        )
        # Exercise shared network verifier directly via verify_resources
        with patch.object(s4v, "verify_and_enrich_books", return_value=(aap_tb, aap_ref, [{"title": "Open NLP E-Book", "url": "https://books.google.com/books?id=nlp123"}], [])):
            res_verified = verify_resources(
                [], [], [], course_name="Natural Language Processing", modules=nlp_mods, allow_network=True, allow_llm=False
            )

    hdr = ds_out["header"]
    assert "PCIT15T" in hdr["prerequisites"] or "Machine Learning" in hdr["prerequisites"]
    assert "PEIT41P" in hdr["prerequisite_for"]
    assert "faculty to" not in str(hdr).lower()
    assert len(res_verified["textbooks"]) >= 1
    assert len(res_verified["reference_books"]) >= 1
    assert len(res_verified["online_references"]) >= 1
    assert res_verified["textbooks"] == aap_tb
    assert res_verified["reference_books"] == aap_ref
