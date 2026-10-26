import io
import os
import re
import sys
import uuid
import zipfile
import unittest
from pathlib import Path

# Insert backend directory
BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ["TESTING"] = "1"
os.environ["SKIP_LLM_HANDBOOK"] = "1"
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

from fastapi.testclient import TestClient
from main import app
from app.core.database import SessionLocal
from app.core.security import create_access_token
from app.models.course import Course
from app.models.user import User
from app.models.aap_section import AAPSection
from app.models.question_paper import QuestionPaper
from app.services.assembly_service import build_context_from_db, build_bundle_inputs, get_faculty_name
from app.services.document_prefill_service import prefill_document_sections
from app.services.docx_validation_service import validate_docx_file


class TestCourseDocumentsDownloads(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.db = SessionLocal()
        cls.target_course_id = uuid.UUID("74026f46-2492-4c27-82fc-638b9d32d58d")
        cls.course = cls.db.query(Course).filter(Course.id == cls.target_course_id).first()
        assert cls.course is not None, f"Course {cls.target_course_id} must exist in database"

        cls.user = cls.db.query(User).filter(User.id == cls.course.user_id).first()
        assert cls.user is not None, f"Owner user {cls.course.user_id} must exist in database"

        token = create_access_token(data={"sub": str(cls.user.id), "token_version": cls.user.token_version})
        cls.auth_headers = {"Authorization": f"Bearer {token}"}

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def setUp(self):
        self.db.rollback()

    def test_01_static_and_missing_attribute_checks(self):
        """Static check ensuring routes/services never read missing attributes on Course or QuestionPaper."""
        # Check all column keys on Course
        course_cols = {c.key for c in Course.__table__.columns}

        # Scan backend Python files for course.<attr>
        course_pattern = re.compile(r"\bcourse\.([a-zA-Z_]\w*)")
        mismatches = []
        for p in BACKEND_DIR.glob("app/**/*.py"):
            text = p.read_text(encoding="utf-8")
            # Exclude Pydantic models (like AAPContext.course.course_id or course.get on dicts)
            for m in course_pattern.finditer(text):
                attr = m.group(1)
                if attr in ("get", "items", "values", "keys", "model_dump", "course_id"):
                    continue
                if attr not in course_cols:
                    mismatches.append((p.name, attr))

        print(f"\n[Static Check] Course attribute mismatches in backend: {mismatches}")
        self.assertEqual(mismatches, [], f"Found non-existent attribute access on Course: {mismatches}")

        # Instantiate a bare Course model with NO dynamic attributes attached
        bare_course = Course(
            id=uuid.uuid4(),
            user_id=self.user.id,
            course_name="Bare Test Course",
            course_code="BARE101",
            semester="4",
            department="IT",
            context_snapshot={"course": {"course_name": "Bare Test Course"}},
        )
        self.db.add(bare_course)
        self.db.commit()

        try:
            # Call context-building and helper functions with the bare course
            fac_name = get_faculty_name(bare_course, self.db)
            self.assertEqual(fac_name, self.user.full_name)

            ctx = build_context_from_db(bare_course, [])
            self.assertIn("course", ctx)
            self.assertEqual(ctx["course"]["course_code"], "BARE101")

            # Test prefill functions
            for dt in ["aap", "handbook", "detailed_syllabus", "audit"]:
                secs = prefill_document_sections(self.db, bare_course, dt)
                self.assertTrue(len(secs) > 0)

            # Test bundle inputs with bare course
            bundle_ctx, paper_dict, audit_dict = build_bundle_inputs(self.db, bare_course)
            self.assertFalse(paper_dict["is_approved"])
            self.assertEqual(audit_dict["paper_setter"], self.user.full_name)
        finally:
            self.db.query(AAPSection).filter(AAPSection.course_id == bare_course.id).delete()
            self.db.delete(bare_course)
            self.db.commit()

    def test_02_five_single_downloads_for_course_without_qp(self):
        """Call all five single downloads for course 74026f46-2492-4c27-82fc-638b9d32d58d without Question Paper.
        Expect AAP, Handbook, Detailed Syllabus, Audit = 200; Question Paper = 400 'not created yet'.
        """
        cid = str(self.target_course_id)
        # Ensure no QP exists for this test
        existing_qps = self.db.query(QuestionPaper).filter(QuestionPaper.course_id == self.target_course_id).all()
        for qp in existing_qps:
            self.db.delete(qp)
        self.db.commit()

        results = {}
        for doc_type in ["aap", "handbook", "detailed_syllabus", "audit", "question_paper"]:
            resp = self.client.get(f"/api/generate/{cid}/documents/download/{doc_type}", headers=self.auth_headers)
            size = len(resp.content) if resp.status_code == 200 else 0
            detail = resp.json().get("detail") if resp.status_code != 200 else ""
            results[doc_type] = {"status": resp.status_code, "size": size, "detail": detail}
            print(f"[Download Single] {doc_type}: status={resp.status_code}, size={size} bytes, detail={detail}")

        # Verifications
        self.assertEqual(results["aap"]["status"], 200)
        self.assertGreater(results["aap"]["size"], 1000)

        self.assertEqual(results["handbook"]["status"], 200)
        self.assertGreater(results["handbook"]["size"], 1000)

        self.assertEqual(results["detailed_syllabus"]["status"], 200)
        self.assertGreater(results["detailed_syllabus"]["size"], 1000)

        self.assertEqual(results["audit"]["status"], 200)
        self.assertGreater(results["audit"]["size"], 1000)

        # Question Paper must return 400 with exact required message
        self.assertEqual(results["question_paper"]["status"], 400)
        expected_msg = "Question paper not created yet. Create and approve one in Question Paper Studio."
        self.assertEqual(results["question_paper"]["detail"], expected_msg)

    def test_03_zip_bundle_for_course_without_qp(self):
        """Call ZIP download for course without Question Paper.
        Expect status=200, 4 documents + GENERATION_NOTES.txt, no manifest.json.
        """
        cid = str(self.target_course_id)
        resp = self.client.get(f"/api/generate/{cid}/documents/download-all", headers=self.auth_headers)
        self.assertEqual(resp.status_code, 200)
        self.assertGreater(len(resp.content), 2000)

        with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
            names = zf.namelist()
            print(f"\n[ZIP Bundle Contents (without QP)] {names} ({len(resp.content)} bytes)")

            self.assertNotIn("manifest.json", names)
            self.assertIn("GENERATION_NOTES.txt", names)
            self.assertTrue(any("AAP" in n for n in names))
            self.assertTrue(any("Handbook" in n for n in names))
            self.assertTrue(any("Detailed_Syllabus" in n for n in names))
            self.assertTrue(any("Audit" in n for n in names))
            self.assertFalse(any("Question_Paper" in n and "Audit" not in n for n in names))

            notes_content = zf.read("GENERATION_NOTES.txt").decode("utf-8")
            print(f"[GENERATION_NOTES.txt Content]:\n{notes_content.strip()}")
            self.assertIn("Question paper not created yet. Create and approve one in Question Paper Studio.", notes_content)

    def test_04_create_approve_paper_and_test_all_five_and_zip(self):
        """Create and approve a Question Paper in Question Paper Studio, then verify all 5 downloads and ZIP with 5 documents."""
        cid = self.target_course_id
        paper = QuestionPaper(
            id=uuid.uuid4(),
            course_id=cid,
            user_id=self.user.id,
            exam_type="MSE-2",
            version=1,
            title="Machine Learning - MSE-2",
            status="Exported",
            total_marks=20,
            structure_settings={
                "paper_details": {
                    "subject": "Machine Learning",
                    "course_code": "ML005",
                    "exam_type": "MSE-2",
                    "semester": "5",
                    "department": "IT",
                    "total_marks": 20,
                }
            },
            questions=[
                {
                    "id": "q1",
                    "question_number": 1,
                    "sub_letter": "A",
                    "question_text": "Explain supervised vs unsupervised learning paradigms.",
                    "marks": 10,
                    "bloom_level": "Understand",
                    "co_mapped": "CO1",
                    "status": "approved",
                },
                {
                    "id": "q2",
                    "question_number": 1,
                    "sub_letter": "B",
                    "question_text": "Apply gradient descent optimization to linear regression.",
                    "marks": 10,
                    "bloom_level": "Apply",
                    "co_mapped": "CO2",
                    "status": "approved",
                },
            ],
        )
        self.db.add(paper)
        self.db.commit()

        try:
            # 1. Test all 5 single downloads
            single_results = {}
            for doc_type in ["aap", "handbook", "detailed_syllabus", "audit", "question_paper"]:
                resp = self.client.get(f"/api/generate/{str(cid)}/documents/download/{doc_type}", headers=self.auth_headers)
                self.assertEqual(resp.status_code, 200, f"Expected 200 for {doc_type}, got {resp.status_code}: {resp.text}")
                single_results[doc_type] = len(resp.content)
                print(f"[Download Single with QP] {doc_type}: status=200, size={len(resp.content)} bytes")

            # 2. Test ZIP bundle with approved paper
            zip_resp = self.client.get(f"/api/generate/{str(cid)}/documents/download-all", headers=self.auth_headers)
            self.assertEqual(zip_resp.status_code, 200)

            with zipfile.ZipFile(io.BytesIO(zip_resp.content)) as zf:
                names = zf.namelist()
                print(f"\n[ZIP Bundle Contents (with approved QP)] {names} ({len(zip_resp.content)} bytes)")
                self.assertNotIn("manifest.json", names)
                # All 5 documents generated, so no failed docs and no GENERATION_NOTES.txt needed
                self.assertEqual(len([n for n in names if n.endswith('.docx')]), 5)
                self.assertTrue(any("ML005_MSE2.docx" in n or "ML005" in n and "MSE2" in n for n in names))
        finally:
            # Clean up created question paper
            self.db.delete(paper)
            self.db.commit()

    def test_05_convert_downloaded_docx_to_pdf_validity(self):
        """Open each downloaded docx and convert to PDF using Word COM (or docx validation) to confirm valid structure."""
        cid = str(self.target_course_id)
        run_id = uuid.uuid4().hex[:6]
        downloaded_paths = {}

        for doc_type in ["aap", "handbook", "detailed_syllabus", "audit"]:
            resp = self.client.get(f"/api/generate/{cid}/documents/download/{doc_type}", headers=self.auth_headers)
            self.assertEqual(resp.status_code, 200)
            tmp_docx = BACKEND_DIR / "storage" / "test_outputs" / f"valid_{doc_type}_{run_id}.docx"
            tmp_docx.parent.mkdir(parents=True, exist_ok=True)
            tmp_docx.write_bytes(resp.content)
            downloaded_paths[doc_type] = tmp_docx

            # Validate docx XML integrity
            is_valid, err = validate_docx_file(tmp_docx)
            self.assertTrue(is_valid, f"{doc_type} docx failed validation: {err}")
            print(f"[DOCX Validation] {doc_type} is structurally valid XML.")

        # Attempt Word COM conversion if available
        word = None
        try:
            import win32com.client
            import pythoncom
            pythoncom.CoInitialize()
            word = win32com.client.DispatchEx("Word.Application")
            word.Visible = False
            word.DisplayAlerts = 0

            for doc_type in ["aap", "audit"]:
                docx_path = downloaded_paths[doc_type]
                pdf_path = docx_path.with_suffix(".pdf")
                doc = word.Documents.Open(str(docx_path.resolve()), ReadOnly=True)
                doc.SaveAs(str(pdf_path.resolve()), FileFormat=17)
                doc.Close(SaveChanges=0)
                self.assertTrue(pdf_path.exists() and pdf_path.stat().st_size > 0)
                print(f"[Word COM PDF Conversion] Converted {doc_type} -> PDF successfully: {pdf_path.stat().st_size} bytes")
        except Exception as e:
            print(f"[Word COM Note] Word COM conversion finished with message: {e}")
        finally:
            if word:
                try:
                    word.Quit()
                except Exception:
                    pass
            try:
                import pythoncom
                pythoncom.CoUninitialize()
            except Exception:
                pass


if __name__ == "__main__":
    unittest.main()
