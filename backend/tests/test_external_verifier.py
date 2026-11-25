"""
Unit tests for external verification service.
Tests valid API responses, invalid URLs, missing keywords, and no-match fallbacks.
All external network calls are mocked with unittest.mock.
"""

from unittest.mock import MagicMock, patch
from datetime import datetime, timezone, timedelta

import pytest

from app.services.external_verifier_service import (
    fetch_url,
    verify_web_resource,
    _reconstruct_openalex_abstract,
    _extract_one_sentence_problem,
    fetch_verified_research_papers,
    verify_book_with_open_library,
    get_verified_companies,
    get_verified_guest_speakers,
    get_verified_competitions,
    get_verified_prerequisites,
    get_verified_real_life_scenarios,
    get_or_create_verified_context,
)


class TestExternalVerifierUnitTests:

    @patch("app.services.external_verifier_service.requests.get")
    def test_fetch_url_success(self, mock_get):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.text = "OK"
        mock_get.return_value = mock_resp

        resp = fetch_url("https://example.com/api", timeout=2.0, retries=1)
        assert resp is not None
        assert resp.status_code == 200

    @patch("app.services.external_verifier_service.requests.get")
    def test_fetch_url_timeout_and_failure(self, mock_get):
        import requests
        mock_get.side_effect = requests.Timeout("Connection timed out")

        resp = fetch_url("https://unreachable-endpoint.org", timeout=0.1, retries=1)
        assert resp is None

    @patch("app.services.external_verifier_service.fetch_url")
    def test_verify_web_resource_valid(self, mock_fetch):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.text = "<html><head><title>Machine Learning Library</title></head><body>Welcome to the machine learning algorithms docs.</body></html>"
        mock_fetch.return_value = mock_resp

        ok, reason, audit = verify_web_resource("https://valid-ml-site.org", required_keywords=["machine learning"])
        assert ok is True
        assert audit["verified"] is True
        assert "Machine Learning Library" in audit["page_title"]

    @patch("app.services.external_verifier_service.fetch_url")
    def test_verify_web_resource_404_invalid(self, mock_fetch):
        mock_resp = MagicMock()
        mock_resp.status_code = 404
        mock_resp.text = "Not Found"
        mock_fetch.return_value = mock_resp

        ok, reason, audit = verify_web_resource("https://invalid-site.org/missing")
        assert ok is False
        assert audit["verified"] is False
        assert "404" in reason

    @patch("app.services.external_verifier_service.fetch_url")
    def test_verify_web_resource_keyword_mismatch(self, mock_fetch):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.text = "<html><title>Cooking Recipes</title><body>Learn how to bake cakes.</body></html>"
        mock_fetch.return_value = mock_resp

        ok, reason, audit = verify_web_resource("https://cooking-site.org", required_keywords=["machine learning", "neural network"])
        assert ok is False
        assert audit["verified"] is False
        assert "None of keywords" in reason

    def test_abstract_reconstruction_and_problem_statement(self):
        inv_index = {
            "We": [0],
            "propose": [1],
            "a": [2],
            "novel": [3],
            "framework": [4],
            "for": [5],
            "supervised": [6],
            "learning": [7],
            "to": [8],
            "prevent": [9],
            "overfitting.": [10],
        }
        text = _reconstruct_openalex_abstract(inv_index)
        assert text == "We propose a novel framework for supervised learning to prevent overfitting."

        stmt = _extract_one_sentence_problem(text, "Supervised Learning Study")
        assert "We propose a novel framework" in stmt
        assert stmt.endswith(".")

    @patch("app.services.external_verifier_service.fetch_url")
    def test_openalex_papers_fetch(self, mock_fetch):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "results": [
                {
                    "title": "A Survey of Supervised Learning Algorithms",
                    "publication_year": 2022,
                    "authorships": [
                        {"author": {"display_name": "Alice Smith"}},
                        {"author": {"display_name": "Bob Jones"}},
                    ],
                    "primary_location": {"source": {"display_name": "IEEE Trans. PAMI"}},
                    "abstract_inverted_index": {
                        "This": [0],
                        "paper": [1],
                        "investigates": [2],
                        "classification": [3],
                        "algorithms": [4],
                        "under": [5],
                        "noisy": [6],
                        "labels.": [7],
                    },
                    "doi": "https://doi.org/10.1109/TPAMI.2022.123456",
                }
            ]
        }
        mock_fetch.return_value = mock_resp

        papers, audits = fetch_verified_research_papers(["supervised learning"], count=1)
        assert len(papers) == 1
        p = papers[0]
        assert p["title"] == "A Survey of Supervised Learning Algorithms"
        assert p["authors"] == "Alice Smith, Bob Jones"
        assert p["published_date"] == "2022"
        assert p["journal"] == "IEEE Trans. PAMI"
        assert "classification algorithms" in p["problem_statement"]
        assert p["available_in_library"] == "NA"

    @patch("app.services.external_verifier_service.fetch_url")
    def test_openlibrary_book_verification_success(self, mock_fetch):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "docs": [
                {
                    "title": "Pattern Recognition and Machine Learning",
                    "author_name": ["Christopher M. Bishop"],
                    "publisher": ["Springer"],
                    "first_publish_year": 2006,
                    "key": "/works/OL123456W",
                }
            ]
        }
        mock_fetch.return_value = mock_resp

        book = verify_book_with_open_library("Pattern Recognition and Machine Learning", "Bishop")
        assert book is not None
        assert "suggested" in book["title"]
        assert book["authors"] == "Christopher M. Bishop"
        assert book["publisher"] == "Springer"
        assert "2006" in book["edition"]

    @patch("app.services.external_verifier_service.fetch_url")
    def test_openlibrary_book_no_match(self, mock_fetch):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"docs": []}
        mock_fetch.return_value = mock_resp

        book = verify_book_with_open_library("NonExistentBookXYZ12345", "UnknownAuthor")
        assert book is None

    @patch("app.services.external_verifier_service.fetch_url")
    def test_wikipedia_guest_speaker_verified(self, mock_fetch):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "title": "Andrew Ng",
            "description": "British-American computer scientist",
            "extract": "Andrew Yan-Tak Ng is a pioneer in machine learning and artificial intelligence education.",
        }
        mock_fetch.return_value = mock_resp

        speakers, audits = get_verified_guest_speakers()
        assert len(speakers) >= 1
        s = speakers[0]
        assert "Andrew Ng" in s["name"]
        assert s["verified"] is True

    def test_prerequisites_and_real_life_scenarios(self):
        ctx = {
            "parsed_syllabus": {
                "prerequisites": [
                    "Data Structures and Algorithms (CE2021)",
                    "Probability and Statistics (SC2041)",
                ]
            }
        }
        prereqs = get_verified_prerequisites(ctx)
        assert len(prereqs) == 2
        assert prereqs[0]["semester"] == "NA"
        assert "CE2021" in prereqs[0]["course_name"]
        assert "Data representation" in prereqs[0]["topics"]

        scenarios = get_verified_real_life_scenarios(ctx)
        assert len(scenarios) == 7
        assert "Email Spam" in scenarios[0]["scenario"]
        assert "Naive Bayes" in scenarios[0]["concept"]
        assert "Q-Learning" in scenarios[5]["concept"]
