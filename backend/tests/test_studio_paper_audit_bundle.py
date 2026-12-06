"""
Studio Question Paper, Autofill, Formatting & Live Audit Bundle Tests:
1. Live Audit matches current saved paper DOCX (questions, marks, CO, Bloom, module).
2. Stale `paper.audit_data` is ignored: editing a question immediately updates Audit DOCX & ZIP bundle.
3. Short ASCII-safe filenames <= 60 chars + 200-char course/paper name downloads cleanly in-memory (no MAX_PATH).
4. Step 2 autofill from course + structure facts + cached structure lookup + AI-vs-ML mismatch check.
5. DOCX formatting: Date never empty in header, left alignment, nested w:tbl tables (blocks & fallback),
   right-aligned subpart marks tabs [2], body-size 10pt CO table with '--' fallback and zero placeholders.
6. Automated Findings detect: CO never assessed, total marks mismatch, modules outside exam window, unbalanced Bloom.
"""
from __future__ import annotations

import io
import json
import time
import uuid
import zipfile
from pathlib import Path
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml.ns import qn
from fastapi.testclient import TestClient

from main import app
from app.core.database import SessionLocal
from app.core.paths import STRUCTURE_CACHE_DIR
from app.core.security import create_access_token
from app.models.course import Course
from app.models.detailed_syllabus import DetailedSyllabus
from app.models.question_paper import QuestionPaper, ReferenceMaterial
from app.models.user import User
from app.services.generators.question_paper_generator import fill_question_paper_template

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
    t3 = doc.tables[3]
    out = []
    for row in t3.rows[4:]:
        cells = row.cells
        if len(cells) >= 10:
            sub = cells[0].text.strip()
            qtxt = cells[2].text.strip()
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


def _seed_course_ds_and_paper(db, long_names: bool = False):
    owner = User(
        id=uuid.uuid4(),
        email=f"qp_studio_{uuid.uuid4().hex[:6]}@vit.edu",
        hashed_password="x",
        full_name="Prof. Rajesh Kulkarni",
        department="Computer & Info Systems",
        roles=["faculty"],
        token_version=1,
    )
    db.add(owner)
    db.flush()

    c_name = ("X" * 205 + " Distributed Cloud") if long_names else "Distributed Cloud Systems"
    c_code = "IT702"
    p_title = ("Very_Long_Custom_Paper_Title_" * 8 + "MSE2") if long_names else "MSE2 Custom Midsem"

    course = Course(
        id=uuid.uuid4(),
        user_id=owner.id,
        course_code=c_code,
        course_name=c_name,
        semester="7",
        department="Information Technology",
        program="B.Tech Information Technology",
        teaching_hours=45,
        credits=3,
        context_snapshot={
            "course": {
                "course_code": c_code,
                "course_name": c_name,
                "semester": "7",
                "department": "Information Technology",
            },
            "confirmed_structure_facts": {
                "confirmed": True,
                "course": {"code": c_code, "title": c_name, "preferred_semester": 7, "credits": 3},
                "assessment": {"isa": 20, "mse": 25, "ese": 55, "total": 100},
            },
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
            "modules": [
                {"module_no": 1, "title": "Consensus & Logical Clocks", "topics": "Lamport clocks, Raft consensus, Vector clocks"},
                {"module_no": 2, "title": "Replicated Cloud Storage", "topics": "Consistent hashing, Dynamo quorums, Paxos"},
            ],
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
            "question_text": (
                "Consider the following directed graph edge weights:\n"
                "Edge weights (g):\n- A→B = 4\n- A→C = 2\n- B→D = 5\n\n"
                "Heuristic values h(n):\n- A: 10\n- B: 8\n- C: 6\n- D: 0\n\n"
                "(a) Trace A* open list expansion steps. (2 marks)\n"
                "(b) Justify why an admissible heuristic ensures optimality. (3 marks)"
            ),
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
            "blocks": [
                {"type": "paragraph", "text": "Illustrate Raft leader election across five nodes with split vote recovery."},
                {"type": "table", "caption": "Node Latency Table:", "headers": ["Node", "Term", "RTT (ms)"], "rows": [["N1", "3", "12"], ["N2", "3", "18"]]},
                {"type": "subpart", "label": "(a)", "text": "Trace election timeout handling.", "marks": "2"},
                {"type": "subpart", "label": "(b)", "text": "Explain log matching safety property.", "marks": "3"},
            ],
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
        title=p_title,
        exam_type="MSE-2",
        exam_date="05/10/2026",
        duration="45 min",
        total_marks=20,
        version=2,
        status="finalized",
        structure_settings={
            "paper_details": {
                "subject": c_name,
                "course_code": c_code,
                "department": "Information Technology",
                "semester": "7",
                "exam_type": "MSE-2",
                "exam_date": "05/10/2026",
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

        # 1. Edit a question: change text, bump marks (mismatch vs 20), move to Module 5 (outside [1,2])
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

        # 2. Live standalone Audit reflects edits immediately
        audit_resp = client.get(f"/api/question-papers/{paper.id}/download-audit", headers=headers)
        assert audit_resp.status_code == 200, audit_resp.text
        audit_doc, audit_text = _docx_all_text(audit_resp.content)

        assert "STALE_AUDIT_SNAPSHOT_QUESTION_SHOULD_NOT_APPEAR" not in audit_text
        assert "UPDATED_QUESTION: Evaluate quorum latency trade-offs" in audit_text
        part_b_rows = _extract_audit_part_b_rows(audit_doc)
        assert len(part_b_rows) == 5
        q2b_audit = next(r for r in part_b_rows if r["sub_letter"] == "B" and "UPDATED_QUESTION" in r["question_text"])
        assert q2b_audit["marks"] == "8"
        assert q2b_audit["module_no"] == "5"

        assert "MSE2 Custom Midsem" in audit_text
        assert "v2" in audit_text
        assert "Built:" in audit_text

        # Approved DS COs used (not snapshot placeholder)
        assert "Explain distributed consensus and logical clock ordering." in audit_text
        assert "Design fault-tolerant replicated cloud storage architectures." in audit_text
        assert "Evaluate serverless autoscaling policies under burst workloads." in audit_text
        assert "Faculty to enter CO1" not in audit_text

        # All 4 automated findings present
        assert "CO3" in audit_text and "CO never assessed" in audit_text
        assert "Total marks differ from scheme" in audit_text
        assert "Modules outside exam window" in audit_text and "Mod 5" in audit_text
        assert "Unbalanced Bloom" in audit_text

        # 3. Async start -> poll -> download ZIP bundle delivers short safe names <= 60 chars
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
        expected_paper_name = "IT702_MSE2_v2_Paper.docx"
        expected_audit_name = "IT702_MSE2_v2_Audit.docx"
        assert job_state["paper_filename"] == expected_paper_name
        assert job_state["audit_filename"] == expected_audit_name
        assert len(expected_paper_name) <= 60 and len(expected_audit_name) <= 60

        zip_resp = client.get(f"/api/question-paper/export-jobs/{job_id}/download", headers=headers)
        assert zip_resp.status_code == 200, zip_resp.text
        assert zip_resp.headers.get("content-type", "").startswith("application/zip")

        with zipfile.ZipFile(io.BytesIO(zip_resp.content)) as zf:
            names = zf.namelist()
            assert sorted(names) == sorted([expected_paper_name, expected_audit_name]), names
            paper_doc, paper_text = _docx_all_text(zf.read(expected_paper_name))
            bundle_audit_doc, bundle_audit_text = _docx_all_text(zf.read(expected_audit_name))

        assert "UPDATED_QUESTION: Evaluate quorum latency trade-offs" in paper_text
        assert "Date: 05/10/2026" in paper_text
        paper_qs = _extract_paper_questions(paper_doc)
        audit_qs = _extract_audit_part_b_rows(bundle_audit_doc)
        assert len(paper_qs) == len(audit_qs) == 5
        assert [q["co_mapped"] for q in paper_qs] == [q["co_mapped"] for q in audit_qs]
        assert "MSE2 Custom Midsem" in bundle_audit_text
    finally:
        db.close()


def test_long_200char_course_name_streams_cleanly_in_memory_bundle():
    """200-char course & paper names still download without Windows MAX_PATH errors."""
    db = SessionLocal()
    try:
        owner, course, paper = _seed_course_ds_and_paper(db, long_names=True)
        token = create_access_token(data={"sub": str(owner.id), "tv": owner.token_version})
        headers = {"Authorization": f"Bearer {token}"}

        resp = client.get(f"/api/question-papers/{paper.id}/download-bundle", headers=headers)
        assert resp.status_code == 200, resp.text
        disp = resp.headers.get("Content-Disposition", "")
        assert "_Bundle.zip" in disp
        with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
            names = zf.namelist()
            assert len(names) == 2
            for fn in names:
                assert len(fn) <= 60, f"Filename too long: {fn}"
                assert "/" not in fn and "\\" not in fn
            paper_file = next(n for n in names if n.endswith("_Paper.docx"))
            audit_file = next(n for n in names if n.endswith("_Audit.docx"))
            p_doc, _ = _docx_all_text(zf.read(paper_file))
            a_doc, _ = _docx_all_text(zf.read(audit_file))
            assert len(_extract_paper_questions(p_doc)) == len(_extract_audit_part_b_rows(a_doc)) == 5
    finally:
        db.close()


def test_autofill_lookup_and_topic_mismatch_detection():
    """Tests Step 2 autofill, cached structure lookup, and notes-vs-course mismatch warning."""
    db = SessionLocal()
    tmp_cache = None
    try:
        owner, course, _ = _seed_course_ds_and_paper(db)
        token = create_access_token(data={"sub": str(owner.id), "tv": owner.token_version})
        headers = {"Authorization": f"Bearer {token}"}

        # 1. Autofill details from course record + user's department + structure assessment
        af_mse = client.get(f"/api/question-paper/{course.id}/autofill-details?exam_type=MSE-2", headers=headers)
        assert af_mse.status_code == 200
        d_mse = af_mse.json()
        assert d_mse["subject"] == "Distributed Cloud Systems"
        assert d_mse["course_code"] == "IT702"
        assert d_mse["semester"] == "7"
        assert d_mse["department"] == "Computer & Info Systems"
        assert d_mse["total_marks"] == 25  # from structure facts assessment.mse
        assert d_mse["exam_defaults"]["ESE"]["total_marks"] == 55

        # 2. Cached structure lookup by code (uses valid 64-char hex SHA-256 filename)
        STRUCTURE_CACHE_DIR.mkdir(parents=True, exist_ok=True)
        fake_hash = "deadbeef" * 8
        tmp_cache = STRUCTURE_CACHE_DIR / f"{fake_hash}.json"
        tmp_cache.write_text(json.dumps({
            "schema_version": 2,
            "file_hash": fake_hash,
            "courses": {
                "TEST99T": {
                    "code": "TEST99T",
                    "title": "Quantum Networking",
                    "preferred_semester": 6,
                    "credits": 3,
                    "assessment": {"isa": 20, "mse": 30, "ese": 50, "total": 100},
                }
            },
        }), encoding="utf-8")
        lk_resp = client.get("/api/structure/lookup-code?code=TEST99T", headers=headers)
        assert lk_resp.status_code == 200
        lk = lk_resp.json()
        assert lk["found"] is True
        assert lk["course"]["title"] == "Quantum Networking"
        assert lk["exam_defaults"]["MSE-2"]["total_marks"] == 30

        # 3. Topic mismatch: notes on Operating Systems uploaded under Distributed Cloud Systems -> warning
        mm_resp = client.post(
            f"/api/question-paper/{course.id}/check-topic-mismatch",
            json={
                "uploaded_filenames": ["OSnotes.pdf"],
                "uploaded_topics": ["Process Scheduling", "Deadlock Avoidance", "Paging", "Semaphore", "Virtual Memory"],
            },
            headers=headers,
        )
        assert mm_resp.status_code == 200
        mm = mm_resp.json()
        assert mm["mismatch"] is True
        assert "Operating Systems" in mm["detected_subject_hint"]
    finally:
        if tmp_cache and tmp_cache.exists():
            tmp_cache.unlink()
        db.close()


def test_docx_formatting_tables_tabs_left_align_date_and_co_font(tmp_path: Path):
    """Verifies header Date, left alignment, nested w:tbl tables, [marks] tab stops, and 10pt CO table."""
    out_path = tmp_path / "formatted_check.docx"
    fill_question_paper_template(
        {
            "course_name": "Machine Learning",
            "course_code": "PCIT15T",
            "semester": "5",
            "department": "Information Technology",
            "exam_type": "MSE-2",
            "exam_date": "2026-10-05",
            "duration": "45 min",
            "total_marks": 20,
            "questions": [
                {
                    "question_number": 1,
                    "sub_letter": "A",
                    "choice_rule": "Solve any two (5 marks each)",
                    "question_text": (
                        "Consider the graph edge weights and heuristic estimates:\n\n"
                        "Edge weights (g):\n- A->B = 4\n- A->C = 2\n\n"
                        "(a) Trace open list expansions. (2 marks)\n"
                        "(b) Explain A* admissibility. (3 marks)"
                    ),
                    "co_mapped": "CO1",
                    "marks": 5,
                },
                {
                    "question_number": 1,
                    "sub_letter": "B",
                    "choice_rule": "Solve any two (5 marks each)",
                    "question_text": "Analyze decision tree splits.",
                    "blocks": [
                        {"type": "paragraph", "text": "Analyze decision tree splits using the dataset below."},
                        {"type": "table", "caption": "Training Samples:", "headers": ["ID", "Feature", "Label"], "rows": [["1", "Low", "No"], ["2", "High", "Yes"]]},
                        {"type": "subpart", "label": "(a)", "text": "Compute entropy.", "marks": "5"},
                    ],
                    "co_mapped": "CO4",
                    "marks": 5,
                },
            ],
            "course_outcomes": [
                {"co_id": "CO1", "statement": "Formulate engineering problems as supervised or unsupervised ML tasks."},
            ],
        },
        out_path,
    )

    doc = Document(str(out_path))
    # Header has exam name and non-empty Date: 05/10/2026
    assert "MSE-2" in doc.paragraphs[1].text or "Mid Semester Assessment" in doc.paragraphs[1].text
    assert doc.tables[0].rows[0].cells[0].text.strip() == "Date: 05/10/2026"

    # Question cells are LEFT aligned, contain nested w:tbl tables, and sub-parts have RIGHT tab stop + [2]/[3]/[5]
    t1 = doc.tables[1]
    q1a_cell = t1.rows[1].cells[2]
    assert len(q1a_cell.tables) >= 1, "Fallback converter must produce real nested Word table"
    subpart_paras = [p for p in q1a_cell.paragraphs if "[2]" in p.text or "[3]" in p.text]
    assert len(subpart_paras) == 2
    for sp in subpart_paras:
        assert sp.alignment == WD_ALIGN_PARAGRAPH.LEFT
        assert any(ts.alignment == WD_TAB_ALIGNMENT.RIGHT for ts in sp.paragraph_format.tab_stops)
        assert "\t[" in sp.text

    q1b_cell = t1.rows[2].cells[2]
    assert len(q1b_cell.tables) == 1
    assert q1b_cell.tables[0].rows[0].cells[0].text.strip() == "ID"

    # CO table uses 10pt body font and '--' for unprovided CO4 (never placeholder)
    t2 = doc.tables[2]
    co_rows = {r.cells[0].text.strip(): r.cells[1].text.strip() for r in t2.rows}
    assert co_rows["CO1"] == "Formulate engineering problems as supervised or unsupervised ML tasks."
    assert co_rows["CO4"] == "--"
    for r in t2.rows:
        for run in r.cells[1].paragraphs[0].runs:
            assert run.font.size.pt == 10.0
