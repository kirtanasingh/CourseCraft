import sys
import uuid
from pathlib import Path

# Setup paths and environment
backend_dir = Path("backend").resolve()
sys.path.insert(0, str(backend_dir))
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8")

from app.core.database import SessionLocal
from app.models.course import Course
from app.models.user import User
from app.models.question_paper import ReferenceMaterial, QuestionPaperWorkflowDraft, QuestionPaper
from app.api.routes.question_paper import (
    get_scoped_reference_materials,
    extract_chunks_from_materials,
    download_question_paper_docx,
    approve_all_questions_endpoint,
)
from app.services.question_paper_service import (
    generate_questions_for_paper,
    get_recent_model_call_logs,
)
from fastapi import HTTPException


def run_full_tests():
    db = SessionLocal()
    try:
        # 1. Course setup with AI course
        ai_course_id = uuid.UUID("ed7fb3ec-3672-4b61-959f-cbc97de06ca6")
        ai_course = db.get(Course, ai_course_id)
        if not ai_course:
            print("AI course not found.")
            return

        user = db.get(User, ai_course.user_id) or db.query(User).first()

        # Ensure OSnotes.pdf is in DB for this course from earlier session
        os_mats = db.query(ReferenceMaterial).filter(
            ReferenceMaterial.course_id == ai_course_id,
            ReferenceMaterial.filename == "OSnotes.pdf"
        ).all()
        print(f"Verified OSnotes.pdf rows in DB from earlier session: {len(os_mats)} rows found.")

        # Find or ensure AI notes material with chunks
        ai_mat = db.query(ReferenceMaterial).filter(
            ReferenceMaterial.course_id == ai_course_id,
            ReferenceMaterial.filename == "AInotes.pdf",
            ReferenceMaterial.chunks.isnot(None)
        ).first()

        if not ai_mat or not ai_mat.chunks:
            print("ERROR: AInotes.pdf chunks not found.")
            return

        # Start a new session with ONLY AInotes.pdf
        new_ai_session_id = f"ai_session_{uuid.uuid4().hex[:8]}"
        draft = db.query(QuestionPaperWorkflowDraft).filter(
            QuestionPaperWorkflowDraft.course_id == ai_course_id,
            QuestionPaperWorkflowDraft.user_id == user.id,
        ).first()

        if not draft:
            draft = QuestionPaperWorkflowDraft(
                user_id=user.id,
                course_id=ai_course_id,
                session_id=new_ai_session_id,
                current_stage="generation",
                uploaded_files=[{"id": str(ai_mat.id), "filename": "AInotes.pdf"}],
            )
            db.add(draft)
        else:
            draft.session_id = new_ai_session_id
            draft.uploaded_files = [{"id": str(ai_mat.id), "filename": "AInotes.pdf"}]
        db.commit()

        # Verify scoped loading
        scoped_mats = get_scoped_reference_materials(db, ai_course_id, user.id, new_ai_session_id)
        scoped_chunks = extract_chunks_from_materials(scoped_mats, session_id=new_ai_session_id)
        print(f"Scoped materials loaded: {[m.filename for m in scoped_mats]} (chunks={len(scoped_chunks)})")
        assert all(m.filename == "AInotes.pdf" for m in scoped_mats), "Old OSnotes.pdf leaked into scoped materials!"

        # Structure settings for VIT standard paper
        vit_structure = {
            "total_marks": 20,
            "questions_config": [
                {
                    "question_number": 1,
                    "choice_rule": "Solve any two (5 marks each)",
                    "marks_per_subquestion": 5,
                    "num_attempt": 2,
                    "sub_questions": [
                        {"sub_letter": "A", "module_no": "1", "subtopic": "Definition of Artificial Intelligence", "co_mapped": "CO1", "bloom_level": "Understand", "category": "30% From Assignments"},
                        {"sub_letter": "B", "module_no": "1", "subtopic": "State Space Search", "co_mapped": "CO1", "bloom_level": "Analyze", "category": "40% Other than Assignments & Advanced"},
                        {"sub_letter": "C", "module_no": "1", "subtopic": "Heuristic Search Techniques", "co_mapped": "CO1", "bloom_level": "Apply", "category": "30% GATE / Thought Provoking"},
                    ],
                },
                {
                    "question_number": 2,
                    "choice_rule": "Solve any one (10 marks each)",
                    "marks_per_subquestion": 10,
                    "num_attempt": 1,
                    "sub_questions": [
                        {"sub_letter": "A", "module_no": "2", "subtopic": "Fuzzy Logic and Membership Functions", "co_mapped": "CO2", "bloom_level": "Apply", "category": "40% Other than Assignments & Advanced"},
                        {"sub_letter": "B", "module_no": "2", "subtopic": "Expert Systems Components", "co_mapped": "CO2", "bloom_level": "Analyze", "category": "30% GATE / Thought Provoking"},
                    ],
                },
            ],
        }

        # Generate full paper
        print("\nGenerating full paper for Artificial Intelligence course...")
        generated_ai = generate_questions_for_paper(
            course_name="Artificial Intelligence",
            settings_dict=vit_structure,
            all_chunks=scoped_chunks,
            session_id=new_ai_session_id,
        )

        print("\n" + "-" * 110)
        print(f"{'Question':<10} | {'Topic':<35} | {'Grounding File':<15} | {'Page':<5} | {'First 80 Chars of Text':<40}")
        print("-" * 110)
        for q in generated_ai:
            label = f"Q{q.get('question_number')}.{q.get('sub_letter')}"
            topic = q.get("subtopic")[:33]
            g_file = str(q.get("source_file"))[:14]
            g_page = str(q.get("source_page"))
            text_80 = q.get("question_text", "").replace("\n", " ")[:80]
            print(f"{label:<10} | {topic:<35} | {g_file:<15} | {g_page:<5} | {text_80:<40}")
        print("-" * 110)

        # Assertions for Section C.1
        for q in generated_ai:
            assert q.get("source_file") == "AInotes.pdf", f"Grounding file mismatch: {q.get('source_file')} != AInotes.pdf"
            assert q.get("status") in ("verified", "generated", "approved"), f"Question status is flagged: {q.get('flag_reason')}"
            assert len(q.get("question_text", "")) >= 20, f"Question text too short or empty: {q.get('question_text')}"
            assert "OSnotes" not in q.get("source_file", ""), "OSnotes leaked into grounding!"
        print("\n>>> TEST C.1 PASSED: Every grounding file is AInotes.pdf; 0 empty questions; no OSnotes leakage.")

        print("\n" + "=" * 80)
        print("SECTION C.2: Repeat with OSnotes.pdf, then Computer Networks")
        print("=" * 80)

        # 2A. Repeat with OSnotes.pdf
        os_mat = [m for m in os_mats if m.chunks and len(m.chunks) > 0][0]
        new_os_session = f"os_session_{uuid.uuid4().hex[:8]}"
        draft.session_id = new_os_session
        draft.uploaded_files = [{"id": str(os_mat.id), "filename": "OSnotes.pdf"}]
        db.commit()

        scoped_os_mats = get_scoped_reference_materials(db, ai_course_id, user.id, new_os_session)
        scoped_os_chunks = extract_chunks_from_materials(scoped_os_mats, session_id=new_os_session)
        print(f"\nScoped OS materials loaded: {[m.filename for m in scoped_os_mats]} (chunks={len(scoped_os_chunks)})")
        assert all(m.filename == "OSnotes.pdf" for m in scoped_os_mats)

        os_structure = {
            "total_marks": 10,
            "questions_config": [
                {
                    "question_number": 1,
                    "choice_rule": "Solve any one (5 marks each)",
                    "marks_per_subquestion": 5,
                    "num_attempt": 1,
                    "sub_questions": [
                        {"sub_letter": "A", "module_no": "1", "subtopic": "Process Management and Scheduling", "co_mapped": "CO1", "bloom_level": "Understand", "category": "General"},
                        {"sub_letter": "B", "module_no": "1", "subtopic": "Operating System Architecture", "co_mapped": "CO1", "bloom_level": "Analyze", "category": "General"},
                    ],
                }
            ],
        }

        print("Generating paper for Operating Systems...")
        generated_os = generate_questions_for_paper(
            course_name="Operating Systems",
            settings_dict=os_structure,
            all_chunks=scoped_os_chunks,
            session_id=new_os_session,
        )

        print("\n" + "-" * 110)
        print(f"{'Question':<10} | {'Topic':<35} | {'Grounding File':<15} | {'Page':<5} | {'First 80 Chars of Text':<40}")
        print("-" * 110)
        for q in generated_os:
            label = f"Q{q.get('question_number')}.{q.get('sub_letter')}"
            topic = q.get("subtopic")[:33]
            g_file = str(q.get("source_file"))[:14]
            g_page = str(q.get("source_page"))
            text_80 = q.get("question_text", "").replace("\n", " ")[:80]
            print(f"{label:<10} | {topic:<35} | {g_file:<15} | {g_page:<5} | {text_80:<40}")
        print("-" * 110)

        for q in generated_os:
            assert q.get("source_file") == "OSnotes.pdf"
            assert len(q.get("question_text", "")) >= 20
        print(">>> TEST C.2 (OSnotes) PASSED: Grounded in OSnotes.pdf.")

        # 2B. Repeat with Computer Networks
        cn_course = db.get(Course, uuid.UUID("565cf5c5-ce16-4c51-9fd1-5ddd0c77a08a"))
        if cn_course:
            cn_user = db.get(User, cn_course.user_id) or user
            cn_mat = db.query(ReferenceMaterial).filter(
                ReferenceMaterial.course_id == cn_course.id,
                ReferenceMaterial.filename == "computer_networks_syllabus.pdf",
                ReferenceMaterial.chunks.isnot(None)
            ).first()

            if cn_mat and cn_mat.chunks:
                cn_session = f"cn_session_{uuid.uuid4().hex[:8]}"
                cn_draft = db.query(QuestionPaperWorkflowDraft).filter(
                    QuestionPaperWorkflowDraft.course_id == cn_course.id,
                    QuestionPaperWorkflowDraft.user_id == cn_user.id,
                ).first()
                if not cn_draft:
                    cn_draft = QuestionPaperWorkflowDraft(
                        user_id=cn_user.id,
                        course_id=cn_course.id,
                        session_id=cn_session,
                        uploaded_files=[{"id": str(cn_mat.id), "filename": cn_mat.filename}],
                    )
                    db.add(cn_draft)
                else:
                    cn_draft.session_id = cn_session
                    cn_draft.uploaded_files = [{"id": str(cn_mat.id), "filename": cn_mat.filename}]
                db.commit()

                scoped_cn_mats = get_scoped_reference_materials(db, cn_course.id, cn_user.id, cn_session)
                scoped_cn_chunks = extract_chunks_from_materials(scoped_cn_mats, session_id=cn_session)
                print(f"\nScoped Computer Networks materials loaded: {[m.filename for m in scoped_cn_mats]} (chunks={len(scoped_cn_chunks)})")

                cn_structure = {
                    "total_marks": 10,
                    "questions_config": [
                        {
                            "question_number": 1,
                            "choice_rule": "Solve any one (5 marks each)",
                            "marks_per_subquestion": 5,
                            "num_attempt": 1,
                            "sub_questions": [
                                {"sub_letter": "A", "module_no": "1", "subtopic": "OSI Reference Model and TCP/IP Architecture", "co_mapped": "CO1", "bloom_level": "Understand", "category": "General"},
                                {"sub_letter": "B", "module_no": "1", "subtopic": "Routing Algorithms and Subnetting", "co_mapped": "CO1", "bloom_level": "Apply", "category": "General"},
                            ],
                        }
                    ],
                }

                print("Generating paper for Computer Networks...")
                generated_cn = generate_questions_for_paper(
                    course_name="Computer Networks",
                    settings_dict=cn_structure,
                    all_chunks=scoped_cn_chunks,
                    session_id=cn_session,
                )

                print("\n" + "-" * 110)
                print(f"{'Question':<10} | {'Topic':<35} | {'Grounding File':<15} | {'Page':<5} | {'First 80 Chars of Text':<40}")
                print("-" * 110)
                for q in generated_cn:
                    label = f"Q{q.get('question_number')}.{q.get('sub_letter')}"
                    topic = q.get("subtopic")[:33]
                    g_file = str(q.get("source_file"))[:14]
                    g_page = str(q.get("source_page"))
                    text_80 = q.get("question_text", "").replace("\n", " ")[:80]
                    print(f"{label:<10} | {topic:<35} | {g_file:<15} | {g_page:<5} | {text_80:<40}")
                print("-" * 110)
                for q in generated_cn:
                    assert q.get("source_file") == cn_mat.filename
                print(">>> TEST C.2 (Computer Networks) PASSED: Grounded in CN materials.")

        print("\n" + "=" * 80)
        print("SECTION C.3: Model-Call Log Table")
        print("=" * 80)
        logs = get_recent_model_call_logs()
        print(f"{'Purpose':<42} | {'Input (Prompt)':<14} | {'Output (Comp)':<14} | {'Finish Reason':<14} | {'Limit':<6}")
        print("-" * 105)
        for log in logs:
            p = log.get("purpose", "")[:40]
            inp = str(log.get("prompt_tokens", 0))
            out = str(log.get("completion_tokens", 0))
            fr = log.get("finish_reason", "")
            lim = str(log.get("limit", 0))
            print(f"{p:<42} | {inp:<14} | {out:<14} | {fr:<14} | {lim:<6}")
        print("-" * 105)

        print("\n" + "=" * 80)
        print("SECTION B.5 VERIFICATION: Approve All Skips Flagged & DOCX Export Blocked")
        print("=" * 80)
        # Create a paper with 1 valid question and 1 flagged question
        test_paper = QuestionPaper(
            course_id=ai_course_id,
            exam_type="MSE-2-TEST",
            exam_date="05/10/2026",
            duration="45 min",
            total_marks=10,
            status="generated",
            questions=[
                {
                    "id": str(uuid.uuid4()),
                    "question_number": 1,
                    "sub_letter": "A",
                    "question_text": "Describe the core search methodology of A* algorithm.",
                    "status": "verified",
                    "needs_faculty_edit": False,
                    "flag_reason": "",
                },
                {
                    "id": str(uuid.uuid4()),
                    "question_number": 1,
                    "sub_letter": "B",
                    "question_text": "[Needs Faculty Input: No source for this topic (Quantum Computing)]",
                    "status": "flagged",
                    "needs_faculty_edit": True,
                    "flag_reason": "No source for this topic",
                },
            ]
        )
        db.add(test_paper)
        db.commit()

        # 1. Test Approve All skips flagged
        approve_res = approve_all_questions_endpoint(ai_course_id, db=db, user=user)
        print(f"Approve All Result: {approve_res}")
        assert approve_res["approved_count"] == 1, "Approve all did not approve the verified question!"
        assert approve_res["skipped_flagged_count"] == 1, "Approve all did not skip the flagged question!"
        print(">>> APPROVE ALL VERIFICATION PASSED: Flagged question skipped successfully.")

        # 2. Test DOCX Export Blocked
        export_blocked = False
        try:
            download_question_paper_docx(ai_course_id, allow_blanks=False, db=db, user=user)
        except HTTPException as he:
            export_blocked = True
            print(f"Export correctly blocked with 400: {he.detail}")

        assert export_blocked, "DOCX Export was not blocked when flagged question remained!"
        print(">>> DOCX EXPORT BLOCK VERIFICATION PASSED: Export strictly blocked while flag remains.")

        # Clean up test paper
        db.delete(test_paper)
        db.commit()

        print("\nALL SUITE TESTS COMPLETED SUCCESSFULLY!")

    finally:
        db.close()


if __name__ == "__main__":
    run_full_tests()
