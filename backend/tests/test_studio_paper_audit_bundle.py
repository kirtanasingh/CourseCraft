"""
Studio Question Paper + Live Audit Bundle Tests:
1. Live Audit matches current saved paper DOCX (questions, marks, CO, Bloom, module).
2. Stale `paper.audit_data` is ignored: editing a question immediately updates Audit DOCX & ZIP bundle.
3. Audit DOCX header states paper name, version, and generation timestamp; uses real CO statements
   from the approved Detailed Syllabus (no placeholders).
4. Automated Findings detect: CO never assessed, total marks mismatch, modules outside exam window,
   and unbalanced Bloom distribution.
5. Async start -> poll -> download ZIP bundle delivers exact filenames:
   <CourseCode>_<PaperName>_Question_Paper.docx and <CourseCode>_<PaperName>_Question_Paper_Audit.docx.
"""
from __future__ import annotations

import io
import time
import uuid
import zipfile
from docx import Document
from fastapi.testclient import TestClient

from main import app
from app.core.database import SessionLocal
from app.core.security import create_access_token
from app.models.course import Course
from app.models.detailed_syllabus import DetailedSyllabus
from app.models.question_paper import QuestionPaper
from app.models.user import User

client = TestClient(app)


def _docx_all_text(raw_bytes: bytes) -> tuple[Document, str]:
    doc = Document(io.BytesIO(raw_bytes))
    chunks = [p.text for p in doc.paragraphs if p.text]
    for tbl in doc.tables:
        for row in tbl.rows:
            for cell in row.cells:
                chunks.append(cell.text)
    for sec in doc.sections:
        for p in sec.header.paragraphs:
            if p.text:
                chunks.append(p.text)
        for tbl in sec.header.tables:
            for row in tbl.rows:
                for cell in row.cells:
                    chunks.append(cell.text)
    return doc, "\n".join(chunks)


def _extract_audit_part_b_rows(doc: Document) -> list[dict]:
    """Extracts question sub-rows from Audit Table 3 (Part B)."""
    t3 = doc.tables[3]
    out = []
    for row in t3.rows[4:]:
        cells = row.cells
        if len(cells) >= 10:
            sub = cells[0].text.strip()
            qtxt = cells[2].text.strip()
            # Header/spacer rows merge cells; skip them
            if sub and not sub.startswith("Q.") and qtxt and sub != qtxt:
                out.append({
                    "sub_letter": sub,
                    "module_no": cells[1].text.strip(),
                    "question_text": qtxt,
                    "co_mapped": cells[3].text.strip(),
                    "bloom_level": cells[4].text.strip(),
                    "marks": cells[8].text.strip(),
                })
    return out


def _extract_paper_questions(doc: Document) -> list[dict]:
    """Extracts sub-questions from Question Paper Table 1."""
    t1 = doc.tables[1]
    out = []
    for row in t1.rows:
        cells = row.cells
        if len(cells) >= 4:
            qno = cells[0].text.strip()
            sub = cells[1].text.strip()
            qtxt = cells[2].text.strip()
            co = cells[3].text.strip()
            if not qno and sub in ("A", "B", "C", "D", "a", "b", "c", "d") and qtxt:
                out.append({"sub_letter": sub, "question_text": qtxt, "co_mapped": co})
    return out


def _seed_course_ds_and_paper(db):
    owner = User(
        id=uuid.uuid4(),
        email=f"qp_studio_{uuid.uuid4().hex[:6]}@vit.edu",
        hashed_password="x",
        full_name="Prof. Rajesh Kulkarni",
        department="Information Technology",
        roles=["faculty"],
        token_version=1,
    )
    db.add(owner)
    db.flush()

    course = Course(
        id=uuid.uuid4(),
        user_id=owner.id,
        course_code="IT702",
        course_name="Distributed Cloud Systems",
        semester="7",
        department="Information Technology",
        program="B.Tech Information Technology",
        teaching_hours=45,
        credits=3,
        context_snapshot={
            "course": {
                "course_code": "IT702",
                "course_name": "Distributed Cloud Systems",
                "semester": "7",
                "department": "Information Technology",
            },
            # Intentionally incomplete snapshot COs so test proves approved DS COs take precedence
            "course_outcomes": [
                {"co_id": "CO1", "statement": "Faculty to enter CO1"},
            ],
        },
    )
    db.add(course)
    db.flush()

    ds = DetailedSyllabus(
        id=uuid.uuid4(),
        user_id=owner.id,
        course_id=course.id,
        title="IT702 Approved Detailed Syllabus",
        version=2,
        status="approved",
        content={
            "course_outcomes": [
                {"co_id": "CO1", "statement": "Explain distributed consensus and logical clock ordering."},
                {"co_id": "CO2", "statement": "Design fault-tolerant replicated cloud storage architectures."},
                {"co_id": "CO3", "statement": "Evaluate serverless autoscaling policies under burst workloads."},
            ],
        },
    )
    db.add(ds)
    db.flush()

    questions = [
        {
            "id": "q1a",
            "question_number": 1,
            "sub_letter": "A",
            "choice_rule": "Solve any two (5 marks each)",
            "question_text": "Define Lamport logical clocks and total ordering of events.",
            "module_no": "1",
            "co_mapped": "CO1",
            "bloom_level": "Remember",
            "category": "30% From Assignments",
            "marks": 5,
            "status": "approved",
        },
        {
            "id": "q1b",
            "question_number": 1,
            "sub_letter": "B",
            "choice_rule": "Solve any two (5 marks each)",
            "question_text": "Illustrate Raft leader election across five nodes with split vote recovery.",
            "module_no": "1",
            "co_mapped": "CO1",
            "bloom_level": "Understand",
            "category": "40% Other than Assignments & Advanced",
            "marks": 5,
            "status": "approved",
        },
        {
            "id": "q1c",
            "question_number": 1,
            "sub_letter": "C",
            "choice_rule": "Solve any two (5 marks each)",
            "question_text": "Contrast vector clocks with physical timestamps in distributed logging.",
            "module_no": "2",
            "co_mapped": "CO2",
            "bloom_level": "Understand",
            "category": "30% GATE / Thought Provoking",
            "marks": 5,
            "status": "approved",
        },
        {
            "id": "q2a",
            "question_number": 2,
            "sub_letter": "A",
            "choice_rule": "Attempt all (5 marks each)",
            "question_text": "Describe consistent hashing ring rebalancing when storage nodes fail.",
            "module_no": "2",
            "co_mapped": "CO2",
            "bloom_level": "Understand",
            "category": "40% Other than Assignments & Advanced",
            "marks": 5,
            "status": "approved",
        },
        {
            "id": "q2b",
            "question_number": 2,
            "sub_letter": "B",
            "choice_rule": "Attempt all (5 marks each)",
            "question_text": "Summarize quorum read and write tuning in dynamo-style key-value stores.",
            "module_no": "2",
            "co_mapped": "CO2",
            "bloom_level": "Remember",
            "category": "30% From Assignments",
            "marks": 5,
            "status": "approved",
        },
    ]

    paper = QuestionPaper(
        id=uuid.uuid4(),
        user_id=owner.id,
        course_id=course.id,
        title="MSE2 Custom Midsem",
        exam_type="MSE-2",
        exam_date="14/10/2026",
        duration="45 min",
        total_marks=20,
        version=2,
        status="finalized",
        structure_settings={
            "paper_details": {
                "subject": "Distributed Cloud Systems",
                "course_code": "IT702",
                "department": "Information Technology",
                "semester": "7",
                "exam_type": "MSE-2",
                "exam_date": "14/10/2026",
                "duration": "45 min",
                "total_marks": 20,
            },
            "modules_config": [
                {"id": "1", "name": "Consensus & Clocks", "target_marks": 10},
                {"id": "2", "name": "Replication & Storage", "target_marks": 10},
            ],
            "questions_config": [
                {"question_number": 1, "attempt_rule": "solve_any", "choice_rule": "Solve any two (5 marks each)"},
                {"question_number": 2, "attempt_rule": "attempt_all", "choice_rule": "Attempt all (5 marks each)"},
            ],
        },
        questions=questions,
        # Intentionally inject stale audit_data to prove live download never trusts stale snapshots
        audit_data={
            "question_rows": [
                {
                    "question_number": 99,
                    "sub_letter": "Z",
                    "unit": "6",
                    "question_text": "STALE_AUDIT_SNAPSHOT_QUESTION_SHOULD_NOT_APPEAR",
                    "co_mapped": "CO6",
                    "bloom_level": "Create",
                    "marks": 99,
                }
            ]
        },
    )
    db.add(paper)
    db.commit()
    return owner, course, paper


def test_live_audit_fixes_stale_data_includes_findings_and_async_zip_bundle():
    db = SessionLocal()
    try:
        owner, course, paper = _seed_course_ds_and_paper(db)
        token = create_access_token(data={"sub": str(owner.id), "tv": owner.token_version})
        headers = {"Authorization": f"Bearer {token}"}

        # 1. Edit a question: change text, bump marks (causes marks mismatch vs 20), move to Module 5 (outside [1,2] window)
        edit_resp = client.put(
            f"/api/question-papers/{paper.id}/questions/q2b",
            json={
                "question_text": "UPDATED_QUESTION: Evaluate quorum latency trade-offs across geo-replicated clusters.",
                "marks": 8,
                "module_no": "5",
                "co_mapped": "CO2",
                "bloom_level": "Remember",
            },
            headers=headers,
        )
        assert edit_resp.status_code == 200, edit_resp.text

        # 2. Download standalone live Audit DOCX right after edit (without re-clicking Finalize)
        audit_resp = client.get(f"/api/question-papers/{paper.id}/download-audit", headers=headers)
        assert audit_resp.status_code == 200, audit_resp.text
        audit_doc, audit_text = _docx_all_text(audit_resp.content)

        # Must NOT contain stale question row
        assert "STALE_AUDIT_SNAPSHOT_QUESTION_SHOULD_NOT_APPEAR" not in audit_text
        # Must contain live edited question, updated marks, and module 5
        assert "UPDATED_QUESTION: Evaluate quorum latency trade-offs" in audit_text
        part_b_rows = _extract_audit_part_b_rows(audit_doc)
        assert len(part_b_rows) == 5
        q2b_audit = next(r for r in part_b_rows if r["sub_letter"] == "B" and "UPDATED_QUESTION" in r["question_text"])
        assert q2b_audit["marks"] == "8"
        assert q2b_audit["module_no"] == "5"

        # Header/banner metadata states paper name, version, and timestamp
        assert "MSE2 Custom Midsem" in audit_text
        assert "v2" in audit_text
        assert "Built:" in audit_text

        # Real CO statements from approved Detailed Syllabus (NOT snapshot placeholder)
        assert "Explain distributed consensus and logical clock ordering." in audit_text
        assert "Design fault-tolerant replicated cloud storage architectures." in audit_text
        assert "Evaluate serverless autoscaling policies under burst workloads." in audit_text
        assert "Faculty to enter CO1" not in audit_text

        # Automated Findings:
        # - CO3 never assessed
        # - Total marks differ from scheme (attemptable 10 + 5 + 8 = 23 != 20)
        # - Module 5 outside exam window (Module 1, Module 2)
        # - Unbalanced Bloom (100% Remember+Understand > 65% and 0% higher-order)
        assert "CO3" in audit_text and "CO never assessed" in audit_text
        assert "Total marks differ from scheme" in audit_text
        assert "Modules outside exam window" in audit_text and "Mod 5" in audit_text
        assert "Unbalanced Bloom" in audit_text

        # 3. Run async start -> poll -> download ZIP bundle
        start_resp = client.post(f"/api/question-papers/{paper.id}/download-bundle-job", headers=headers)
        assert start_resp.status_code == 200, start_resp.text
        job_id = start_resp.json()["job_id"]

        job_state = None
        for _ in range(40):
            poll_resp = client.get(f"/api/question-paper/export-jobs/{job_id}", headers=headers)
            assert poll_resp.status_code == 200
            job_state = poll_resp.json()
            if job_state["status"] in ("complete", "failed"):
                break
            time.sleep(0.15)

        assert job_state and job_state["status"] == "complete", job_state
        expected_paper_name = "IT702_MSE2_Custom_Midsem_v2_Question_Paper.docx"
        expected_audit_name = "IT702_MSE2_Custom_Midsem_v2_Question_Paper_Audit.docx"
        assert job_state["paper_filename"] == expected_paper_name
        assert job_state["audit_filename"] == expected_audit_name

        zip_resp = client.get(f"/api/question-paper/export-jobs/{job_id}/download", headers=headers)
        assert zip_resp.status_code == 200, zip_resp.text
        assert zip_resp.headers.get("content-type", "").startswith("application/zip")

        with zipfile.ZipFile(io.BytesIO(zip_resp.content)) as zf:
            names = zf.namelist()
            assert sorted(names) == sorted([expected_paper_name, expected_audit_name]), names
            paper_doc, paper_text = _docx_all_text(zf.read(expected_paper_name))
            bundle_audit_doc, bundle_audit_text = _docx_all_text(zf.read(expected_audit_name))

        # 4. Cross-check Question Paper DOCX vs Audit DOCX 100% match
        assert "UPDATED_QUESTION: Evaluate quorum latency trade-offs" in paper_text
        paper_qs = _extract_paper_questions(paper_doc)
        audit_qs = _extract_audit_part_b_rows(bundle_audit_doc)
        assert len(paper_qs) == len(audit_qs) == 5
        assert [q["question_text"] for q in paper_qs] == [q["question_text"] for q in audit_qs]
        assert [q["co_mapped"] for q in paper_qs] == [q["co_mapped"] for q in audit_qs]
        assert "MSE2 Custom Midsem" in bundle_audit_text
        assert "Total marks differ from scheme" in bundle_audit_text
    finally:
        db.close()
