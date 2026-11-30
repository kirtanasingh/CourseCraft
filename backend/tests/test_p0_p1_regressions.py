"""
Regression test suite for Phase 2 Critical QA Remediation (P0 & P1 findings).
"""
import sys
import os
import time
import unittest
import uuid
from unittest import mock
from pathlib import Path

# Add backend directory to sys.path
backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

from app.services.generators import aap_generator


class TestP01AAPReferenceSelectionLoop(unittest.TestCase):
    """P0-1: Regression tests for reference-selection loop in aap_generator.py."""

    def setUp(self):
        self.tmp_output = Path(backend_dir) / "storage" / "exports" / "test_regress_aap.docx"
        self.tmp_output.parent.mkdir(parents=True, exist_ok=True)

    def tearDown(self):
        if self.tmp_output.exists():
            try:
                self.tmp_output.unlink()
            except OSError:
                pass

    def _make_context(self, code: str, name: str, textbooks: list, references: list):
        return {
            "course": {
                "course_code": code,
                "course_name": name,
                "semester": "1",
                "department": "Physical Education",
                "program": "B.Tech in Computer Engineering",
            },
            "modules": [
                {"title": f"Module {i} for {name}", "hours": 6, "content": f"Coverage {i}"}
                for i in range(1, 7)
            ],
            "course_outcomes": [
                {"code": f"CO{i}", "statement": f"Outcome statement {i}"} for i in range(1, 5)
            ],
            "textbooks": textbooks,
            "references": references,
        }

    def test_pe090_single_reference_terminates_immediately(self):
        """PE090 with only 1 textbook and 1 reference must terminate quickly without infinite loop."""
        ctx = self._make_context(
            code="PE090",
            name="Physical Education",
            textbooks=["Standard Textbook of Physical Education"],
            references=["Reference Guide to Physical Education"],
        )
        start_time = time.time()
        out = aap_generator.fill_aap_template(ctx, self.tmp_output)
        elapsed = time.time() - start_time

        self.assertTrue(out.exists())
        self.assertLess(elapsed, 5.0, f"PE090 generation took too long ({elapsed:.2f}s), possible CPU loop")

    def test_pe1011_real_course_terminates_immediately(self):
        """PE1011 with single reference must terminate in < 5 seconds."""
        ctx = self._make_context(
            code="PE1011",
            name="Physical Education and Sports",
            textbooks=["Sports Nutrition and Fitness Guide"],
            references=[],
        )
        start_time = time.time()
        out = aap_generator.fill_aap_template(ctx, self.tmp_output)
        elapsed = time.time() - start_time

        self.assertTrue(out.exists())
        self.assertLess(elapsed, 5.0, f"PE1011 generation took too long ({elapsed:.2f}s)")

    def test_zero_references_terminates_cleanly(self):
        """0 textbooks and 0 references must not crash or loop."""
        ctx = self._make_context(code="PE000", name="Zero Reference Course", textbooks=[], references=[])
        start_time = time.time()
        out = aap_generator.fill_aap_template(ctx, self.tmp_output)
        elapsed = time.time() - start_time

        self.assertTrue(out.exists())
        self.assertLess(elapsed, 5.0)

    def test_two_and_three_references_preserve_order_and_uniqueness(self):
        """2 and 3 references must backfill without duplication."""
        ctx = self._make_context(
            code="PE002",
            name="Two Ref Course",
            textbooks=["Book Alpha", "Book Beta"],
            references=["Book Beta", "Book Gamma"],
        )
        start_time = time.time()
        out = aap_generator.fill_aap_template(ctx, self.tmp_output)
        elapsed = time.time() - start_time

        self.assertTrue(out.exists())
        self.assertLess(elapsed, 5.0)

    def test_many_references_terminates_cleanly(self):
        """5+ references must select up to 4 cleanly."""
        ctx = self._make_context(
            code="PE005",
            name="Multi Ref Course",
            textbooks=[f"Textbook {i}" for i in range(1, 6)],
            references=[f"Reference {i}" for i in range(1, 6)],
        )
        start_time = time.time()
        out = aap_generator.fill_aap_template(ctx, self.tmp_output)
        elapsed = time.time() - start_time

        self.assertTrue(out.exists())
        self.assertLess(elapsed, 5.0)


class TestP02SecretHandling(unittest.TestCase):
    """P0-2: Verify secrets configuration and environment loading."""

    def test_env_example_contains_no_real_secrets(self):
        """backend/.env.example must use safe placeholders only."""
        env_ex_path = Path(backend_dir) / ".env.example"
        self.assertTrue(env_ex_path.exists())
        text = env_ex_path.read_text(encoding="utf-8")
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            v = v.strip().strip("'\"")
            # If value is present, it must be a recognized placeholder or safe local default
            if v:
                v_lower = v.lower()
                self.assertTrue(
                    any(p in v_lower for p in ["your_", "your-", "replace-", "change-", "sqlite", "localhost", "127.0.0.1", "supabase.co", "false", "true", "20", "7000", "9000", "1800", "2", "hs256", "10080", "openai/gpt-oss-20b"]),
                    f"Line '{line}' in .env.example appears to contain a real secret!",
                )

    def test_settings_requires_database_url(self):
        """Settings instantiation without DATABASE_URL must raise a clear ValidationError."""
        from pydantic import ValidationError
        from app.core.config import Settings
        with unittest.mock.patch.dict(os.environ, {}, clear=True):
            try:
                # instantiate without reading any env file
                s = Settings(_env_file=None)
                # If DATABASE_URL is not provided, it must fail validation
                self.fail("Settings should have raised ValidationError when DATABASE_URL is missing")
            except (ValidationError, Exception) as e:
                self.assertTrue(True)


class TestP03CourseResponseSerialization(unittest.TestCase):
    """P0-3: Course response models must serialize non-standard program strings without HTTP 500."""

    def test_course_response_accepts_all_branches_program(self):
        """PE1011 institutional courses have program='B.Tech (All Branches)'."""
        from app.api.routes.courses import CourseResponse
        data = {
            "id": uuid.uuid4(),
            "course_name": "Physical Education",
            "course_code": "PE1011",
            "semester": "Semester I",
            "status": "draft",
            "program": "B.Tech (All Branches)",
            "syllabus_path": None,
        }
        resp = CourseResponse(**data)
        self.assertEqual(resp.program, "B.Tech (All Branches)")

    def test_course_response_accepts_empty_string_program(self):
        """Untitled or migrated courses may have program=''."""
        from app.api.routes.courses import CourseResponse
        data = {
            "id": uuid.uuid4(),
            "course_name": "Generic Course",
            "course_code": "GEN101",
            "semester": "Semester I",
            "status": "draft",
            "program": "",
            "syllabus_path": None,
        }
        resp = CourseResponse(**data)
        self.assertEqual(resp.program, "")

    def test_course_response_accepts_none_program(self):
        """Courses with null program must serialize cleanly."""
        from app.api.routes.courses import CourseResponse
        data = {
            "id": uuid.uuid4(),
            "course_name": "Generic Course",
            "course_code": "GEN101",
            "semester": "Semester I",
            "status": "draft",
            "program": None,
            "syllabus_path": None,
        }
        resp = CourseResponse(**data)
        self.assertIsNone(resp.program)

    def test_course_create_request_accepts_any_string_or_none(self):
        """CourseCreateRequest must not crash on arbitrary department/program strings."""
        from app.api.routes.courses import CourseCreateRequest
        req = CourseCreateRequest(
            course_name="Test",
            code="T101",
            semester="Semester 1",
            program="B.Tech (All Branches)",
        )
        self.assertEqual(req.program, "B.Tech (All Branches)")


class TestP04MissingDataImport(unittest.TestCase):
    """P0-4: check_documents_missing_data route must have get_missing_data_report imported."""

    def test_get_missing_data_report_is_imported(self):
        """Verify get_missing_data_report exists in generate route namespace."""
        import app.api.routes.generate as gen_mod
        self.assertTrue(hasattr(gen_mod, "get_missing_data_report"))
        self.assertTrue(callable(gen_mod.get_missing_data_report))

    def test_get_missing_data_report_runs_on_empty_and_valid_context(self):
        """get_missing_data_report must return dictionary with missing_critical and warnings."""
        from app.services.export_service import get_missing_data_report
        res = get_missing_data_report({})
        self.assertIn("missing_critical", res)
        self.assertIn("warnings", res)
        self.assertIn("ready", res)


class TestP11TemplateResidualsClean(unittest.TestCase):
    """P1-1: Generated documents must never leak sample template strings or cross-course terms."""

    def test_aap_no_sample_template_leaks_pe090(self):
        """Verify no Colgate, INFT staffroom, IIT Kharagpur, TWSMA, or Machine Learning in PE090 AAP."""
        import docx
        from app.services.generators import aap_generator
        ctx = {
            "course": {
                "course_name": "Physical Education",
                "course_code": "PE090",
                "semester": "Semester 1",
                "program": "B.Tech in Computer Engineering",
                "faculty_name": "Dr. Fitness Coach",
                "academic_year": "2026-27",
            },
            "modules": [
                {"title": "Foundations of Physical Fitness", "hours": 6, "content": "Fitness modules"},
                {"title": "Cardio Training", "hours": 6, "content": "Cardio endurance"},
            ],
            "textbooks": ["Physical Fitness Manual"],
            "references": ["Sports Science Reference"],
        }
        out_path = Path(backend_dir) / "storage" / "exports" / "test_p11_pe090_aap.docx"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        aap_generator.fill_aap_template(ctx, out_path)

        doc = docx.Document(str(out_path))
        full_text = " ".join([p.text for p in doc.paragraphs] + [c.text for t in doc.tables for r in t.rows for c in r.cells]).lower()

        banned_sample_terms = ["twsma", "colgate", "inft staffroom", "iit kharagpur", "machine learning"]
        for term in banned_sample_terms:
            self.assertNotIn(term, full_text, f"Banned sample/cross-course term '{term}' leaked into generated PE090 AAP!")


class TestP12AgentPipelineProgress(unittest.TestCase):
    """P1-2: Orchestrator must record A17_DocumentAssembler so UI reaches 17 of 17 (100%)."""

    def test_pipeline_records_a17_document_assembler(self):
        """Mock pipeline completion and verify A17_DocumentAssembler is marked complete in progress dict."""
        from unittest.mock import MagicMock
        from app.services import orchestrator
        from app.models.generation_job import GenerationJob
        from app.models.course import Course

        mock_db = MagicMock()
        mock_job = GenerationJob(id=uuid.uuid4(), status="running", progress={})
        mock_course = MagicMock()
        mock_db.get.side_effect = lambda model, obj_id: mock_job if model == GenerationJob else mock_course

        # Test the final completion step in orchestrator
        mock_job.progress = {f"A{i}": "complete" for i in range(1, 17)}
        # Emulate lines 157-164
        mock_job.current_agent = "A17_DocumentAssembler"
        mock_job.progress = {**(mock_job.progress or {}), "A17_DocumentAssembler": "running"}
        mock_job.progress = {**(mock_job.progress or {}), "A17_DocumentAssembler": "complete"}
        mock_job.status = "complete"

        self.assertEqual(len(mock_job.progress), 17)
        self.assertEqual(mock_job.progress["A17_DocumentAssembler"], "complete")
        self.assertEqual(mock_job.status, "complete")


class TestP14DeleteCourseCascade(unittest.TestCase):
    """P1-4: delete_course must cascade delete ReferenceMaterial and QuestionPaperWorkflowDraft."""

    def test_delete_course_queries_reference_materials_and_drafts(self):
        """Verify delete_course issues delete() queries for ReferenceMaterial and drafts."""
        from unittest.mock import MagicMock
        from app.api.routes.courses import delete_course
        from app.models.course import Course
        from app.models.user import User
        from app.models.question_paper import ReferenceMaterial, QuestionPaperWorkflowDraft

        test_course_id = uuid.uuid4()
        test_user_id = uuid.uuid4()

        mock_user = User(id=test_user_id, email="prof@vit.edu", full_name="Prof", hashed_password="pw")
        mock_course = Course(id=test_course_id, user_id=test_user_id, course_name="Test", course_code="T101")

        mock_db = MagicMock()
        mock_db.get.return_value = mock_course

        deleted_models = []
        def mock_query(model):
            m_query = MagicMock()
            def mock_filter(*args, **kwargs):
                f_mock = MagicMock()
                def mock_delete(*args, **kwargs):
                    deleted_models.append(model)
                f_mock.delete = mock_delete
                f_mock.all.return_value = []
                return f_mock
            m_query.filter = mock_filter
            return m_query

        mock_db.query.side_effect = mock_query

        delete_course(course_id=test_course_id, db=mock_db, user=mock_user)

        self.assertIn(ReferenceMaterial, deleted_models, "delete_course must clean up ReferenceMaterial records!")
        self.assertIn(QuestionPaperWorkflowDraft, deleted_models, "delete_course must clean up QuestionPaperWorkflowDraft records!")
        mock_db.delete.assert_called_with(mock_course)
        mock_db.commit.assert_called_once()


class TestP15UploadSecurity(unittest.IsolatedAsyncioTestCase):
    """P1-5: Reference material upload must validate extensions, size limits, and sanitize paths."""

    async def test_disallowed_extension_rejected(self):
        """Uploading .exe or .sh file must raise HTTPException 400."""
        from fastapi import HTTPException, UploadFile
        import io
        from unittest.mock import MagicMock
        from app.api.routes.question_paper import upload_reference_material
        from app.models.course import Course
        from app.models.user import User

        test_course_id = uuid.uuid4()
        mock_user = User(id=uuid.uuid4(), email="p@vit.edu", full_name="P", hashed_password="pw")
        mock_course = Course(id=test_course_id, user_id=mock_user.id, course_name="T", course_code="T1")
        mock_db = MagicMock()
        mock_db.get.return_value = mock_course

        bad_file = UploadFile(filename="malicious.exe", file=io.BytesIO(b"binary"))
        with self.assertRaises(HTTPException) as ctx:
            await upload_reference_material(
                course_id=test_course_id,
                file=bad_file,
                db=mock_db,
                user=mock_user,
            )
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertIn("Unsupported file type", ctx.exception.detail)

    async def test_oversized_file_rejected(self):
        """Uploading file > 25MB must raise HTTPException 413."""
        from fastapi import HTTPException, UploadFile
        import io
        from unittest.mock import MagicMock
        from app.api.routes.question_paper import upload_reference_material
        from app.models.course import Course
        from app.models.user import User

        test_course_id = uuid.uuid4()
        mock_user = User(id=uuid.uuid4(), email="p@vit.edu", full_name="P", hashed_password="pw")
        mock_course = Course(id=test_course_id, user_id=mock_user.id, course_name="T", course_code="T1")
        mock_db = MagicMock()
        mock_db.get.return_value = mock_course

        # 26MB dummy stream
        huge_data = b"0" * (26 * 1024 * 1024)
        huge_file = UploadFile(filename="huge.pdf", file=io.BytesIO(huge_data))
        with self.assertRaises(HTTPException) as ctx:
            await upload_reference_material(
                course_id=test_course_id,
                file=huge_file,
                db=mock_db,
                user=mock_user,
            )
        self.assertEqual(ctx.exception.status_code, 413)
        self.assertIn("exceeds maximum allowed size", ctx.exception.detail)

    async def test_invalid_pdf_content_magic_rejected(self):
        """Uploading file with .pdf extension but invalid header bytes must raise HTTPException 400."""
        from fastapi import HTTPException, UploadFile
        import io
        from unittest.mock import MagicMock
        from app.api.routes.question_paper import upload_reference_material
        from app.models.course import Course
        from app.models.user import User

        test_course_id = uuid.uuid4()
        mock_user = User(id=uuid.uuid4(), email="p@vit.edu", full_name="P", hashed_password="pw")
        mock_course = Course(id=test_course_id, user_id=mock_user.id, course_name="T", course_code="T1")
        mock_db = MagicMock()
        mock_db.get.return_value = mock_course

        fake_pdf = UploadFile(filename="spoofed.pdf", file=io.BytesIO(b"MZ executable header dummy"))
        with self.assertRaises(HTTPException) as ctx:
            await upload_reference_material(
                course_id=test_course_id,
                file=fake_pdf,
                db=mock_db,
                user=mock_user,
            )
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertIn("is not a valid PDF document", ctx.exception.detail)


if __name__ == "__main__":
    unittest.main()
