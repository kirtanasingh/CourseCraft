"""
Regression & leak tests for AAP Sections 4.d, 4.e, 4.i, and 4.k across
PEIT29T (Probabilistic Graphical Model), PEIT41T (NLP), and PCIT15T (Machine Learning).
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any, Dict, List
from unittest.mock import MagicMock

import docx
import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from app.services.aap_deterministic_hydrator import hydrate_aap_context_deterministically
from app.services.aap_section4_verifier import (
    evaluate_university_courses_overlap,
    fetch_and_verify_papers_strict,
    generate_student_problem_statement,
)
from app.services.generators.aap_generator import fill_aap_template
from app.services.resource_registry import classify_course_domains, resolve_registry_resources_for_course


PGM_MODULES = [
    {"module_no": 1, "title": "Bayesian Networks", "hours": 6, "topics": ["Directed Graphical Models", "d-separation", "Conditional Independence"]},
    {"module_no": 2, "title": "Markov Random Fields", "hours": 6, "topics": ["Undirected Graphical Models", "Factor Graphs", "Hammersley-Clifford theorem"]},
    {"module_no": 3, "title": "Exact Inference", "hours": 6, "topics": ["Variable Elimination", "Sum-Product Belief Propagation", "Junction Tree Algorithm"]},
    {"module_no": 4, "title": "Approximate Inference", "hours": 6, "topics": ["Variational Inference", "Mean Field Approximation", "MCMC Gibbs Sampling"]},
    {"module_no": 5, "title": "Learning in Graphical Models", "hours": 6, "topics": ["Maximum Likelihood Estimation", "Expectation Maximization EM", "Chow-Liu Structure Learning"]},
]

NLP_MODULES = [
    {"module_no": 1, "title": "Introduction to NLP & Language Modeling", "hours": 6, "topics": ["Morphology", "N-gram language models", "Smoothing"]},
    {"module_no": 2, "title": "Word Embeddings & Vector Semantics", "hours": 6, "topics": ["Word2Vec", "GloVe", "TF-IDF"]},
    {"module_no": 3, "title": "Syntactic Parsing & POS Tagging", "hours": 6, "topics": ["HMM tagging", "PCFG parsing", "Dependency parsing"]},
    {"module_no": 4, "title": "Neural Networks & Transformers for NLP", "hours": 6, "topics": ["Seq2Seq", "Attention", "BERT Transformers"]},
    {"module_no": 5, "title": "Machine Translation, Question Answering & Summarization", "hours": 6, "topics": ["Sentiment analysis", "Text summarization", "Machine translation"]},
]

ML_MODULES = [
    {"module_no": 1, "title": "Foundations of Machine Learning", "hours": 6, "topics": ["Supervised learning", "Bias-variance tradeoff", "Gradient descent"]},
    {"module_no": 2, "title": "Regression & Classification", "hours": 6, "topics": ["Linear regression", "Logistic regression", "Decision trees"]},
    {"module_no": 3, "title": "SVM & Ensemble Learning", "hours": 6, "topics": ["Support vector machines", "Random forests", "Gradient boosting"]},
    {"module_no": 4, "title": "Unsupervised Learning", "hours": 6, "topics": ["K-means clustering", "PCA dimensionality reduction", "Hierarchical clustering"]},
    {"module_no": 5, "title": "Neural Networks & RL", "hours": 6, "topics": ["Multilayer perceptron", "Backpropagation", "Markov decision processes"]},
]

BANNED_LEAKS = (
    "course materials",
    "view source paper",
    "view paper (doi)",
    "analyze and apply insights",
    "analyze and implement key",
    "analyze and apply key",
    "partial match",
    "core syllabus concepts",
    "mit eecs faculty",
    "dates on official site",
    "application to.",
)


def _mock_resp(status: int = 200, *, text: str = "", json_data: Any = None, url: str = "") -> MagicMock:
    r = MagicMock()
    r.status_code = status
    r.text = text
    r.url = url
    if json_data is not None:
        r.json.return_value = json_data
    return r


def _table_hyperlinks(tbl) -> List[tuple[str, str]]:
    ns_w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    ns_r = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    out: List[tuple[str, str]] = []
    part = tbl._parent.part
    for h in tbl._element.findall(f".//{{{ns_w}}}hyperlink"):
        rid = h.attrib.get(f"{{{ns_r}}}id")
        txt = "".join(t.text or "" for t in h.findall(f".//{{{ns_w}}}t"))
        target = part.rels[rid].target_ref if rid and rid in part.rels else ""
        out.append((txt, target))
    return out


def test_problem_statement_bans_templates_and_mid_sentence_cutoffs():
    long_abstract = (
        "Variational inference in probabilistic graphical models often suffers from intractable normalizing constants "
        "when conditioning on sparse structured observations with complex latent dependencies across factor graphs, "
        "leading to slow convergence and biased posterior variance estimates in real-world deployment across clinical settings."
    )
    stmt = generate_student_problem_statement(
        long_abstract,
        "Variational Inference for Factor Graphs",
        "Probabilistic Graphical Model",
        allow_llm=False,
    )
    assert len(stmt.split()) <= 30
    assert stmt.endswith(".")
    low = stmt.lower()
    for banned in BANNED_LEAKS:
        assert banned not in low, f"Banned fragment leaked: {banned} in {stmt}"
    assert not re.search(r"\b(regarding|to|of|for|in|with)\.$", low)


def test_fetch_papers_strict_rejects_pre_2022_theses_and_403_dois():
    def stub_fetch(url: str):
        if "api.openalex.org/sources/" in url:
            return _mock_resp(200, json_data={"homepage_url": "https://jmlr.org/tmlr/"}, url=url)
        if "api.openalex.org/works" in url:
            return _mock_resp(200, json_data={
                "results": [
                    {
                        "title": "Old 2020 Paper on Bayesian Networks and Graphical Models",
                        "publication_year": 2020,
                        "publication_date": "2020-05-01",
                        "type": "article",
                        "doi": "https://doi.org/10.1000/old2020",
                        "cited_by_count": 500,
                        "primary_location": {"source": {"display_name": "JMLR", "type": "journal", "homepage_url": "https://jmlr.org"}},
                        "authorships": [{"author": {"display_name": "Old Author"}}],
                        "abstract_inverted_index": {"bayesian": [0], "networks": [1], "variational": [2], "inference": [3], "graphical": [4], "models": [5]},
                    },
                    {
                        "title": "PhD Thesis on Markov Random Fields and Variable Elimination",
                        "publication_year": 2024,
                        "publication_date": "2024-02-01",
                        "type": "dissertation",
                        "doi": "https://doi.org/10.1000/thesis2024",
                        "cited_by_count": 50,
                        "primary_location": {"source": {"display_name": "MIT DSpace", "type": "repository"}},
                        "authorships": [{"author": {"display_name": "Student Author"}}],
                        "abstract_inverted_index": {"markov": [0], "random": [1], "fields": [2], "variable": [3], "elimination": [4]},
                    },
                    {
                        "title": "Paywalled 403 Variational Inference and Bayesian Networks Study",
                        "publication_year": 2024,
                        "publication_date": "2024-03-01",
                        "type": "article",
                        "doi": "https://doi.org/10.1000/paywall403",
                        "cited_by_count": 120,
                        "primary_location": {"source": {"display_name": "ACM Surveys", "type": "journal", "homepage_url": "https://csur.acm.org/"}},
                        "authorships": [{"author": {"display_name": "Pay Author"}}],
                        "abstract_inverted_index": {"variational": [0], "inference": [1], "bayesian": [2], "networks": [3], "graphical": [4], "models": [5]},
                    },
                    {
                        "title": "Variational Inference and Markov Random Fields for Structure Learning",
                        "publication_year": 2024,
                        "publication_date": "2024-06-15",
                        "type": "article",
                        "doi": "https://doi.org/10.1000/ok2024",
                        "cited_by_count": 88,
                        "primary_location": {"source": {"id": "https://openalex.org/S123", "display_name": "TMLR", "type": "journal"}},
                        "authorships": [
                            {"author": {"display_name": "Alice Smith"}, "institutions": [{"display_name": "University of Oxford"}]},
                            {"author": {"display_name": "Bob Jones"}},
                            {"author": {"display_name": "Carol Lee"}},
                            {"author": {"display_name": "Dan Wu"}},
                        ],
                        "abstract_inverted_index": {
                            "variational": [0], "inference": [1], "and": [2], "markov": [3], "random": [4], "fields": [5],
                            "improve": [6], "structure": [7], "learning": [8], "in": [9], "bayesian": [10], "networks": [11],
                        },
                    },
                ]
            }, url=url)
        if "paywall403" in url:
            return _mock_resp(403, url=url)
        if "ok2024" in url:
            return _mock_resp(200, text="<html>Variational Inference Paper</html>", url="https://openreview.net/ok2024")
        if "crossref.org" in url or "arxiv.org" in url:
            return _mock_resp(200, json_data={"message": {"items": []}}, text="<feed></feed>", url=url)
        return _mock_resp(404, url=url)

    papers, stmts, _ = fetch_and_verify_papers_strict(
        course_name="Probabilistic Graphical Model",
        modules=PGM_MODULES,
        existing_papers=[{"title": "Stale 2019 Paper", "year": "2019", "url": "https://doi.org/10.1000/stale"}],
        count=5,
        allow_network=True,
        allow_llm=False,
        fetch_fn=stub_fetch,
    )
    assert len(papers) == 1
    p = papers[0]
    assert int(p["year"]) >= 2022
    assert p["authors"] == "Alice Smith, Bob Jones et al. (University of Oxford)"
    assert p["published_date"] == "15 Jun 2024"
    assert p["journal"] == "TMLR"
    assert p["journal_url"] == "https://jmlr.org/tmlr/"
    assert p["topic_score"] >= 2
    assert stmts[0]["statement"] == p["problem_statement"]
    assert len(p["problem_statement"].split()) <= 30


def test_evaluate_4k_strict_50pct_rejects_partial_fallback():
    cands = [
        {
            "university": "Weak University",
            "course_name": "Unrelated Linear Algebra",
            "faculty": "MIT EECS Faculty",
            "url": "https://weak.edu/course",
            "_prefetched_syllabus_text": "Eigenvalues, eigenvectors, determinants, matrix rank, orthogonality.",
        },
        {
            "university": "Stanford University",
            "course_name": "CS 228: Probabilistic Graphical Models",
            "faculty": "Prof. Stefano Ermon",
            "date_of_delivery": "Winter 2017-2018",
            "url": "https://cs.stanford.edu/~ermon/cs228/",
            "_prefetched_syllabus_text": (
                "Instructor: Stefano Ermon. Winter 2017-2018.\n"
                "Bayesian networks and Directed Graphical Models with d-separation and Conditional Independence.\n"
                "Markov random fields, Undirected Graphical Models, Factor Graphs, Hammersley-Clifford theorem.\n"
                "Exact inference: Variable Elimination, Sum-Product Belief Propagation, Junction Tree Algorithm.\n"
                "Approximate inference: Variational Inference, Mean Field Approximation, MCMC Gibbs Sampling.\n"
                "Structure learning: Maximum Likelihood Estimation, Expectation Maximization EM, Chow-Liu."
            ),
        },
    ]
    inc, audit, _ = evaluate_university_courses_overlap(cands, PGM_MODULES, allow_llm=False, use_embeddings=False)
    assert len(inc) == 1
    assert inc[0]["university"] == "Stanford University"
    assert inc[0]["overlap_pct"] > 50.0
    assert inc[0]["date_of_delivery"] == "Winter 2017-2018"
    assert "content match" in inc[0]["remarks"].lower()
    assert "partial match" not in inc[0]["remarks"].lower()
    assert audit[0]["included"] is False and audit[0]["overlap_pct"] <= 50.0


@pytest.mark.parametrize(
    "code,title,mods,expected_domain",
    [
        ("PEIT29T", "Probabilistic Graphical Model", PGM_MODULES, "probabilistic_graphical_models"),
        ("PEIT41T", "Natural Language Processing", NLP_MODULES, "nlp"),
        ("PCIT15T", "Machine Learning", ML_MODULES, "machine_learning"),
    ],
)
def test_three_courses_offline_aap_docx_4dik_zero_leaks(tmp_path: Path, code: str, title: str, mods: List[Dict[str, Any]], expected_domain: str):
    tags = classify_course_domains(title, modules=mods, course_code=code, allow_llm=False)
    assert tags[0] == expected_domain

    reg = resolve_registry_resources_for_course(
        course_name=title,
        course_code=code,
        modules=mods,
        allow_network=False,
        allow_llm=False,
    )
    assert len(reg["research_papers"]) == 5
    for p in reg["research_papers"]:
        assert int(p["year"]) >= 2022
        assert p.get("journal_url")

    sf = {"confirmed": True, "course": {"code": code, "title": title, "theory_hours": 3, "credits": 3, "preferred_semester": 6}}
    ds = {"header": {"course_code": code, "course_name": title}, "modules": mods, "course_outcomes": [{"co_id": "CO1", "statement": "Apply concepts"}]}
    ctx = hydrate_aap_context_deterministically(
        confirmed_structure_facts=sf,
        approved_ds_content=ds,
        faculty_details={},
        program="B.Tech IT",
        academic_year="2026-27",
    )
    for k, v in reg.items():
        if v:
            ctx[k] = v
    if reg.get("reference_books"):
        ctx["references"] = reg["reference_books"]

    out_doc = tmp_path / f"{code}_4dik.docx"
    fill_aap_template(ctx, out_doc)
    d = docx.Document(str(out_doc))

    # Check Tables 42 (4.d), 44 (4.e), 52 (4.i), 56 (4.k) for links, values, and zero banned phrases
    for ti in (42, 44, 52, 56):
        tbl_txt = "\n".join(c.text for row in d.tables[ti].rows for c in row.cells).lower()
        for banned in BANNED_LEAKS:
            assert banned not in tbl_txt, f"{code} Table {ti} leaked '{banned}'"

    # 4.d links on Col 0 (Title) and Col 3 (Journal)
    links_42 = _table_hyperlinks(d.tables[42])
    assert len(links_42) >= 10  # 5 titles + 5 journals
    for ltxt, _ in links_42:
        assert "view source paper" not in ltxt.lower()
        assert "view paper" not in ltxt.lower()

    # 4.i links: Col 3 exchange link display text must be a URL, never "Course Materials"
    links_52 = _table_hyperlinks(d.tables[52])
    assert any(ltxt.startswith("https://") or ltxt.startswith("http://") for ltxt, _ in links_52)
    for r in d.tables[52].rows[2:]:
        assert "mit eecs faculty" not in r.cells[2].text.lower()
        assert r.cells[3].text.strip().startswith("http")

    # 4.k strictly > 50% with visible clickable Source URL
    t56_rows = d.tables[56].rows[1:]
    assert len(t56_rows) >= 2
    for r in t56_rows:
        rem = r.cells[4].text.strip()
        assert "content match" in rem.lower()
        assert "source: http" in rem.lower()
        assert float(rem.split("%")[0]) > 50.0
    links_56 = _table_hyperlinks(d.tables[56])
    assert any(ltxt.startswith("http") for ltxt, _ in links_56)
