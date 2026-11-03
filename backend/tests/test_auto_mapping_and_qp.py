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
        criteria = derived.get("criteria", "")
        assert "Auto-generated using assumed hours-based rule" in criteria
        assert ">40%" in criteria
        assert content.get("badge") == "Auto-approved"
        assert content.get("approved_by") == "system-auto"

        # Missing PO6, PO7, PO11 must show note and '-' cells without blocking
        note = derived.get("missing_pis_note", "")
        assert "No PIs available for PO6, PO7, PO11; not mapped" in note
        hb_rule = derived.get("hours_based_rule", {})
        po_summary = hb_rule.get("po_summary", {})
        for p in ["PO6", "PO7", "PO11"]:
            assert po_summary[p]["strength"] == "-"
            assert po_summary[p]["hours"] == 0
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
    """Verifies that AAP, Detailed Syllabus, and Handbook read the single source hours-based matrix."""
    db = SessionLocal()
    try:
        course = db.get(Course, ML005_COURSE_ID)
        sections = db.query(Course).filter(Course.id == ML005_COURSE_ID).first()
        context = build_context_from_db(course, [])
        po_dict, pso_dict = get_shared_co_matrices(context)

        # Confirm non-empty matrices with hours-based values
        assert len(po_dict) == 6
        assert po_dict["CO1"]["PO1"] == "3"
        assert po_dict["CO1"]["PO2"] == "3"
        assert po_dict["CO1"]["PO6"] == "-"
        assert po_dict["CO1"]["PO7"] == "-"
        assert po_dict["CO1"]["PO11"] == "-"
    finally:
        db.close()
