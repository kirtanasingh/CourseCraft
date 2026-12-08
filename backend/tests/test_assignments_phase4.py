"""
Phase 4 Tests for Assignment Generator (Per-Student DOCX, Streamed ZIP, 3-Sheet Excel, On-Demand PDF & Export Validation):
- DOCX structure (A4, institutional header, no invented assignment number/dates, real Word PAGE/NUMPAGES fields,
  Your personalised parameters box, marks sum, criterion-specific rubric, omitted refs when none)
- XML control-char & placeholder stripping + Excel formula-injection prevention (=, +, -, @)
- ZIP arcnames (<=60 chars, zero-padded to division width), streamed temp ZIP + deliberately long extraction path (>180 chars)
- 3-sheet Excel (Personalisation Bank with blank Roll No/Name, Batch Summary, Version History)
- Versioned DOCX downloads (?version=1 vs ?version=2) & single-student regeneration mutates ONLY that file
- Strict partial gating (409 unless partial=true; partial ZIP contains MANIFEST.txt listing excluded IDs)
- RBAC (401 & 403 for mentor/other faculty on all export endpoints)
- PDF converter missing (503 clear message while DOCX continues working) & Word COM timeout/cleanup (mock)
- Export Validator negatives: swapped DOCX pair, deleted DOCX file, corrupted DOCX bytes
- Mocked N=1000 streamed ZIP + Excel export elapsed time & tracemalloc peak memory benchmark
"""
from __future__ import annotations

import hashlib
import io
import json
import subprocess
import time
import tracemalloc
import uuid
import zipfile
from pathlib import Path
from unittest.mock import patch

import docx
import openpyxl
from fastapi.testclient import TestClient

from main import app
from app.core.database import SessionLocal
from app.models.assignment import AssignmentBatch, AssignmentItem, AssignmentItemVersion
from app.services.assignment_content_service import (
    regenerate_single_student_content_action,
    run_batch_content_generation,
)
from app.services.assignment_docx_service import render_student_docx_bytes
from app.services.assignment_export_service import (
    MAX_ZIP_ARCNAME_CHARS,
    build_batch_export_bundle,
    get_or_render_student_docx_path,
    get_or_render_student_pdf_path,
    safe_excel_str,
    validate_batch_export,
    zip_arcname_for_item,
)
from tests.test_assignments_phase3 import (
    _auth_header,
    _create_user,
    _extract_chunk_items_from_prompt,
    _fake_llm_resp,
    _make_distinct_slot_for_item,
    _seed_course_and_allocated_batch,
)

client = TestClient(app)


def _good_content_llm(*, model, messages, **kwargs):
    items_in = _extract_chunk_items_from_prompt(messages[-1]["content"])
    return _fake_llm_resp(
        {
            "items": [
                _make_distinct_slot_for_item(x["student_identifier"], x["assigned_tuple"], variant_seed=i + 1)
                for i, x in enumerate(items_in)
            ]
        }
    )


def _seed_full_content_batch(db, owner, *, divisions: list[tuple[str, int]], code: str):
    course, batch = _seed_course_and_allocated_batch(db, owner, divisions=divisions, code=code)
    run_batch_content_generation(db, batch, batch_size=8, llm_call_fn=_good_content_llm, run_coherence_check=False)
    db.refresh(batch)
    return course, batch


def test_phase4_docx_structure_fields_sanitization_and_no_invented_data():
    # Direct formula injection + control byte check
    assert safe_excel_str("=CMD('calc')") == "'=CMD('calc')"
    assert safe_excel_str("+SUM(A1:A2)") == "'+SUM(A1:A2)"
    assert safe_excel_str("-1+1") == "'-1+1"
    assert safe_excel_str("@SUM(1)") == "'@SUM(1)"
    assert "\x00" not in safe_excel_str("bad\x00byte")

    sample_content = {
        "common": {
            "title": "Course Analytics Mini-Project",
            "course_code": "PEIT99T",
            "course_name": "Natural Language Processing",
            "semester": "8",
            "program": "B.Tech IT",
            "department": "Information Technology",
            "mode": "Individual",
            "duration": "2 weeks from issue",
            "total_marks": 15,
            "scope": {"cos_covered": ["CO1", "CO2"], "module_scope": "Modules 1-2"},
            "general_instructions": ["Read all constraints carefully.\x07", "Submit code with report."],
            "marks_table": [
                {"index": 1, "name": "Architecture", "marks": 10, "co_mapping": ["CO1"]},
                {"index": 2, "name": "Evaluation", "marks": 5, "co_mapping": ["CO2"]},
            ],
            "rubric": [
                {"name": "Architecture", "marks": 10, "full_marks": "Exact spec", "partial_marks": "Minor gap", "zero_marks": "Missing"},
                {"name": "Evaluation", "marks": 5, "full_marks": "Full metrics", "partial_marks": "Incomplete", "zero_marks": "None"},
            ],
            "deliverables": ["Python notebook", "2-page PDF report"],
            "submission_format": ["PDF + Jupyter Notebook"],
            "verified_references": [],  # Empty references -> section MUST be omitted!
        },
        "personal": {
            "student_identifier": "Div 1 \u2013 Student 03",
            "personalised_parameters_title": "Your personalised parameters",
            "personalised_parameters": [
                {"dimension": "Anchor Topic", "value": "Tokenization & Morphology"},
                {"dimension": "Dataset Constraint", "value": "under 5,000 rows"},
            ],
            "scenario": "Analyze hospital triage notes\x00 with Faculty to enter {{PLACEHOLDER}} TODO: remove this.",
            "tasks": [
                {"requirement_name": "Architecture", "marks": 10, "co_mapping": ["CO1"], "task_text": "Implement tokenizer on under 5,000 rows.", "sub_questions": ["Compare BPE vs WordPiece?"]},
                {"requirement_name": "Evaluation", "marks": 5, "co_mapping": ["CO2"], "task_text": "Measure precision on morphology.", "sub_questions": ["Report edge cases."]},
            ],
            "individual_requirements": ["Check ambiguous abbreviations."],
        },
    }
    raw_docx = render_student_docx_bytes(
        content=sample_content,
        student_identifier="Div 1 \u2013 Student 03",
        division_name="Div 1",
        version_number=2,
        institution_name="Vidyalankar Institute of Technology",
        department_name="Information Technology",
        course_outcomes=[{"code": "CO1", "statement": "Design morphological pipelines"}],
        learning_outcomes=[{"code": "LO1.1", "statement": "Tokenize domain corpora cleanly"}],
    )
    d = docx.Document(io.BytesIO(raw_docx))
    sec = d.sections[0]
    assert round(sec.page_width.inches, 2) == 8.27  # A4
    assert round(sec.page_height.inches, 2) == 11.69

    # Verify footer has real PAGE & NUMPAGES XML fields + student identifier
    ftr_xml = sec.footer._element.xml
    assert "PAGE" in ftr_xml and "NUMPAGES" in ftr_xml
    ftr_txt = " ".join(p.text for p in sec.footer.paragraphs)
    assert "Div 1" in ftr_txt and "Student 03" in ftr_txt

    body_txt = "\n".join(
        [p.text for p in d.paragraphs]
        + [c.text for t in d.tables for r in t.rows for c in r.cells]
    )
    assert "Assignment 10" not in body_txt
    assert "Section B" not in body_txt
    assert "Faculty to enter" not in body_txt
    assert "{{" not in body_txt
    assert "TODO:" not in body_txt
    assert "Verified Course References" not in body_txt  # Omitted when references empty!
    assert "Your personalised parameters" in body_txt
    assert "Tokenization & Morphology" in body_txt
    assert "2 weeks from issue" in body_txt
    assert "Total Marks" in body_txt and "15" in body_txt


def test_phase4_zip_padding_long_extract_excel_3_sheets_versions_and_single_regen_isolation(tmp_path):
    assert len(zip_arcname_for_item(1, 3, 60)) <= MAX_ZIP_ARCNAME_CHARS
    assert zip_arcname_for_item(1, 3, 60) == "Division_1/Division1_Student03_Assignment.docx"
    assert zip_arcname_for_item(2, 7, 150) == "Division_2/Division2_Student007_Assignment.docx"

    db = SessionLocal()
    try:
        owner = _create_user(db, email=f"p4_main_{uuid.uuid4().hex[:6]}@vit.edu", full_name="Prof P4", roles=["faculty"])
        owner.university_name = "Vidyalankar Institute of Technology"
        db.commit()
        course, batch = _seed_full_content_batch(db, owner, divisions=[("Div 1", 4), ("Div 2", 4)], code="P4EXP01T")
        headers = _auth_header(owner)

        # Build & download ZIP and Excel via API
        r_zip = client.get(f"/api/assignments/batches/{batch.id}/download-zip", headers=headers)
        assert r_zip.status_code == 200, r_zip.text
        assert "application/zip" in r_zip.headers["content-type"]

        # Deliberately extract into a very deep nested directory (~185 chars base, leaving room for <=60 char arcname < 260)
        long_dir = tmp_path / ("long_seg_a_" * 3) / ("long_seg_b_" * 3) / "out"
        long_dir.mkdir(parents=True, exist_ok=True)
        zip_file = long_dir / "batch.zip"
        zip_file.write_bytes(r_zip.content)
        with zipfile.ZipFile(zip_file, "r") as zf:
            names = zf.namelist()
            assert "Personalisation_Bank.xlsx" in names
            assert all(len(n) <= MAX_ZIP_ARCNAME_CHARS for n in names)
            zf.extractall(long_dir / "out")

            hashes_v1 = {
                n: hashlib.sha256(zf.read(n)).hexdigest()
                for n in names
                if n.endswith(".docx")
            }
        assert len(hashes_v1) == 8

        # Check Excel 3 sheets & blank Roll No / Name via API download
        r_xls = client.get(f"/api/assignments/batches/{batch.id}/download-excel", headers=headers)
        assert r_xls.status_code == 200, r_xls.text
        wb = openpyxl.load_workbook(io.BytesIO(r_xls.content))
        assert wb.sheetnames == ["Personalisation Bank", "Batch Summary", "Version History"]
        ws1 = wb["Personalisation Bank"]
        rows1 = list(ws1.iter_rows(min_row=2, values_only=True))
        assert len(rows1) == 8
        assert all(not r[2] and not r[3] for r in rows1)  # Roll No & Name strictly blank!

        # Single-student regenerate item 0 (v1 -> v2) and verify:
        # 1) ?version=1 and ?version=2 return distinct DOCXs without calling LLM on old version!
        # 2) New ZIP changes ONLY item 0's DOCX; all other 7 DOCXs retain identical content hashes!
        # 3) Version History sheet in Excel shows both v1 and v2!
        items = db.query(AssignmentItem).filter(AssignmentItem.batch_id == batch.id).order_by(AssignmentItem.global_index.asc()).all()
        target = items[0]
        with patch("app.services.assignment_content_service.request_groq_completion", side_effect=_good_content_llm):
            with patch("app.services.assignment_allocation_service.regenerate_single_student"):
                regenerate_single_student_content_action(
                    db, batch, target.id, change_variation=False, llm_call_fn=_good_content_llm
                )

        db.expire_all()
        target_refreshed = db.get(AssignmentItem, target.id)
        assert target_refreshed.current_version == 2

        r_v1 = client.get(f"/api/assignments/batches/{batch.id}/items/{target.id}/docx?version=1", headers=headers)
        r_v2 = client.get(f"/api/assignments/batches/{batch.id}/items/{target.id}/docx?version=2", headers=headers)
        assert r_v1.status_code == 200 and r_v2.status_code == 200
        assert r_v1.content != r_v2.content
        assert "v1" in " ".join(p.text for s in docx.Document(io.BytesIO(r_v1.content)).sections for p in s.footer.paragraphs)
        assert "v2" in " ".join(p.text for s in docx.Document(io.BytesIO(r_v2.content)).sections for p in s.footer.paragraphs)

        r_zip2 = client.get(f"/api/assignments/batches/{batch.id}/download-zip", headers=headers)
        assert r_zip2.status_code == 200
        with zipfile.ZipFile(io.BytesIO(r_zip2.content), "r") as zf2:
            hashes_v2 = {n: hashlib.sha256(zf2.read(n)).hexdigest() for n in zf2.namelist() if n.endswith(".docx")}
        changed = [n for n in hashes_v1 if hashes_v1[n] != hashes_v2[n]]
        unchanged = [n for n in hashes_v1 if hashes_v1[n] == hashes_v2[n]]
        assert len(changed) == 1
        assert changed[0].endswith("Student01_Assignment.docx")
        assert len(unchanged) == 7

        r_xls2 = client.get(f"/api/assignments/batches/{batch.id}/download-excel", headers=headers)
        wb2 = openpyxl.load_workbook(io.BytesIO(r_xls2.content))
        ws3_rows = list(wb2["Version History"].iter_rows(min_row=2, values_only=True))
        assert len(ws3_rows) == 9  # 8 initial + 1 v2 regeneration!
        assert any(r[0] == target.student_identifier and r[1] == "v2" for r in ws3_rows)
    finally:
        db.close()


def test_phase4_partial_export_manifest_rbac_and_pdf_paths(tmp_path):
    db = SessionLocal()
    try:
        owner = _create_user(db, email=f"p4_own_{uuid.uuid4().hex[:6]}@vit.edu", full_name="Prof Own4", roles=["faculty"])
        other = _create_user(db, email=f"p4_oth_{uuid.uuid4().hex[:6]}@vit.edu", full_name="Prof Oth4", roles=["faculty"])
        mentor = _create_user(db, email=f"p4_mnt_{uuid.uuid4().hex[:6]}@vit.edu", full_name="Prof Mnt4", roles=["mentor"])
        _, batch = _seed_full_content_batch(db, owner, divisions=[("A", 3), ("B", 2)], code="P4PRT01T")
        items = db.query(AssignmentItem).filter(AssignmentItem.batch_id == batch.id).order_by(AssignmentItem.global_index.asc()).all()

        # Simulate partial state on item[-1]
        items[-1].status = "needs_attention"
        items[-1].error = "Word count outlier: 455w"
        batch.status = "assignments_partial"
        batch.export_metadata = None
        batch.export_validation_report = None
        db.commit()

        h_own = _auth_header(owner)
        # Strict complete download -> 409 Conflict!
        assert client.get(f"/api/assignments/batches/{batch.id}/download-zip", headers=h_own).status_code == 409
        assert client.post(f"/api/assignments/batches/{batch.id}/export", headers=h_own, json={"sync": True, "partial": False}).status_code == 409

        # Partial download -> 200 with MANIFEST.txt naming excluded student & reason!
        r_part = client.get(f"/api/assignments/batches/{batch.id}/download-zip?partial=true", headers=h_own)
        assert r_part.status_code == 200
        with zipfile.ZipFile(io.BytesIO(r_part.content), "r") as zfp:
            assert "MANIFEST.txt" in zfp.namelist()
            mtxt = zfp.read("MANIFEST.txt").decode("utf-8")
            assert items[-1].student_identifier in mtxt
            assert "Word count outlier: 455w" in mtxt
            docx_entries = [n for n in zfp.namelist() if n.endswith(".docx")]
            assert len(docx_entries) == 4  # 4 ready included, 1 excluded

        # RBAC: 401 unauthenticated, 403 mentor / other faculty
        assert client.get(f"/api/assignments/batches/{batch.id}/download-zip").status_code == 401
        assert client.get(f"/api/assignments/batches/{batch.id}/items/{items[0].id}/pdf").status_code == 401
        for bad_hdr in [_auth_header(other), _auth_header(mentor)]:
            assert client.post(f"/api/assignments/batches/{batch.id}/export", headers=bad_hdr, json={"sync": True}).status_code == 403
            assert client.get(f"/api/assignments/batches/{batch.id}/download-zip?partial=true", headers=bad_hdr).status_code == 403
            assert client.get(f"/api/assignments/batches/{batch.id}/download-excel?partial=true", headers=bad_hdr).status_code == 403
            assert client.get(f"/api/assignments/batches/{batch.id}/items/{items[0].id}/docx", headers=bad_hdr).status_code == 403
            assert client.get(f"/api/assignments/batches/{batch.id}/items/{items[0].id}/pdf", headers=bad_hdr).status_code == 403

        # Missing PDF converter returns HTTP 503 clearly while DOCX still works!
        with patch("app.services.assignment_export_service.render_docx_to_pdf", return_value=None):
            r_pdf_miss = client.get(f"/api/assignments/batches/{batch.id}/items/{items[0].id}/pdf", headers=h_own)
            assert r_pdf_miss.status_code == 503
            assert "DOCX" in r_pdf_miss.json()["detail"]
            assert client.get(f"/api/assignments/batches/{batch.id}/items/{items[0].id}/docx", headers=h_own).status_code == 200

        # Word COM timeout triggers orphan WINWORD PID cleanup (mock) & raises PdfRenderTimeoutError -> 504!
        def timeout_conv(src, dst, timeout_s=45):
            raise subprocess.TimeoutExpired(cmd="powershell", timeout=timeout_s)

        with patch("app.services.assignment_export_service._kill_orphan_winword_pids", return_value=[99999]) as mock_kill:
            with patch("app.services.assignment_export_service.render_docx_to_pdf", side_effect=timeout_conv):
                r_timeout = client.get(f"/api/assignments/batches/{batch.id}/items/{items[1].id}/pdf", headers=h_own)
                assert r_timeout.status_code == 504
                assert mock_kill.called
    finally:
        db.close()


def test_phase4_export_validator_catches_swap_delete_and_corrupt_docx(tmp_path):
    db = SessionLocal()
    try:
        owner = _create_user(db, email=f"p4_val_{uuid.uuid4().hex[:6]}@vit.edu", full_name="Prof Val", roles=["faculty"])
        _, batch = _seed_full_content_batch(db, owner, divisions=[("A", 3)], code="P4VAL01T")
        meta = build_batch_export_bundle(db, batch=batch, partial=False)
        items = db.query(AssignmentItem).filter(AssignmentItem.batch_id == batch.id).order_by(AssignmentItem.global_index.asc()).all()
        divs = list(batch.divisions)
        arc_map = {str(it.id): zip_arcname_for_item(1, it.division_student_index, 3) for it in items}
        orig_zip = Path(meta["zip_path"])
        xlsx_p = Path(meta["excel_path"])

        # Negative 1: Swap DOCX 1 and DOCX 2 inside ZIP -> validator MUST FAIL!
        swapped_zip = tmp_path / "swapped.zip"
        with zipfile.ZipFile(orig_zip, "r") as zin, zipfile.ZipFile(swapped_zip, "w") as zout:
            a1, a2 = arc_map[str(items[0].id)], arc_map[str(items[1].id)]
            for n in zin.namelist():
                if n == a1:
                    zout.writestr(n, zin.read(a2))
                elif n == a2:
                    zout.writestr(n, zin.read(a1))
                else:
                    zout.writestr(n, zin.read(n))
        rep_swap = validate_batch_export(
            batch=batch, zip_path=swapped_zip, xlsx_path=xlsx_p,
            expected_items=items, all_items=items, divisions=divs,
            arcname_by_item_id=arc_map, is_partial=False, excluded_items=[],
        )
        assert rep_swap["valid"] is False
        assert any("swapped" in s.lower() or "missing student_identifier" in s.lower() for s in rep_swap["issues"])

        # Negative 2: Delete one DOCX file from ZIP -> validator MUST FAIL!
        deleted_zip = tmp_path / "deleted.zip"
        with zipfile.ZipFile(orig_zip, "r") as zin, zipfile.ZipFile(deleted_zip, "w") as zout:
            victim = arc_map[str(items[2].id)]
            for n in zin.namelist():
                if n != victim:
                    zout.writestr(n, zin.read(n))
        rep_del = validate_batch_export(
            batch=batch, zip_path=deleted_zip, xlsx_path=xlsx_p,
            expected_items=items, all_items=items, divisions=divs,
            arcname_by_item_id=arc_map, is_partial=False, excluded_items=[],
        )
        assert rep_del["valid"] is False
        assert any("missing zip entries" in s.lower() for s in rep_del["issues"])

        # Negative 3: Corrupt one DOCX inside ZIP -> validator MUST FAIL!
        corrupt_zip = tmp_path / "corrupt.zip"
        with zipfile.ZipFile(orig_zip, "r") as zin, zipfile.ZipFile(corrupt_zip, "w") as zout:
            victim = arc_map[str(items[0].id)]
            for n in zin.namelist():
                zout.writestr(n, b"not-a-valid-docx" if n == victim else zin.read(n))
        rep_cor = validate_batch_export(
            batch=batch, zip_path=corrupt_zip, xlsx_path=xlsx_p,
            expected_items=items, all_items=items, divisions=divs,
            arcname_by_item_id=arc_map, is_partial=False, excluded_items=[],
        )
        assert rep_cor["valid"] is False
        assert any("failed python-docx open" in s.lower() for s in rep_cor["issues"])
    finally:
        db.close()


def test_phase4_mocked_n1000_streamed_export_time_and_memory_benchmark():
    db = SessionLocal()
    try:
        owner = _create_user(db, email=f"p4_scale_{uuid.uuid4().hex[:6]}@vit.edu", full_name="Prof Scale", roles=["faculty"])
        _, big_batch = _seed_course_and_allocated_batch(
            db, owner, divisions=[("Div 1", 400), ("Div 2", 300), ("Div 3", 300)], code="P4SCL01T"
        )
        run_batch_content_generation(db, big_batch, batch_size=8, max_concurrency=2, llm_call_fn=_good_content_llm, run_coherence_check=False)
        db.refresh(big_batch)
        assert big_batch.status == "assignments_ready"

        import gc
        gc.collect()
        tracemalloc.start()
        t0 = time.perf_counter()
        meta = build_batch_export_bundle(db, batch=big_batch, partial=False)
        elapsed = time.perf_counter() - t0
        _, peak_bytes = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        peak_mb = round(peak_bytes / (1024 * 1024), 2)
        print(
            f"\n[N=1000 PHASE 4 EXPORT] elapsed={elapsed:.2f}s peak_mem={peak_mb}MB "
            f"zip_size={meta['zip_size_bytes']} excel_size={meta['excel_size_bytes']}"
        )
        assert meta["included_count"] == 1000
        assert Path(meta["zip_path"]).exists()
        assert big_batch.export_validation_report["valid"] is True
        assert big_batch.export_validation_report["checked_docx_count"] == 1000
    finally:
        db.close()
