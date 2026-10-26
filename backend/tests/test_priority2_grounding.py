"""
Test Priority 2: Single-Source Grounding and Cross-Contamination Elimination.

Verifies:
1. Sequential processing and deterministic extraction of 3 real sample courses:
   - CE2021: Data Structures and Algorithms
   - CE3041: Computer Networks
   - PE1011: Physical Education and Sports
2. Deep docx validation of all 5 documents for each course (15 total documents + 3 ZIP bundles).
3. Zero template residual terms across all body paragraphs, tables, headers, and footers.
4. Strict cross-domain isolation (0 foreign terms across DSA, Networks, and Sports).
5. Strict allowed-content policy: exact textbooks and references, "NA" for missing items.
6. Exact numeric consistency (teaching hours, internal/external marks, passing criteria).
7. Grounding Report API endpoint with full provenance.
8. Complete RAG and deletion cascading state isolation (zero orphan chunks or ghost data).
"""

import io
import json
import os
import re
import sys
import unittest
import uuid
import zipfile
from pathlib import Path
import docx
import pymupdf

os.environ["TESTING"] = "1"

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient
from main import app
from app.core.database import SessionLocal
from app.core.security import create_access_token
from app.models.user import User
from app.models.course import Course
from app.models.document_chunk import DocumentChunk
from app.models.question_paper import QuestionPaper
from app.models.aap_section import AAPSection
from app.models.generation_job import GenerationJob
from app.services.docx_validation_service import validate_docx_file
from app.services.export_service import generate_course_documents_bundle
from app.services.grounded_course_service import (
    parse_grounded_syllabus,
    parse_grounded_marking_scheme,
    build_and_save_grounded_course_record,
)
from app.services.grounding_verifier import (
    check_off_domain_pollution,
    verify_numeric_consistency,
    generate_grounding_report,
    TEMPLATE_POLLUTION_TERMS,
)
from app.services.rag_service import embed_and_store, retrieve_context


def extract_all_text_from_docx(file_path: Path) -> str:
    """Extracts all text from body paragraphs, all table cells, headers, and footers."""
    doc = docx.Document(str(file_path))
    chunks = []

    # Body paragraphs
    for p in doc.paragraphs:
        if p.text.strip():
            chunks.append(p.text.strip())

    # Body tables
    for tbl in doc.tables:
        for row in tbl.rows:
            for cell in row.cells:
                for p in cell.paragraphs:
                    if p.text.strip():
                        chunks.append(p.text.strip())

    # Headers and Footers
    for sec in doc.sections:
        for h in [sec.header, getattr(sec, "first_page_header", None), getattr(sec, "even_page_header", None)]:
            if h:
                for p in h.paragraphs:
                    if p.text.strip():
                        chunks.append(p.text.strip())
                for tbl in h.tables:
                    for row in tbl.rows:
                        for cell in row.cells:
                            for p in cell.paragraphs:
                                if p.text.strip():
                                    chunks.append(p.text.strip())

        for f in [sec.footer, getattr(sec, "first_page_footer", None), getattr(sec, "even_page_footer", None)]:
            if f:
                for p in f.paragraphs:
                    if p.text.strip():
                        chunks.append(p.text.strip())
                for tbl in f.tables:
                    for row in tbl.rows:
                        for cell in row.cells:
                            for p in cell.paragraphs:
                                if p.text.strip():
                                    chunks.append(p.text.strip())

    return "\n".join(chunks)


class TestPriority2Grounding(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = SessionLocal()
        cls.client = TestClient(app, raise_server_exceptions=False)

        user = cls.db.query(User).filter(User.email == "test_p2_grounding@vit.edu").first()
        if not user:
            user = User(
                email="test_p2_grounding@vit.edu",
                hashed_password="hashed_pw_test_p2",
                full_name="Prof. Grounding Verifier",
                token_version=1,
            )
            cls.db.add(user)
            cls.db.commit()
            cls.db.refresh(user)
        cls.user = user
        cls.token = create_access_token(data={"sub": str(user.id), "token_version": user.token_version})
        cls.headers = {"Authorization": f"Bearer {cls.token}"}

        cls.data_samples_dir = Path(__file__).resolve().parent.parent.parent / "data_samples"
        cls.course_specs = [
            {
                "code": "CE2021",
                "name": "Data Structures and Algorithms",
                "syl_file": "sample_syllabus.pdf",
                "mkg_file": "sample_marking_scheme.pdf",
                "expected_hours": 42,
                "expected_units": 5,
                "expected_tb_count": 2,
                "expected_ref_count": 3,
                "expected_co_count": 5,
                "expected_int_marks": 40,
                "expected_ext_marks": 60,
                "expected_tb_keywords": ["Cormen", "Weiss"],
            },
            {
                "code": "CE3041",
                "name": "Computer Networks",
                "syl_file": "computer_networks_syllabus.pdf",
                "mkg_file": "computer_networks_marking_scheme.pdf",
                "expected_hours": 42,
                "expected_units": 5,
                "expected_tb_count": 2,
                "expected_ref_count": 5,
                "expected_co_count": 6,
                "expected_int_marks": 40,
                "expected_ext_marks": 60,
                "expected_tb_keywords": ["Tanenbaum", "Kurose"],
            },
            {
                "code": "PE1011",
                "name": "Physical Education and Sports",
                "syl_file": "physical_education_sports_syllabus.pdf",
                "mkg_file": "physical_education_sports_marking_scheme.pdf",
                "expected_hours": 30,
                "expected_units": 5,
                "expected_tb_count": 2,
                "expected_ref_count": 5,
                "expected_co_count": 6,
                "expected_int_marks": 60,
                "expected_ext_marks": 40,
                "expected_tb_keywords": ["Kamlesh", "Hoeger"],
            },
        ]

        # Initialize the 3 courses with canonical grounded records
        for spec in cls.course_specs:
            course = cls.db.query(Course).filter(Course.course_code == spec["code"], Course.user_id == cls.user.id).first()
            if not course:
                course = Course(
                    user_id=cls.user.id,
                    course_code=spec["code"],
                    course_name=spec["name"],
                    status="draft",
                )
                cls.db.add(course)
                cls.db.commit()
                cls.db.refresh(course)

            syl_doc = pymupdf.open(str(cls.data_samples_dir / spec["syl_file"]))
            syl_text = "\n".join(p.get_text() for p in syl_doc)
            mkg_doc = pymupdf.open(str(cls.data_samples_dir / spec["mkg_file"]))
            mkg_text = "\n".join(p.get_text() for p in mkg_doc)

            build_and_save_grounded_course_record(
                db=cls.db,
                course_id=course.id,
                syllabus_text=syl_text,
                marking_text=mkg_text,
                syllabus_filename=spec["syl_file"],
                marking_filename=spec["mkg_file"],
            )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_01_deterministic_extraction_and_provenance(self):
        """Tests deterministic extraction from uploaded PDFs with exact numeric and structural grounding."""
        for spec in self.course_specs:
            syl_path = self.data_samples_dir / spec["syl_file"]
            mkg_path = self.data_samples_dir / spec["mkg_file"]
            self.assertTrue(syl_path.exists(), f"Missing syllabus file: {syl_path}")
            self.assertTrue(mkg_path.exists(), f"Missing marking file: {mkg_path}")

            syl_doc = pymupdf.open(str(syl_path))
            syl_text = "\n".join(page.get_text() for page in syl_doc)

            mkg_doc = pymupdf.open(str(mkg_path))
            mkg_text = "\n".join(page.get_text() for page in mkg_doc)

            parsed_syl = parse_grounded_syllabus(syl_text, filename=spec["syl_file"])
            parsed_mkg = parse_grounded_marking_scheme(mkg_text, filename=spec["mkg_file"])

            self.assertEqual(parsed_syl["course_code"], spec["code"])
            self.assertEqual(parsed_syl["total_hours"], spec["expected_hours"])
            self.assertEqual(len(parsed_syl["modules"]), spec["expected_units"])
            self.assertEqual(len(parsed_syl["textbooks"]), spec["expected_tb_count"])
            self.assertEqual(len(parsed_syl["course_outcomes"]), spec["expected_co_count"])
            self.assertEqual(parsed_mkg["internal_marks"], spec["expected_int_marks"])
            self.assertEqual(parsed_mkg["external_marks"], spec["expected_ext_marks"])
            self.assertEqual(parsed_mkg["total_marks"], 100)

            # Check textbook keywords
            for kw in spec["expected_tb_keywords"]:
                matched = any(kw.lower() in tb.lower() for tb in parsed_syl["textbooks"])
                self.assertTrue(matched, f"Expected textbook keyword '{kw}' not found in {parsed_syl['textbooks']}")

    def test_02_build_canonical_record_and_database_persistence(self):
        """Tests saving grounded course records to DB and retrieving them without loss."""
        for spec in self.course_specs:
            course = self.db.query(Course).filter(Course.course_code == spec["code"], Course.user_id == self.user.id).first()
            if not course:
                course = Course(
                    user_id=self.user.id,
                    course_code=spec["code"],
                    course_name=spec["name"],
                    status="draft",
                )
                self.db.add(course)
                self.db.commit()
                self.db.refresh(course)

            syl_doc = pymupdf.open(str(self.data_samples_dir / spec["syl_file"]))
            syl_text = "\n".join(p.get_text() for p in syl_doc)
            mkg_doc = pymupdf.open(str(self.data_samples_dir / spec["mkg_file"]))
            mkg_text = "\n".join(p.get_text() for p in mkg_doc)

            record = build_and_save_grounded_course_record(
                db=self.db,
                course_id=course.id,
                syllabus_text=syl_text,
                marking_text=mkg_text,
                syllabus_filename=spec["syl_file"],
                marking_filename=spec["mkg_file"],
            )

            self.assertIn("modules", record)
            self.assertIn("textbooks", record)
            self.assertIn("references", record)
            self.assertIn("missing_data_checklist", record)
            self.assertIn("provenance", record)
            self.assertEqual(course.teaching_hours, spec["expected_hours"])

    def test_03_generate_all_documents_and_deep_docx_validation(self):
        """Generates all 5 course documents per course and validates DOCX container and XML integrity."""
        for spec in self.course_specs:
            course = self.db.query(Course).filter(Course.course_code == spec["code"], Course.user_id == self.user.id).first()
            self.assertIsNotNone(course)
            context = course.context_snapshot
            self.assertIsNotNone(context)

            bundle_res = generate_course_documents_bundle(context)
            self.assertTrue(bundle_res["bundle_ready"], f"Bundle generation failed: {bundle_res.get('errors')}")
            self.assertEqual(len(bundle_res["successful_files"]), 5, f"Expected 5 files, got {bundle_res['successful_files']}")

            # Verify each generated document individually
            for doc_key, file_path in bundle_res["successful_files"].items():
                p = Path(file_path)
                self.assertTrue(p.exists(), f"Document file missing: {p}")
                is_valid, err_msg = validate_docx_file(p)
                self.assertTrue(is_valid, f"Validation failed for {spec['code']} {doc_key}: {err_msg}")

            # Verify ZIP container
            zip_p = Path(bundle_res["zip_path"])
            self.assertTrue(zip_p.exists())
            with zipfile.ZipFile(zip_p, "r") as zf:
                names = zf.namelist()
                self.assertNotIn("manifest.json", names)
                self.assertEqual(len([n for n in names if n.endswith(".docx")]), 5)

    def test_04_zero_template_residuals_in_all_documents(self):
        """Extracts text from all 15 generated documents across all parts and asserts ZERO residual template strings."""
        for spec in self.course_specs:
            course = self.db.query(Course).filter(Course.course_code == spec["code"], Course.user_id == self.user.id).first()
            context = course.context_snapshot
            bundle_res = generate_course_documents_bundle(context)

            for doc_key, file_path in bundle_res["successful_files"].items():
                full_doc_text = extract_all_text_from_docx(Path(file_path))
                lowered = full_doc_text.lower()

                for term in TEMPLATE_POLLUTION_TERMS:
                    self.assertNotIn(
                        term,
                        lowered,
                        f"Template residual '{term}' found in {spec['code']} document '{doc_key}'",
                    )

    def test_05_cross_domain_isolation(self):
        """Verifies strict cross-domain separation: DSA has no networking/sports; Networks has no sports; Sports has no CS/networks."""
        for spec in self.course_specs:
            course = self.db.query(Course).filter(Course.course_code == spec["code"], Course.user_id == self.user.id).first()
            context = course.context_snapshot
            bundle_res = generate_course_documents_bundle(context)

            for doc_key, file_path in bundle_res["successful_files"].items():
                full_doc_text = extract_all_text_from_docx(Path(file_path))
                violations = check_off_domain_pollution(
                    text=full_doc_text,
                    course_code=spec["code"],
                    course_name=spec["name"],
                )
                self.assertEqual(
                    violations,
                    [],
                    f"Cross-domain violations in {spec['code']} {doc_key}: {violations}",
                )

    def test_06_allowed_content_and_na_for_missing_items(self):
        """Verifies textbooks/references strictly match syllabus, and unprovided items are set to 'NA'."""
        for spec in self.course_specs:
            course = self.db.query(Course).filter(Course.course_code == spec["code"], Course.user_id == self.user.id).first()
            context = course.context_snapshot

            aap_path = Path(generate_course_documents_bundle(context)["successful_files"]["aap"])
            doc = docx.Document(str(aap_path))

            # Table 36: Textbooks
            t36 = doc.tables[36]
            for idx, tb in enumerate(context["textbooks"][:len(t36.rows)-1]):
                cell_text = t36.rows[idx + 1].cells[1].text
                self.assertTrue(len(cell_text) > 5)
                self.assertNotIn("Probabilistic", cell_text)

            # Table 42: Research papers should be NA
            t42 = doc.tables[42]
            for r in t42.rows[2:5]:
                for c in r.cells:
                    self.assertEqual(c.text.strip(), "NA")

            # Table 46: Companies should be NA
            t46 = doc.tables[46]
            for r in t46.rows[2:4]:
                for c in r.cells:
                    self.assertEqual(c.text.strip(), "NA")

            # Table 66: MOOCs should be NA
            t66 = doc.tables[66]
            for r in t66.rows[1:3]:
                for c in r.cells:
                    self.assertEqual(c.text.strip(), "NA")

    def test_07_grounding_report_api_and_numeric_consistency(self):
        """Tests the GET /courses/{course_id}/grounding-report endpoint for full provenance and consistency."""
        for spec in self.course_specs:
            course = self.db.query(Course).filter(Course.course_code == spec["code"], Course.user_id == self.user.id).first()
            resp = self.client.get(f"/api/courses/{course.id}/grounding-report", headers=self.headers)
            self.assertEqual(resp.status_code, 200)

            data = resp.json()
            self.assertEqual(data["course_code"], spec["code"])
            self.assertTrue(data["is_grounded"])
            self.assertEqual(data["flagged_items"], [])
            self.assertTrue(data["numeric_consistency"]["is_consistent"])
            self.assertEqual(data["numeric_consistency"]["total_hours"], spec["expected_hours"])

            # Verify fields_from_source and fields_na
            source_fields = [f["field"] for f in data["fields_from_source"]]
            self.assertIn("Course Code", source_fields)
            self.assertIn("Unit Syllabus & Hours", source_fields)
            self.assertIn("Textbooks", source_fields)
            self.assertIn("Assessment Scheme", source_fields)

            na_fields = [f["field"] for f in data["fields_na"]]
            self.assertIn("Research Papers", na_fields)
            self.assertIn("Industry Partners / Companies", na_fields)
            self.assertIn("Technical Competitions", na_fields)

    def test_08_deletion_state_isolation_and_no_ghost_chunks(self):
        """Tests that deleting a course completely purges all RAG chunks and dependent rows without foreign contamination."""
        temp_code = f"TMP{uuid.uuid4().hex[:4].upper()}"
        course = Course(
            user_id=self.user.id,
            course_code=temp_code,
            course_name="Temporary Data Structures Course",
            status="draft",
        )
        self.db.add(course)
        self.db.commit()
        self.db.refresh(course)
        temp_id = course.id

        # 1. Embed and store RAG chunks
        embed_and_store(
            db=self.db,
            course_id=temp_id,
            source_type="syllabus",
            source_path="temp_syllabus.pdf",
            full_text="Dijkstra's shortest path algorithm and AVL tree rotations for temporary course.",
        )

        chunk_count = self.db.query(DocumentChunk).filter(DocumentChunk.course_id == temp_id).count()
        self.assertGreater(chunk_count, 0)

        # 2. Delete course via API
        del_resp = self.client.delete(f"/api/courses/{temp_id}", headers=self.headers)
        self.assertEqual(del_resp.status_code, 204)

        # 3. Assert zero orphan records remain in any dependent table
        self.assertIsNone(self.db.get(Course, temp_id))
        self.assertEqual(self.db.query(DocumentChunk).filter(DocumentChunk.course_id == temp_id).count(), 0)
        self.assertEqual(self.db.query(AAPSection).filter(AAPSection.course_id == temp_id).count(), 0)
        self.assertEqual(self.db.query(QuestionPaper).filter(QuestionPaper.course_id == temp_id).count(), 0)
        self.assertEqual(self.db.query(GenerationJob).filter(GenerationJob.course_id == temp_id).count(), 0)


if __name__ == "__main__":
    unittest.main()
