"""
Offline regression & quality suite for PEIT41T (Natural Language Processing) AAP fixes:
  1. Books (4.a/4.b/4.c) & Open Library cooldown/retry without Tavily (and no Crossref journal reviews)
  2. Section 4 (4.f-4.p, 4.n Best Practices, 4.j Module Best Available) & 10.A with Tavily quota failure
  3. Bug A: Zero UI hint leak ('Run external verification', 'Review Hub', 'requires source URL') in DOCX
  4. Bug B: Zero 'PEPEPEIT41T', 'PE--', 'PEIT41TP', 'VIIIII' code/roman duplication in DOCX or prefill
  5. Bug C: Practical -> Module/CO mapping ('Lab 3: CYK Parser...' -> M2/CO2, 'Lab 6: LSTM...' -> M5/CO5)
  6. Bug D: Lesson Plan multi-topic phrases, no bare duplicates except '(contd.)', 100% DS topic coverage
"""

import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from docx import Document

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.aap_deterministic_hydrator import (
    build_weekly_lecture_and_lab_plan,
    hydrate_aap_context_deterministically,
    map_item_to_module_and_co,
    score_item_against_modules,
)
from app.services.aap_section4_verifier import (
    _verify_book_crossref_full,
    compute_best_practices_from_universities,
    compute_module_best_resources,
    discover_and_verify_section4_entities,
    reset_unreachable_hosts,
    verify_and_enrich_books,
)
from app.services.document_prefill_service import clean_leak_text
from app.services.generators.aap_generator import fill_aap_template
from app.services.generators.base_generator import (
    _match_practical_to_module,
    deduplicate_course_code,
    format_course_name_with_code,
    generate_consolidated_lesson_plan_data,
    generate_practicals_data,
)
from app.services.grounding_verifier import check_off_domain_pollution


PEIT41T_MODULES = [
    {
        "module_no": 1,
        "title": "Foundations of NLP and Language Modelling",
        "hours": 6,
        "topics": [
            "Language and grammar",
            "stages and challenges of NLP",
            "morphology",
            "tokenization",
            "stemming",
            "lemmatization",
            "n-grams",
            "language model evaluation",
        ],
        "mapped_cos": ["CO1"],
    },
    {
        "module_no": 2,
        "title": "Parsing Techniques and Syntax Modelling",
        "hours": 6,
        "topics": [
            "Top-down and bottom-up parsing",
            "constituency",
            "CYK",
            "PCFG",
            "shift-reduce parsing",
            "predictive parsing",
        ],
        "mapped_cos": ["CO2"],
    },
    {
        "module_no": 3,
        "title": "Part-of-Speech Tagging",
        "hours": 4,
        "topics": [
            "POS tagging concepts",
            "tagging approaches",
            "statistical methods for assigning grammatical categories",
        ],
        "mapped_cos": ["CO3"],
    },
    {
        "module_no": 4,
        "title": "Semantic Analysis",
        "hours": 4,
        "topics": [
            "Word meaning",
            "lexical semantics",
            "word-sense disambiguation",
            "semantic representation",
        ],
        "mapped_cos": ["CO4"],
    },
    {
        "module_no": 5,
        "title": "Neural Language Models and Sequence Learning",
        "hours": 6,
        "topics": [
            "Neural language models",
            "RNN",
            "LSTM",
            "GRU",
            "sequence-to-sequence models",
            "attention and decoding",
        ],
        "mapped_cos": ["CO5"],
    },
    {
        "module_no": 6,
        "title": "NLP Applications",
        "hours": 4,
        "topics": [
            "Information extraction",
            "machine translation",
            "question answering",
            "text classification",
        ],
        "mapped_cos": ["CO6"],
    },
]

PEIT41T_COS = [
    {"co_id": "CO1", "statement": "Explain foundations of NLP, morphology, tokenization, and n-gram models.", "blooms_level": "Understanding"},
    {"co_id": "CO2", "statement": "Apply parsing techniques such as top-down, bottom-up, CYK, and PCFG.", "blooms_level": "Applying"},
    {"co_id": "CO3", "statement": "Apply statistical POS tagging methods to grammatical categories.", "blooms_level": "Applying"},
    {"co_id": "CO4", "statement": "Analyze word meaning and word-sense disambiguation algorithms.", "blooms_level": "Analysing"},
    {"co_id": "CO5", "statement": "Design neural language models using RNN, LSTM, GRU, and attention.", "blooms_level": "Creating"},
    {"co_id": "CO6", "statement": "Evaluate NLP applications including text classification and question answering.", "blooms_level": "Evaluating"},
]

MOD_CO_MAP = {str(i): [f"CO{i}"] for i in range(1, 7)}


def _resp(status: int = 200, *, text: str = "", json_data=None, url: str = ""):
    return SimpleNamespace(
        status_code=status,
        text=text or (json.dumps(json_data) if json_data is not None else ""),
        content=(text or (json.dumps(json_data) if json_data is not None else "")).encode("utf-8"),
        url=url,
        headers={"Content-Type": "application/json" if json_data is not None else "text/html"},
        json=lambda: json_data,
    )


def test_crossref_ignores_journal_book_reviews_and_open_library_recovers():
    reset_unreachable_hosts()

    def stub_fetch(url: str):
        if "api.crossref.org" in url:
            assert "filter=type:book" in url
            return _resp(200, json_data={
                "message": {
                    "items": [
                        {
                            "type": "journal-article",
                            "title": ["Daniel Jurafsky/James H. Martin, Speech and Language Processing"],
                            "author": [{"given": "Ralf", "family": "Klabunde"}],
                            "publisher": "Walter de Gruyter GmbH",
                            "DOI": "10.1515/zfsw.2002.21.1.134",
                            "URL": "https://doi.org/10.1515/zfsw.2002.21.1.134",
                        },
                        {
                            "type": "book",
                            "title": ["Handbook of Natural Language Processing"],
                            "author": [{"given": "Nitin", "family": "Indurkhya"}],
                            "publisher": "Chapman and Hall/CRC",
                            "issued": {"date-parts": [[2010]]},
                            "DOI": "10.1201/9781420085938",
                            "URL": "https://doi.org/10.1201/9781420085938",
                        },
                    ]
                }
            })
        return None

    # Book review is skipped for Jurafsky
    assert _verify_book_crossref_full("Speech and Language Processing", "Jurafsky", fetch_fn=stub_fetch) is None
    # Real Crossref book succeeds
    cr_book = _verify_book_crossref_full("Handbook of Natural Language Processing", "Indurkhya", fetch_fn=stub_fetch)
    assert cr_book is not None and cr_book["publisher"] == "Chapman and Hall/CRC"

    # Full offline book verification without Tavily (OpenLibrary + Crossref + OpenAlex OA + GoogleBooks 429)
    def offline_book_fetch(url: str):
        if "openlibrary.org" in url:
            return _resp(200, json_data={
                "docs": [
                    {
                        "key": "/works/OL76830W",
                        "title": "Speech and Language Processing",
                        "author_name": ["Daniel Jurafsky", "James H. Martin"],
                        "publisher": ["Pearson"],
                        "first_publish_year": 2000,
                        "has_fulltext": True,
                    },
                    {
                        "key": "/works/OL15397351W",
                        "title": "Natural Language Processing with Python",
                        "author_name": ["Steven Bird", "Ewan Klein", "Edward Loper"],
                        "publisher": ["O'Reilly Media"],
                        "first_publish_year": 2009,
                        "has_fulltext": True,
                    },
                ]
            })
        if "googleapis.com/books" in url:
            return _resp(429, json_data={"error": {"code": 429}})
        if "api.crossref.org" in url:
            return _resp(200, json_data={
                "message": {
                    "items": [
                        {
                            "type": "book",
                            "title": ["Handbook of Natural Language Processing"],
                            "author": [{"given": "Nitin", "family": "Indurkhya"}],
                            "publisher": "Chapman and Hall/CRC",
                            "issued": {"date-parts": [[2010]]},
                            "URL": "https://doi.org/10.1201/9781420085938",
                        },
                        {
                            "type": "book",
                            "title": ["Neural Network Methods for Natural Language Processing"],
                            "author": [{"given": "Yoav", "family": "Goldberg"}],
                            "publisher": "Springer International Publishing",
                            "issued": {"date-parts": [[2017]]},
                            "URL": "https://doi.org/10.1007/978-3-031-02165-7",
                        },
                    ]
                }
            })
        if "api.openalex.org" in url:
            return _resp(200, json_data={
                "results": [
                    {
                        "id": "https://openalex.org/W999",
                        "title": "Speech and Language Processing Open Edition",
                        "publication_year": 2024,
                        "authorships": [{"author": {"display_name": "Daniel Jurafsky"}}],
                        "primary_location": {"landing_page_url": "https://web.stanford.edu/~jurafsky/slp3/", "source": {"display_name": "Stanford University"}},
                        "open_access": {"is_oa": True, "oa_url": "https://web.stanford.edu/~jurafsky/slp3/"},
                    }
                ]
            })
        return _resp(404)

    vt, vr, ve, logs = verify_and_enrich_books(
        [
            {"title": "Speech and Language Processing", "authors": "Daniel Jurafsky, James H. Martin"},
            {"title": "Natural Language Processing with Python", "authors": "Steven Bird, Ewan Klein, Edward Loper"},
        ],
        [
            {"title": "Handbook of Natural Language Processing", "authors": "Nitin Indurkhya"},
            {"title": "Neural Network Methods for Natural Language Processing", "authors": "Yoav Goldberg"},
        ],
        [],
        course_name="Natural Language Processing",
        modules=PEIT41T_MODULES,
        allow_network=True,
        allow_llm=False,
        fetch_fn=offline_book_fetch,
    )
    assert len(vt) >= 2 and all(b["authors"] != "Ralf Klabunde" for b in vt)
    assert len(vr) >= 2
    assert len(ve) >= 1


def test_section4_discovery_and_best_practices_without_tavily(monkeypatch):
    monkeypatch.setenv("ALLOW_LIVE_TAVILY", "0")
    monkeypatch.setenv("TESTING", "1")
    from app.services import aap_section4_verifier as verifier

    # Simulate search_web returning free fallback items while Tavily fails/is blocked
    def fake_search(query: str, max_results: int = 5, *, search_depth: str = "basic"):
        ql = query.lower()
        if "hackathon" in ql or "competition" in ql or "sih" in ql:
            return [
                {"title": "SemEval Shared Tasks", "url": "https://semeval.github.io/", "content": "SemEval NLP"},
                {"title": "Smart India Hackathon", "url": "https://sih.gov.in/", "content": "SIH"},
            ]
        if "speaker" in ql or "profile" in ql:
            return [
                {"title": "Dan Jurafsky", "url": "https://nlp.stanford.edu/people/jurafsky/", "content": "Stanford"},
                {"title": "Christopher Manning", "url": "https://nlp.stanford.edu/people/manning/", "content": "Stanford"},
            ]
        if "careers" in ql or "official website" in ql:
            name = query.split()[0].lower()
            return [{"title": f"{name} Official", "url": f"https://www.{name}.com/", "content": name}]
        if "mooc" in ql or "coursera" in ql or "nptel" in ql or "mit" in ql:
            return [
                {"title": "Natural Language Processing Specialization", "url": "https://www.coursera.org/specializations/natural-language-processing", "content": "NLP tokenization LSTM"},
                {"title": "Advanced Natural Language Processing", "url": "https://ocw.mit.edu/courses/6-864-advanced-natural-language-processing/", "content": "MIT OCW NLP parsing"},
            ]
        return [{"title": "MIT OCW NLP", "url": "https://ocw.mit.edu/courses/6-864-advanced-natural-language-processing/", "content": "Natural Language Processing parsing morphology"}]

    monkeypatch.setattr(verifier, "_tavily_search", fake_search)

    def stub_fetch(url: str):
        html_map = {
            "amazon": "<html><title>Amazon Research</title><body>Amazon careers internships placements research in NLP</body></html>",
            "google": "<html><title>Google Research</title><body>Google careers internship placement Natural Language Processing</body></html>",
            "jurafsky": "<html><title>Dan Jurafsky</title><body>Dan Jurafsky Professor Stanford University NLP</body></html>",
            "manning": "<html><title>Christopher Manning</title><body>Christopher Manning Professor Stanford University NLP</body></html>",
            "semeval": "<html><title>SemEval</title><body>SemEval Shared Tasks Natural Language Processing Dates on official site 2026</body></html>",
            "sih.gov.in": "<html><title>Smart India Hackathon</title><body>Smart India Hackathon SIH 2026 official portal</body></html>",
            "kaggle": "<html><title>Kaggle Competitions</title><body>Kaggle Competitions Annual Data Science NLP</body></html>",
            "coursera": "<html><title>Natural Language Processing Specialization</title><body>Natural Language Processing morphology tokenization parsing RNN LSTM 4 weeks certificate Coursera</body></html>",
            "ocw.mit.edu": "<html><title>Advanced Natural Language Processing | MIT OCW</title><body>Natural Language Processing syllabus video lectures assignments projects exams grading readings</body></html>",
        }
        for key, body in html_map.items():
            if key in url.lower():
                return _resp(200, text=body, url=url)
        if "api.openalex.org" in url.lower():
            return _resp(200, json_data={
                "results": [
                    {
                        "title": "Neural Language Processing",
                        "authorships": [
                            {"author": {"display_name": "Dan Jurafsky", "id": "https://nlp.stanford.edu/people/jurafsky/"}, "institutions": [{"display_name": "Stanford University"}]},
                            {"author": {"display_name": "Christopher Manning", "id": "https://nlp.stanford.edu/people/manning/"}, "institutions": [{"display_name": "Stanford University"}]},
                        ],
                    }
                ]
            }, url=url)
        return _resp(200, text="<html><title>Natural Language Processing</title><body>Natural Language Processing morphology tokenization parsing</body></html>", url=url)

    sec4 = discover_and_verify_section4_entities(
        course_name="Natural Language Processing",
        course_code="PEIT41T",
        modules=PEIT41T_MODULES,
        semester_duration={"from_date": "2026-08-06", "to_date": "2026-12-06", "total_weeks": "15"},
        industry_companies=["Amazon", "Google"],
        allow_network=True,
        allow_llm=False,
        fetch_fn=stub_fetch,
    )
    assert len(sec4["companies"]) >= 2
    assert len(sec4["guest_speakers"]) >= 2
    assert all(isinstance(g, dict) for g in sec4["guest_speakers"])
    assert len(sec4["technical_competitions"]) >= 2
    assert len(sec4["mooc_courses"]) >= 2
    assert len(sec4["certifications"]) >= 1
    assert len(sec4["refresher_training"]) >= 1
    assert len(sec4["web_links"]) >= 2
    # 4.n Best Practices must NOT be all '--' when benchmark university pages exist!
    bp_filled = sum(
        1
        for r in sec4["best_practices"]
        for k in ("univ_1", "univ_2", "univ_3")
        if (r.get(k) or {}).get("text") not in (None, "", "--")
    )
    assert bp_filled >= 4

    # 4.j Module Best Available must NOT be all '--'
    mbr = compute_module_best_resources(
        PEIT41T_MODULES,
        [{"title": "Speech and Language Processing", "authors": "Jurafsky", "modules": "1, 2, 5"}],
        [{"title": "Handbook of Natural Language Processing", "authors": "Indurkhya", "modules": "1, 3, 4"}],
        [{"title": "Natural Language Processing with Python", "authors": "Bird", "modules": "1, 6"}],
        [{"paper_name": "Attention in NLP", "url": "https://doi.org/10.1109/tnnls.2020.3019893", "abstract": "neural language models attention lstm"}],
    )
    assert len(mbr) == 6
    assert all(row["textbook"] != "--" and row["reference_book"] != "--" for row in mbr)
    assert any(row["journal"] != "--" and row["e_journal"] == "✔" for row in mbr)


def test_practical_mapping_cyk_and_lstm():
    labs = [
        ("Lab 3: CYK Parser Implementation for Context-Free Grammar", 2, "CO2"),
        ("Lab 6: LSTM Language Model Training on Text Corpus", 5, "CO5"),
        ("Lab 4: POS Tagging with Hidden Markov Models", 3, "CO3"),
        ("Lab 5: Word Sense Disambiguation using Lesk Algorithm", 4, "CO4"),
        ("Lab 7: Text Classification with TF-IDF and Naive Bayes", 6, "CO6"),
    ]
    for title, exp_mod, exp_co in labs:
        m_no, score, all_scores = score_item_against_modules(title, PEIT41T_MODULES, use_embeddings=False)
        co_mod, co_id = map_item_to_module_and_co(title, PEIT41T_MODULES, MOD_CO_MAP, use_embeddings=False)
        base_mod = _match_practical_to_module(title, PEIT41T_MODULES)
        print(f"MAPPING SCORES for '{title}': best=M{m_no}({score}), all={all_scores}")
        assert m_no == exp_mod, f"Expected M{exp_mod} for '{title}', got M{m_no} ({all_scores})"
        assert co_mod == exp_mod and co_id == exp_co
        assert base_mod == exp_mod


def test_lesson_plan_rich_phrases_non_duplicating_and_full_coverage():
    sf = {
        "confirmed": True,
        "course": {"code": "PEIT41T", "title": "Natural Language Processing", "credits": 2, "theory_hours": 2, "tutorial_hours": 0, "practical_hours": 0, "preferred_semester": 8},
        "paired_lab_course": {"code": "PEIT41P", "title": "Natural Language Processing Lab", "credits": 1, "practical_hours": 2},
        "assessment": {"theory": {"isa": 15, "mse": 20, "ese": 40, "total": 75}, "practical": {"isa": 25, "ese": 25, "total": 50}},
    }
    ds = {
        "modules": PEIT41T_MODULES,
        "course_outcomes": PEIT41T_COS,
        "module_co_map": MOD_CO_MAP,
        "practicals": [
            {"sr_no": 1, "title": "Tokenization and Morphological Analysis"},
            {"sr_no": 2, "title": "Bigram Language Model and Perplexity Evaluation"},
            {"sr_no": 3, "title": "CYK Parser Implementation for Context-Free Grammar"},
            {"sr_no": 4, "title": "POS Tagging with Hidden Markov Models"},
            {"sr_no": 5, "title": "Word Sense Disambiguation using Lesk Algorithm"},
            {"sr_no": 6, "title": "LSTM Language Model Training on Text Corpus"},
            {"sr_no": 7, "title": "Text Classification with TF-IDF and Naive Bayes"},
        ],
    }
    plan = build_weekly_lecture_and_lab_plan(sf, ds)
    lecs = plan["weekly_lectures"]
    assert len(lecs) == 15

    # 1. No bare single-acronym topics ('CYK', 'RNN', 'LSTM')
    for row in lecs:
        t = row["topic"].strip()
        assert len(t.split()) >= 3, f"Lesson plan topic too thin: '{t}' in Week {row['week']}"
        assert t.upper() not in ("CYK", "RNN", "LSTM", "PCFG")

    # 2. No identical topic repeated across weeks unless explicitly marked '(contd.)'
    seen_topics: set[str] = set()
    for row in lecs:
        t_low = row["topic"].strip().lower()
        if "(contd.)" not in t_low:
            assert t_low not in seen_topics, f"Duplicate lesson plan topic across weeks: {row['topic']}"
            seen_topics.add(t_low)

    # 3. Every module topic appears at least once across the 15 weeks
    joined_plan = " | ".join(r["topic"].lower() for r in lecs)
    for mod in PEIT41T_MODULES:
        for t in mod["topics"]:
            assert t.lower() in joined_plan, f"Module {mod['module_no']} topic '{t}' missing from lesson plan!"

    # 4. Lab 3 & Lab 6 in weekly_labs map to M2/CO2 and M5/CO5
    labs_by_no = {int(l["lab_no"]): l for l in plan["weekly_labs"]}
    assert labs_by_no[3]["mod"] == "M2" and labs_by_no[3]["co"] == "CO2"
    assert labs_by_no[6]["mod"] == "M5" and labs_by_no[6]["co"] == "CO5"

    # 5. Also verify single comma-separated string stored in DB unpacks completely without dropping trailing items
    ds_single = {
        **ds,
        "modules": [
            {
                "module_no": 1,
                "title": "Foundations of NLP and Language Modelling",
                "hours": 6,
                "topics": ["Language and grammar, stages and challenges of NLP, morphology, tokenization, stemming, lemmatization, n-grams, and language model evaluation"],
                "mapped_cos": ["CO1"],
            }
        ] + PEIT41T_MODULES[1:],
    }
    plan_single = build_weekly_lecture_and_lab_plan(sf, ds_single)
    m1_text = " | ".join(r["topic"].lower() for r in plan_single["weekly_lectures"] if r["mod"] == "M1")
    for expected_sub in ("language and grammar", "stages and challenges of nlp", "n-grams", "language model evaluation"):
        assert expected_sub in m1_text, f"Unpacked M1 lesson plan missed '{expected_sub}'"


def test_code_prefix_idempotency_no_pe_dash_no_ui_leak_in_docx(tmp_path: Path):
    # Bug B unit checks
    assert format_course_name_with_code("Natural Language Processing", "PEIT41T") == "Natural Language Processing (PEIT41T)"
    assert format_course_name_with_code("Natural Language Processing (PEIT41T)", "PEIT41T") == "Natural Language Processing (PEIT41T)"
    assert deduplicate_course_code("PEPEPEIT41T") == "PEIT41T"

    # clean_leak_text must NOT clobber PEIT41T / PEIT41P into PE--
    cleaned = clean_leak_text(
        {"course_code": "PEIT41T", "lab": "PEIT41P", "label": "Natural Language Processing (PEIT41T)"},
        "Natural Language Processing",
        "PEIT41T",
    )
    assert cleaned["course_code"] == "PEIT41T"
    assert cleaned["lab"] == "PEIT41P"
    assert "PE--" not in json.dumps(cleaned)
    assert check_off_domain_pollution("Course PEIT41T Natural Language Processing", "PEIT41T", "Natural Language Processing") == []

    # Generate AAP DOCX with Sem 8 & PEIT41T and EMPTY activity_comparisons (Bug A + Bug B + Bug C + Bug D end-to-end)
    sf = {
        "confirmed": True,
        "course": {"code": "PEIT41T", "title": "Natural Language Processing", "credits": 2, "theory_hours": 2, "tutorial_hours": 0, "practical_hours": 0, "preferred_semester": 8},
        "paired_lab_course": {"code": "PEIT41P", "title": "Natural Language Processing Lab", "credits": 1, "practical_hours": 2},
        "assessment": {"theory": {"isa": 15, "mse": 20, "ese": 40, "total": 75}, "practical": {"isa": 25, "ese": 25, "total": 50}},
    }
    ds = {
        "course_info": {"course_code": "PEIT41T", "course_name": "Natural Language Processing"},
        "modules": PEIT41T_MODULES,
        "course_outcomes": PEIT41T_COS,
        "learning_outcomes": [{"lo_id": f"LO{i}.1", "statement": f"Outcome {i}", "pi_code": f"1.{i}.1", "co_id": f"CO{i}"} for i in range(1, 7)],
        "module_co_map": MOD_CO_MAP,
        "practicals": [
            {"sr_no": 1, "title": "Tokenization and Morphological Analysis"},
            {"sr_no": 2, "title": "Bigram Language Model and Perplexity Evaluation"},
            {"sr_no": 3, "title": "CYK Parser Implementation for Context-Free Grammar"},
            {"sr_no": 4, "title": "POS Tagging with Hidden Markov Models"},
            {"sr_no": 5, "title": "Word Sense Disambiguation using Lesk Algorithm"},
            {"sr_no": 6, "title": "LSTM Language Model Training on Text Corpus"},
            {"sr_no": 7, "title": "Text Classification with TF-IDF and Naive Bayes"},
        ],
        "textbooks": [{"title": "Speech and Language Processing", "authors": "Jurafsky, Martin", "modules": "1, 2, 5"}],
        "reference_books": [{"title": "Handbook of Natural Language Processing", "authors": "Indurkhya", "modules": "1, 3, 4"}],
    }
    ctx = hydrate_aap_context_deterministically(
        confirmed_structure_facts=sf,
        approved_ds_content=ds,
        faculty_details={"faculty_names": "Prof. Meera Iyer"},
        program="B.Tech in Information Technology",
        academic_year="2026-27",
    )
    ctx["activity_comparisons"] = []  # trigger empty 10.A fallback path!

    out_docx = tmp_path / "PEIT41T_test_AAP.docx"
    fill_aap_template(ctx, out_docx)
    doc = Document(str(out_docx))

    all_text = "\n".join([p.text for p in doc.paragraphs] + [c.text for t in doc.tables for r in t.rows for c in r.cells])
    for bad_token in ("PEPE", "PE--", "PEIT41TP", "VIIIII", "Run external verification", "add via Review Hub", "requires source URL"):
        assert bad_token not in all_text, f"Unexpected leaked/duplicated string '{bad_token}' found in DOCX!"

    assert "Natural Language Processing (PEIT41T)" in doc.tables[0].rows[0].cells[1].text
    assert "Sem. VIII" in doc.tables[0].rows[0].cells[1].text
    assert doc.tables[84].rows[1].cells[2].text.strip() == "Natural Language Processing (PEIT41T)"
    assert doc.tables[86].rows[1].cells[2].text.strip() == "Natural Language Processing (PEIT41T)"
    # 4.j must not be all '--'
    t54_non_dash = sum(1 for r in doc.tables[54].rows[2:] for c in r.cells[2:5] if c.text.strip() not in ("", "--"))
    assert t54_non_dash >= 6
    # Table 80 Labs 3 & 6 check (all PBL="Yes" + problem-based titles preserving topic-matched M/CO)
    t80 = doc.tables[80]
    rows_t80 = [(r.cells[2].text.strip(), r.cells[1].text.strip(), r.cells[3].text.strip(), r.cells[6].text.strip()) for r in t80.rows[2:]]
    assert all(pbl == "Yes" for _, _, pbl, _ in rows_t80)
    cyk_row = next((m, co) for t, m, _, co in rows_t80 if "CYK Parser Implementation for Context-Free Grammar" in t)
    lstm_row = next((m, co) for t, m, _, co in rows_t80 if "LSTM Language Model Training on Text Corpus" in t)
    assert cyk_row == ("2", "CO2")
    assert lstm_row == ("5", "CO5")
