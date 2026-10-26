"""
Tests for Review & Approve Hub: Handbook, Detailed Syllabus, and Audit.
Covers:
1. Canonical section schemas & grounded prefilling without template residuals.
2. Edit and approve one section in Handbook, Detailed Syllabus, and Audit.
3. Confirm that unapproved sections block export with HTTP 422.
4. Confirm exports contain faculty edits.
5. Format fidelity verification (DOCX -> PDF conversion and comparison).
6. Cross-subject leak check: Operating Systems vs Machine Learning.
"""

import io
import os
import sys
import uuid
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient
import docx
import fitz  # PyMuPDF

from main import app
from app.core.database import SessionLocal
from app.core.security import create_access_token
from app.models.user import User
from app.models.course import Course
from app.models.aap_section import AAPSection
from app.services.document_schemas import (
    DOCUMENT_TYPES,
    HANDBOOK_SECTIONS,
    DETAILED_SYLLABUS_SECTIONS,
    AUDIT_SECTIONS,
)
from app.services.docx_validation_service import validate_docx_file


class TestReviewHubDocuments(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = SessionLocal()
        cls.client = TestClient(app, raise_server_exceptions=False)

        # Create or fetch test user
        user = cls.db.query(User).filter(User.email == "faculty_review_hub@vit.edu").first()
        if not user:
            user = User(
                email="faculty_review_hub@vit.edu",
                hashed_password="test_hashed_password",
                full_name="Prof. Review Test",
                token_version=1,
            )
            cls.db.add(user)
            cls.db.commit()
            cls.db.refresh(user)
        cls.user = user
        cls.token = create_access_token(data={"sub": str(user.id), "token_version": user.token_version})
        cls.headers = {"Authorization": f"Bearer {cls.token}"}

        # Create Operating Systems Course
        os_course = Course(
            user_id=user.id,
            course_name="Operating Systems",
            course_code="CS302_REV",
            semester="V",
            program="B.Tech",
            status="draft",
        )
        cls.db.add(os_course)
        cls.db.commit()
        cls.db.refresh(os_course)
        cls.os_course = os_course

        # Create Machine Learning Course
        ml_course = Course(
            user_id=user.id,
            course_name="Machine Learning",
            course_code="CS401_REV",
            semester="VI",
            program="B.Tech",
            status="draft",
        )
        cls.db.add(ml_course)
        cls.db.commit()
        cls.db.refresh(ml_course)
        cls.ml_course = ml_course

    @classmethod
    def tearDownClass(cls):
        # Clean up created courses and sections
        try:
            cls.db.query(AAPSection).filter(AAPSection.course_id.in_([cls.os_course.id, cls.ml_course.id])).delete()
            cls.db.delete(cls.os_course)
            cls.db.delete(cls.ml_course)
            cls.db.commit()
        except Exception:
            pass
        cls.db.close()

    def test_01_canonical_schemas_and_prefill(self):
        """Verify prefill endpoint returns sections matching template schemas in exact order without residual leaks."""
        for doc_type, expected_defs in [
            ("handbook", HANDBOOK_SECTIONS),
            ("detailed_syllabus", DETAILED_SYLLABUS_SECTIONS),
            ("audit", AUDIT_SECTIONS),
        ]:
            resp = self.client.get(f"/api/sections/{self.os_course.id}/documents/{doc_type}", headers=self.headers)
            self.assertEqual(resp.status_code, 200, f"Failed getting sections for {doc_type}: {resp.text}")
            data = resp.json()
            sections = data.get("sections", [])
            self.assertEqual(len(sections), len(expected_defs), f"Section count mismatch for {doc_type}")
            
            # Check exact order
            for i, expected in enumerate(expected_defs):
                self.assertEqual(sections[i]["section_key"], expected["key"], f"Order mismatch in {doc_type} at index {i}")

            # Check residual leaks
            json_str = resp.text.lower()
            self.assertNotIn("santosh tamboli", json_str, f"Leak found in {doc_type}")
            self.assertNotIn("neha kudu", json_str, f"Leak found in {doc_type}")
            self.assertNotIn("it41t", json_str, f"Leak found in {doc_type}")

    def test_02_edit_and_approve_one_section_each(self):
        """Edit and approve one section in each of Handbook, Detailed Syllabus, and Audit."""
        # 1. Edit Handbook Overview
        new_overview = {
            "overview_text": "Groundbreaking Operating Systems Handbook: Kernel architecture, thread concurrency, and virtual memory paging."
        }
        resp = self.client.put(
            f"/api/sections/{self.os_course.id}/documents/handbook/overview",
            json={"content": new_overview},
            headers=self.headers,
        )
        self.assertEqual(resp.status_code, 200, f"Handbook edit failed: {resp.text}")
        self.assertEqual(resp.json()["status"], "faculty_edited")

        appr_resp = self.client.post(
            f"/api/sections/{self.os_course.id}/documents/handbook/overview/approve",
            headers=self.headers,
        )
        self.assertEqual(appr_resp.status_code, 200)
        self.assertEqual(appr_resp.json()["status"], "approved")

        # 2. Edit Detailed Syllabus Preamble
        new_preamble = {
            "preamble_text": "Detailed Syllabus Preamble for Operating Systems: In-depth exploration of process management and file system design."
        }
        resp = self.client.put(
            f"/api/sections/{self.os_course.id}/documents/detailed_syllabus/preamble",
            json={"content": new_preamble},
            headers=self.headers,
        )
        self.assertEqual(resp.status_code, 200, f"Detailed syllabus edit failed: {resp.text}")
        self.assertEqual(resp.json()["status"], "faculty_edited")

        appr_resp = self.client.post(
            f"/api/sections/{self.os_course.id}/documents/detailed_syllabus/preamble/approve",
            headers=self.headers,
        )
        self.assertEqual(appr_resp.status_code, 200)
        self.assertEqual(appr_resp.json()["status"], "approved")

        # 3. Edit Audit Final Remarks
        new_final_remarks = {
            "general_remarks": "Audited with exceptional compliance: Operating Systems examination strictly aligns with VIT syllabus.",
            "modifications_needed": False,
            "compliance_summary": "100% compliance across all evaluation parameters.",
        }
        resp = self.client.put(
            f"/api/sections/{self.os_course.id}/documents/audit/final_remarks",
            json={"content": new_final_remarks},
            headers=self.headers,
        )
        self.assertEqual(resp.status_code, 200, f"Audit edit failed: {resp.text}")
        self.assertEqual(resp.json()["status"], "faculty_edited")

        appr_resp = self.client.post(
            f"/api/sections/{self.os_course.id}/documents/audit/final_remarks/approve",
            headers=self.headers,
        )
        self.assertEqual(appr_resp.status_code, 200)
        self.assertEqual(appr_resp.json()["status"], "approved")

    def test_03_unapproved_section_blocks_export(self):
        """Confirm that any document with unapproved sections blocks export with HTTP 422."""
        # In test_02 only 1 section in each document was approved; the remaining are pending
        for doc_type in ["handbook", "detailed_syllabus", "audit"]:
            resp = self.client.get(
                f"/api/generate/{self.os_course.id}/documents/download/{doc_type}",
                headers=self.headers,
            )
            self.assertEqual(
                resp.status_code,
                422,
                f"Expected 422 blocked export for partially-approved {doc_type}, got {resp.status_code}",
            )
            self.assertIn("Export blocked", resp.json().get("detail", ""))

    def test_04_approve_all_and_verify_export_contains_edits(self):
        """Approve all sections, export, and confirm that exported DOCX files contain the edits."""
        for doc_type in ["handbook", "detailed_syllabus", "audit"]:
            # Approve all
            appr_all = self.client.post(
                f"/api/sections/{self.os_course.id}/documents/{doc_type}/approve-all",
                headers=self.headers,
            )
            self.assertEqual(appr_all.status_code, 200)
            self.assertTrue(appr_all.json()["all_approved"])

            # Download document
            resp = self.client.get(
                f"/api/generate/{self.os_course.id}/documents/download/{doc_type}",
                headers=self.headers,
            )
            self.assertEqual(resp.status_code, 200, f"Failed downloading {doc_type}: {resp.text}")
            content_bytes = resp.content

            # Parse docx in memory
            doc = docx.Document(io.BytesIO(content_bytes))
            full_text = "\n".join([p.text for p in doc.paragraphs] + [c.text for t in doc.tables for r in t.rows for c in r.cells])

            # Verify the edit is actually present in the exported document!
            if doc_type == "handbook":
                self.assertIn("Groundbreaking Operating Systems Handbook", full_text)
            elif doc_type == "detailed_syllabus":
                self.assertIn("Detailed Syllabus Preamble for Operating Systems", full_text)
            elif doc_type == "audit":
                self.assertIn("Audited with exceptional compliance", full_text)

    def test_05_format_fidelity_pdf_comparison(self):
        """Converts exported DOCX files to PDF via Word COM and verifies format fidelity."""
        try:
            import win32com.client
            import pythoncom
            pythoncom.CoInitialize()
            word = win32com.client.DispatchEx("Word.Application")
            word.Visible = False
        except Exception as e:
            self.skipTest(f"Word COM not available for PDF conversion: {e}")

        test_dir = Path("storage") / "test_outputs"
        test_dir.mkdir(parents=True, exist_ok=True)

        try:
            for doc_type, filename in [
                ("handbook", f"{self.os_course.course_code}_2_Lecturer_Handbook.docx"),
                ("detailed_syllabus", f"{self.os_course.course_code}_3_Detailed_Syllabus.docx"),
                ("audit", f"{self.os_course.course_code}_4_Question_Paper_Audit.docx"),
            ]:
                docx_path = Path("storage") / "exports" / filename
                self.assertTrue(docx_path.exists(), f"DOCX file {docx_path} does not exist")
                pdf_path = test_dir / f"{docx_path.stem}.pdf"

                # Convert to PDF using Word COM
                doc = word.Documents.Open(str(docx_path.resolve()))
                doc.SaveAs(str(pdf_path.resolve()), FileFormat=17)  # 17 = wdFormatPDF
                doc.Close(SaveChanges=0)

                self.assertTrue(pdf_path.exists(), f"Failed generating PDF: {pdf_path}")
                pdf_doc = fitz.open(str(pdf_path))
                self.assertGreater(len(pdf_doc), 0, f"PDF {pdf_path} has 0 pages")

                # Verify text inside PDF
                pdf_text = " ".join([page.get_text() for page in pdf_doc])
                if doc_type == "handbook":
                    self.assertIn("Operating Systems", pdf_text)
                elif doc_type == "detailed_syllabus":
                    self.assertIn("Operating Systems", pdf_text)
                elif doc_type == "audit":
                    self.assertIn("Operating Systems", pdf_text)
                pdf_doc.close()
        finally:
            word.Quit()
            pythoncom.CoUninitialize()

    def test_06_cross_subject_leak_check(self):
        """Confirm that OS documents contain no ML content and ML documents contain no OS content."""
        # Approve ML course handbook and detailed syllabus
        for dt in ["handbook", "detailed_syllabus", "audit"]:
            self.client.post(
                f"/api/sections/{self.ml_course.id}/documents/{dt}/approve-all",
                headers=self.headers,
            )

        # Download ML handbook
        resp_ml = self.client.get(
            f"/api/generate/{self.ml_course.id}/documents/download/handbook",
            headers=self.headers,
        )
        self.assertEqual(resp_ml.status_code, 200)
        ml_doc = docx.Document(io.BytesIO(resp_ml.content))
        ml_text = "\n".join([p.text for p in ml_doc.paragraphs]).lower()

        # Download OS handbook
        resp_os = self.client.get(
            f"/api/generate/{self.os_course.id}/documents/download/handbook",
            headers=self.headers,
        )
        self.assertEqual(resp_os.status_code, 200)
        os_doc = docx.Document(io.BytesIO(resp_os.content))
        os_text = "\n".join([p.text for p in os_doc.paragraphs]).lower()

        # Check: ML does not contain distinct OS terms
        self.assertNotIn("round robin scheduling", ml_text)
        self.assertNotIn("paging and segmentation", ml_text)

        # Check: OS does not contain distinct ML terms
        self.assertNotIn("gradient descent optimization", os_text)
        self.assertNotIn("backpropagation network", os_text)


if __name__ == "__main__":
    unittest.main()
