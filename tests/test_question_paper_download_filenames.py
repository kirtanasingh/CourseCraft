import io
import re
import sys
import unittest
import uuid
import zipfile
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient
from main import app
from app.core.database import SessionLocal
from app.core.security import create_access_token
from app.models.course import Course
from app.models.question_paper import QuestionPaper
from app.models.user import User
from app.services.question_paper_naming import (
    clean_course_code,
    map_exam_type_to_short_tag,
    get_question_paper_file_stem,
    get_question_paper_filename,
    get_model_answers_filename,
)


class TestQuestionPaperDownloadFilenames(unittest.TestCase):
    def setUp(self):
        self.db = SessionLocal()
        self.client = TestClient(app, raise_server_exceptions=False)
        self.user = self.db.query(User).first()
        assert self.user, "User must exist in test database"
        self.token = create_access_token(
            data={"sub": str(self.user.id), "token_version": self.user.token_version}
        )
        self.headers = {"Authorization": f"Bearer {self.token}"}

    def tearDown(self):
        self.db.close()

    # =========================================================================
    # 1. Unit Tests for File Stem and Naming Functions
    # =========================================================================

    def test_01_naming_course_code_sanitization(self):
        """Removes spaces and illegal Windows characters (< > : " / \\ | ? *), uppercases."""
        self.assertEqual(clean_course_code("os003"), "OS003")
        self.assertEqual(clean_course_code("OS 003"), "OS003")
        self.assertEqual(clean_course_code("OS/003"), "OS003")
        self.assertEqual(clean_course_code('OS\\<003>:*?"|'), "OS003")
        self.assertEqual(clean_course_code("  cs 101  "), "CS101")
        self.assertEqual(clean_course_code(""), "")
        self.assertEqual(clean_course_code(None), "")

    def test_02_exam_type_short_tags(self):
        """Maps full and short exam types to clean short tags."""
        self.assertEqual(map_exam_type_to_short_tag("Mid Semester Assessment 1"), "MSE1")
        self.assertEqual(map_exam_type_to_short_tag("Mid Semester Assessment 2"), "MSE2")
        self.assertEqual(map_exam_type_to_short_tag("End Semester Examination"), "ESE")
        self.assertEqual(map_exam_type_to_short_tag("MSE-1"), "MSE1")
        self.assertEqual(map_exam_type_to_short_tag("MSE-2"), "MSE2")
        self.assertEqual(map_exam_type_to_short_tag("MSE1"), "MSE1")
        self.assertEqual(map_exam_type_to_short_tag("MSE2"), "MSE2")
        self.assertEqual(map_exam_type_to_short_tag("ESE"), "ESE")
        self.assertEqual(map_exam_type_to_short_tag("ISE"), "ISE")
        self.assertEqual(map_exam_type_to_short_tag("In Semester Examination"), "ISE")
        self.assertEqual(map_exam_type_to_short_tag("Re-exam"), "ReExam")

    def test_03_required_downloads_filenames(self):
        """Verifies exact filenames specified by prompt:
        - OS003_MSE2.docx
        - CN0045_MSE1.docx
        - ML0045_ESE.docx
        - Codes with slash or space
        - Versioned: OS003_MSE2_v2.docx
        - Model Answers: OS003_MSE2_ModelAnswers.docx
        """
        # Prompt examples
        self.assertEqual(get_question_paper_filename("OS003", "MSE2"), "OS003_MSE2.docx")
        self.assertEqual(get_question_paper_filename("OS003", "Mid Semester Assessment 2"), "OS003_MSE2.docx")
        self.assertEqual(get_question_paper_filename("CN0045", "MSE1"), "CN0045_MSE1.docx")
        self.assertEqual(get_question_paper_filename("CN0045", "Mid Semester Assessment 1"), "CN0045_MSE1.docx")
        self.assertEqual(get_question_paper_filename("ML0045", "ESE"), "ML0045_ESE.docx")
        self.assertEqual(get_question_paper_filename("ML0045", "End Semester Examination"), "ML0045_ESE.docx")

        # Codes with slash or space
        self.assertEqual(get_question_paper_filename("CS 101", "MSE2"), "CS101_MSE2.docx")
        self.assertEqual(get_question_paper_filename("CS/101", "MSE-2"), "CS101_MSE2.docx")
        self.assertEqual(get_question_paper_filename("CS / 101", "ESE"), "CS101_ESE.docx")

        # Later versions
        self.assertEqual(get_question_paper_filename("OS003", "MSE2", version=1), "OS003_MSE2.docx")
        self.assertEqual(get_question_paper_filename("OS003", "MSE2", version=2), "OS003_MSE2_v2.docx")
        self.assertEqual(get_question_paper_filename("OS003", "MSE2", version=3), "OS003_MSE2_v3.docx")

        # Model Answers
        self.assertEqual(get_model_answers_filename("OS003", "MSE2"), "OS003_MSE2_ModelAnswers.docx")
        self.assertEqual(get_model_answers_filename("OS003", "MSE2", version=2), "OS003_MSE2_v2_ModelAnswers.docx")

    def test_04_missing_code_or_exam_raises_and_never_falls_back_to_id(self):
        """Never fall back to an ID if course code or exam type is missing."""
        with self.assertRaises(ValueError):
            get_question_paper_file_stem("", "MSE2")
        with self.assertRaises(ValueError):
            get_question_paper_file_stem("OS003", "")
        with self.assertRaises(ValueError):
            get_question_paper_file_stem(None, "MSE2")
        with self.assertRaises(ValueError):
            get_question_paper_file_stem("OS003", None)

    # =========================================================================
    # 2. Integration Tests: Download Endpoints and Content-Disposition Headers
    def _cleanup(self, course_id):
        self.db.query(QuestionPaper).filter(QuestionPaper.course_id == course_id).delete()
        self.db.commit()
        self.db.query(Course).filter(Course.id == course_id).delete()
        self.db.commit()

    def _create_test_course_and_paper(self, course_code: str, exam_type: str, version: int = 1):
        course = Course(
            user_id=self.user.id,
            course_name=f"Test Course {course_code}",
            course_code=course_code,
            semester="VI",
            academic_year="2025-26",
            program="B.Tech",
            department="Computer Science",
            status="approved",
            context_snapshot={"course_outcomes": ["CO1: Test outcome 1", "CO2: Test outcome 2"]},
        )
        self.db.add(course)
        self.db.commit()
        self.db.refresh(course)

        paper = QuestionPaper(
            course_id=course.id,
            user_id=self.user.id,
            exam_type=exam_type,
            version=version,
            title=f"{course.course_name} - {exam_type}",
            status="Exported",
            total_marks=20,
            structure_settings={
                "paper_details": {
                    "subject": course.course_name,
                    "course_code": course_code,
                    "exam_type": exam_type,
                    "semester": "VI",
                    "department": "Computer Science",
                    "exam_date": "10/11/2026",
                    "duration": "45 min",
                    "total_marks": 20,
                }
            },
            questions=[
                {
                    "question_number": 1,
                    "sub_letter": "A",
                    "question_text": f"Explain key algorithmic principles for {course_code}.",
                    "marks": 10,
                    "bloom_level": "Understand",
                    "co_mapped": "CO1",
                    "status": "approved",
                },
                {
                    "question_number": 1,
                    "sub_letter": "B",
                    "question_text": f"Design an implementation strategy for {course_code}.",
                    "marks": 10,
                    "bloom_level": "Apply",
                    "co_mapped": "CO2",
                    "status": "approved",
                },
            ],
        )
        self.db.add(paper)
        self.db.commit()
        self.db.refresh(paper)
        return course, paper

    def _extract_filename_from_cd(self, cd_header: str) -> str:
        match = re.search(r'filename="?([^";]+)"?', cd_header or "")
        return match.group(1) if match else ""

    def test_05_download_headers_for_os003_mse2(self):
        course, paper = self._create_test_course_and_paper("OS003", "MSE-2", version=1)
        try:
            # Step 5 download endpoint
            res = self.client.get(
                f"/api/question-paper/{course.id}/download?allow_blanks=true",
                headers=self.headers,
            )
            self.assertEqual(res.status_code, 200, res.text)
            cd = res.headers.get("content-disposition", "")
            fname = self._extract_filename_from_cd(cd)
            print(f"\n[Test OS003/MSE2] Step 5 Content-Disposition: {cd} -> Filename: {fname}")
            self.assertEqual(fname, "OS003_MSE2.docx")

            # Library download endpoint
            lib_res = self.client.get(
                f"/api/question-papers/{paper.id}/download-docx?allow_blanks=true",
                headers=self.headers,
            )
            self.assertEqual(lib_res.status_code, 200, lib_res.text)
            lib_cd = lib_res.headers.get("content-disposition", "")
            lib_fname = self._extract_filename_from_cd(lib_cd)
            print(f"[Test OS003/MSE2] Library Content-Disposition: {lib_cd} -> Filename: {lib_fname}")
            self.assertEqual(lib_fname, "OS003_MSE2.docx")

            # Model answers endpoint
            ma_res = self.client.get(
                f"/api/question-papers/{paper.id}/download-model-answers",
                headers=self.headers,
            )
            self.assertEqual(ma_res.status_code, 200, ma_res.text)
            ma_cd = ma_res.headers.get("content-disposition", "")
            ma_fname = self._extract_filename_from_cd(ma_cd)
            print(f"[Test OS003/MSE2] Model Answers Content-Disposition: {ma_cd} -> Filename: {ma_fname}")
            self.assertEqual(ma_fname, "OS003_MSE2_ModelAnswers.docx")
        finally:
            self._cleanup(course.id)

    def test_06_download_headers_for_cn0045_mse1(self):
        course, paper = self._create_test_course_and_paper("CN0045", "Mid Semester Assessment 1", version=1)
        try:
            res = self.client.get(
                f"/api/question-paper/{course.id}/download?allow_blanks=true",
                headers=self.headers,
            )
            self.assertEqual(res.status_code, 200, res.text)
            cd = res.headers.get("content-disposition", "")
            fname = self._extract_filename_from_cd(cd)
            print(f"\n[Test CN0045/MSE1] Step 5 Content-Disposition: {cd} -> Filename: {fname}")
            self.assertEqual(fname, "CN0045_MSE1.docx")
        finally:
            self._cleanup(course.id)

    def test_07_download_headers_for_ml0045_ese(self):
        course, paper = self._create_test_course_and_paper("ML0045", "End Semester Examination", version=1)
        try:
            res = self.client.get(
                f"/api/question-paper/{course.id}/download?allow_blanks=true",
                headers=self.headers,
            )
            self.assertEqual(res.status_code, 200, res.text)
            cd = res.headers.get("content-disposition", "")
            fname = self._extract_filename_from_cd(cd)
            print(f"\n[Test ML0045/ESE] Step 5 Content-Disposition: {cd} -> Filename: {fname}")
            self.assertEqual(fname, "ML0045_ESE.docx")
        finally:
            self._cleanup(course.id)

    def test_08_download_headers_for_code_with_slash_or_space(self):
        # Course code with slash: "CS/302"
        course_slash, paper_slash = self._create_test_course_and_paper("CS/302", "MSE-2", version=1)
        try:
            res_slash = self.client.get(
                f"/api/question-paper/{course_slash.id}/download?allow_blanks=true",
                headers=self.headers,
            )
            self.assertEqual(res_slash.status_code, 200, res_slash.text)
            cd_slash = res_slash.headers.get("content-disposition", "")
            fname_slash = self._extract_filename_from_cd(cd_slash)
            print(f"\n[Test CS/302 with slash] Content-Disposition: {cd_slash} -> Filename: {fname_slash}")
            self.assertEqual(fname_slash, "CS302_MSE2.docx")
        finally:
            self._cleanup(course_slash.id)

        # Course code with space: "CS 302"
        course_space, paper_space = self._create_test_course_and_paper("CS 302", "MSE-2", version=1)
        try:
            res_space = self.client.get(
                f"/api/question-paper/{course_space.id}/download?allow_blanks=true",
                headers=self.headers,
            )
            self.assertEqual(res_space.status_code, 200, res_space.text)
            cd_space = res_space.headers.get("content-disposition", "")
            fname_space = self._extract_filename_from_cd(cd_space)
            print(f"[Test CS 302 with space] Content-Disposition: {cd_space} -> Filename: {fname_space}")
            self.assertEqual(fname_space, "CS302_MSE2.docx")
        finally:
            self._cleanup(course_space.id)

    def test_09_download_version_2(self):
        course, paper_v2 = self._create_test_course_and_paper("OS003", "MSE-2", version=2)
        try:
            lib_res = self.client.get(
                f"/api/question-papers/{paper_v2.id}/download-docx?allow_blanks=true",
                headers=self.headers,
            )
            self.assertEqual(lib_res.status_code, 200, lib_res.text)
            lib_cd = lib_res.headers.get("content-disposition", "")
            lib_fname = self._extract_filename_from_cd(lib_cd)
            print(f"\n[Test OS003 v2] Library Content-Disposition: {lib_cd} -> Filename: {lib_fname}")
            self.assertEqual(lib_fname, "OS003_MSE2_v2.docx")
        finally:
            self._cleanup(course.id)

    def test_10_bundle_zip_contains_canonical_qp_filename(self):
        from app.services.export_service import generate_course_documents_bundle
        context = {
            "course": {
                "course_name": "Operating Systems",
                "course_code": "OS003",
                "semester": "VI",
            },
            "course_outcomes": [{"co_id": "CO1", "statement": "Test CO 1"}],
        }
        paper_data = {
            "is_approved": True,
            "course_code": "OS003",
            "exam_type": "MSE-2",
            "total_marks": 20,
            "questions": [
                {
                    "question_number": 1,
                    "sub_letter": "A",
                    "question_text": "Explain synchronization primitives.",
                    "marks": 20,
                    "status": "approved",
                    "co_mapped": "CO1",
                }
            ],
        }
        res = generate_course_documents_bundle(context, paper_data=paper_data)
        zip_path = Path(res["zip_path"])
        with zipfile.ZipFile(zip_path, "r") as zf:
            names = zf.namelist()
            print(f"\n[Test Bundle ZIP] Contained files: {names}")
            self.assertIn("OS003_MSE2.docx", names)


if __name__ == "__main__":
    unittest.main()

