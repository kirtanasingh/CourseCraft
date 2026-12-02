import uuid
import pytest
from app.core.database import SessionLocal
from app.models.course import Course
from app.models.user import User
from app.services.section_service import approve_all_document_sections, get_document_section
from app.services.document_prefill_service import prefill_document_sections, compute_section_warnings
from app.api.routes.sections import get_all_documents_approval_status
from app.services.mapping_engine import (
    HOURS_BASED_RULE_CONFIG,
    compute_mapping_strength,
    compute_hours_based_matrices,
)
from app.services.generators.base_generator import get_shared_co_matrices
from app.services.assembly_service import build_context_from_db


ML005_COURSE_ID = uuid.UUID("d3e8ae3a-7f50-42fa-bb29-e7206a8f0ab7")


def test_hours_based_rule_config_thresholds():
    """Verifies that hours-based rule thresholds are configured and configurable."""
    assert HOURS_BASED_RULE_CONFIG["level_3_threshold"] == 40.0
    assert HOURS_BASED_RULE_CONFIG["level_2_threshold"] == 25.0
    assert HOURS_BASED_RULE_CONFIG["level_1_threshold"] == 5.0

    # Test strength computation
    assert compute_mapping_strength(45.0) == 3
    assert compute_mapping_strength(30.0) == 2
    assert compute_mapping_strength(10.0) == 1
    assert compute_mapping_strength(3.0) == "-"
    assert compute_mapping_strength(0.0) == "-"


def test_mapping_auto_approves_and_criteria_filled():
    """Verifies that curriculum mapping section auto-approves with system-auto and criteria filled."""
    db = SessionLocal()
    try:
        course = db.get(Course, ML005_COURSE_ID)
        assert course is not None

        sections = prefill_document_sections(db, course, "mapping")
        assert len(sections) == 1
        m_sec = sections[0]
        assert m_sec.section_key == "curriculum_mapping"
        assert m_sec.status == "approved"
        assert m_sec.approved is True

        content = m_sec.content
        assert isinstance(content, dict)
        derived = content.get("derived") or {}
        assert derived.get("aggregation_mode") == "n_over_N"
        assert derived.get("denominator") == 27
        assert derived.get("co_po_denominator") == 27
        assert derived.get("co_pso_denominator") == 27
        criteria = derived.get("criteria", "")
        assert "CO -> LO -> PI -> PO/PSO" in criteria
        assert content.get("badge") == "Auto-approved"
        assert content.get("approved_by") == "system-auto"

        # Missing PO6, PO7, PO11 must show note and blank '' cells without blocking
        note = derived.get("missing_pis_note", "")
        assert "PO6" in note and "PO7" in note and "PO11" in note
        hb_rule = derived.get("hours_based_rule", {})
        po_summary = hb_rule.get("po_summary", {})
        for p in ["PO6", "PO7", "PO11"]:
            assert po_summary[p]["strength"] == "-"
            assert po_summary[p]["hours"] == 0
            for co_row in (derived.get("co_po_matrix") or {}).values():
                assert co_row[p] == ""
    finally:
        db.close()


def test_approve_all_returns_200_all_documents():
    """Verifies that approve_all succeeds for all 6 document types for ML005."""
    db = SessionLocal()
    try:
        for doc_type in ["mapping", "question_paper", "aap", "detailed_syllabus", "handbook", "audit"]:
            approved_secs = approve_all_document_sections(db, ML005_COURSE_ID, doc_type)
            assert len(approved_secs) > 0
            for s in approved_secs:
                assert s.status == "approved"
                assert s.approved is True
    finally:
        db.close()


def test_gate_state_reaches_5_of_5():
    """Verifies that approval status gate reports 5/5 documents complete and all_5_approved=True."""
    db = SessionLocal()
    try:
        course = db.get(Course, ML005_COURSE_ID)
        user = db.get(User, course.user_id)
        status = get_all_documents_approval_status(ML005_COURSE_ID, db=db, user=user)

        assert status.all_5_approved is True
        assert status.total_approved_documents == 5
        assert status.documents["mapping"].all_approved is True
        assert status.documents["aap"].all_approved is True
        assert status.documents["detailed_syllabus"].all_approved is True
        assert status.documents["handbook"].all_approved is True
        assert status.documents["audit"].all_approved is True
        assert status.documents["question_paper"].all_approved is True
    finally:
        db.close()


def test_question_paper_sample_questions_populated_and_na_free():
    """Verifies that Question Paper Questions section has sample questions grounded in syllabus and 0 warnings."""
    db = SessionLocal()
    try:
        course = db.get(Course, ML005_COURSE_ID)
        sections = prefill_document_sections(db, course, "question_paper")
        q_sec = next(s for s in sections if s.section_key == "questions")
        questions = q_sec.content
        assert isinstance(questions, list)
        assert len(questions) == 15  # 5 questions x 3 sub-questions

        # Check grounding in ML005 syllabus
        for q in questions:
            assert q.get("marks") == 5
            assert q.get("module_no") in ["1", "2", "3", "4", "5", "6", 1, 2, 3, 4, 5, 6]
            assert str(q.get("co_mapped")).startswith("CO")
            assert q.get("bloom_level") in ["Understand", "Analyze", "Apply", "Evaluate", "Remember", "Create"]
            assert len(q.get("question_text", "")) > 20
            # Self-contained: no placeholder jargon
            assert "provided source" not in q.get("question_text", "").lower()
            assert "excerpt" not in q.get("question_text", "").lower()

        # NA-free
        warns = compute_section_warnings(questions)
        assert len(warns) == 0
    finally:
        db.close()


def test_single_source_matrix_consistency():
    """Verifies that AAP, Detailed Syllabus, and Handbook read the single-source fractional n/N matrix."""
    db = SessionLocal()
    try:
        course = db.get(Course, ML005_COURSE_ID)
        context = build_context_from_db(course, [])
        po_dict, pso_dict = get_shared_co_matrices(context)

        # Confirm non-empty fractional n/N matrices with exact denominator integrity
        assert len(po_dict) == 6
        assert len(pso_dict) == 6
        total_po_pts = 0
        denoms = set()
        for co_k, row in po_dict.items():
            assert row["PO6"] == ""
            assert row["PO7"] == ""
            assert row["PO11"] == ""
            for val in row.values():
                if "/" in val:
                    n_s, d_s = val.split("/")
                    total_po_pts += int(n_s)
                    denoms.add(int(d_s))
        assert len(denoms) == 1
        assert next(iter(denoms)) == 27
        assert total_po_pts >= 27
        # Confirm CO-PSO uses 3 PSOs and the same denominator (27 = total LOs)
        for row in pso_dict.values():
            assert list(row.keys()) == ["PSO1", "PSO2", "PSO3"]
        pso_denoms = {
            int(val.split("/")[1])
            for row in pso_dict.values()
            for val in row.values()
            if "/" in val
        }
        assert pso_denoms == {27}
    finally:
        db.close()
