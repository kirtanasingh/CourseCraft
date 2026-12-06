"""
Comprehensive Test Suite for Question Paper Studio Enhancements.

Verifies:
1. File validation: rejection of invalid types (.txt, .exe), files exceeding 50 MB, and batch > 10 files.
2. Background Job processing & polling lifecycle: immediate job_id return, progress updates, real error reporting.
3. Multi-subject text extraction with real PDFs:
   - Subject A: Computer Networks (data_samples/computer_networks_syllabus.pdf)
   - Subject B: Physical Education and Sports (data_samples/physical_education_sports_syllabus.pdf)
4. Grounded summary & Cross-domain isolation:
   - Subject A summary contains Computer Networks terms and zero sports terms.
   - Subject B summary contains Physical Education terms and zero computer networking terms.
5. Scanned PDF detection: flags unextractable image pages and sets status to partial (never falsely claiming 100% full analysis).
6. Workflow draft persistence: saves, retrieves, and resets draft state across session reloads.
"""

import io
import json
import os
import sys
import time
import unittest
import uuid
from pathlib import Path
from PIL import Image

import pymupdf

os.environ["TESTING"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient
from main import app
from app.core.database import SessionLocal
from app.core.security import create_access_token
from app.models.user import User
from app.models.course import Course
from app.models.question_paper import QuestionPaper, ReferenceMaterial, QuestionPaperWorkflowDraft
from app.services.reference_material_service import extract_pdf_detailed, process_material_file


class TestQuestionPaperPipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = SessionLocal()
        cls.client = TestClient(app, raise_server_exceptions=False)

        # Create or fetch test user
        user = cls.db.query(User).filter(User.email == "test_qp_pipeline@vit.edu").first()
        if not user:
            user = User(
                email="test_qp_pipeline@vit.edu",
                hashed_password="hashed_pw_test_qp",
                full_name="Prof. Question Paper Tester",
                token_version=1,
            )
            cls.db.add(user)
            cls.db.commit()
            cls.db.refresh(user)
        cls.user = user
        cls.token = create_access_token(data={"sub": str(user.id), "token_version": user.token_version})
        cls.headers = {"Authorization": f"Bearer {cls.token}"}

        # Create test courses
        course_a = cls.db.query(Course).filter(Course.course_code == "CS3041", Course.user_id == user.id).first()
        if not course_a:
            course_a = Course(
                user_id=user.id,
                course_name="Computer Networks",
                course_code="CS3041",
                department="Information Technology",
                semester="6",
            )
            cls.db.add(course_a)
            cls.db.commit()
            cls.db.refresh(course_a)
        cls.course_a = course_a

        course_b = cls.db.query(Course).filter(Course.course_code == "PE1011", Course.user_id == user.id).first()
        if not course_b:
            course_b = Course(
                user_id=user.id,
                course_name="Physical Education and Sports",
                course_code="PE1011",
                department="Physical Education",
                semester="1",
            )
            cls.db.add(course_b)
            cls.db.commit()
            cls.db.refresh(course_b)
        cls.course_b = course_b

        cls.data_samples_dir = Path(__file__).resolve().parent.parent.parent / "data_samples"

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_01_invalid_file_type_rejected(self):
        """Verifies that non-PDF and non-PPTX files are rejected with clear 400 error."""
        file_content = b"This is a plain text file, not a curriculum document."
        files = [
            ("files", ("notes.txt", io.BytesIO(file_content), "text/plain"))
        ]
        res = self.client.post(
            f"/api/question-paper/{self.course_a.id}/analyze-materials",
            files=files,
            headers=self.headers,
        )
        self.assertEqual(res.status_code, 400)
        data = res.json()
        self.assertIn("Unsupported file type", data["detail"])
        self.assertIn(".txt", data["detail"])

    def test_02_max_files_exceeded_rejected(self):
        """Verifies that attempting to upload more than 10 files in a batch is rejected."""
        files = [
            ("files", (f"slide_{i}.pptx", io.BytesIO(b"fake pptx content"), "application/vnd.openxmlformats-officedocument.presentationml.presentation"))
            for i in range(11)
        ]
        res = self.client.post(
            f"/api/question-paper/{self.course_a.id}/analyze-materials",
            files=files,
            headers=self.headers,
        )
        self.assertEqual(res.status_code, 400)
        data = res.json()
        self.assertIn("Maximum 10 files allowed", data["detail"])

    def test_03_oversized_file_rejected(self):
        """Verifies that files larger than 50 MB are rejected with clear error."""
        # Create a virtual file > 50 MB
        oversized_content = b"0" * (51 * 1024 * 1024)
        files = [
            ("files", ("large_textbook.pdf", io.BytesIO(oversized_content), "application/pdf"))
        ]
        res = self.client.post(
            f"/api/question-paper/{self.course_a.id}/analyze-materials",
            files=files,
            headers=self.headers,
        )
        self.assertEqual(res.status_code, 413)
        data = res.json()
        self.assertIn("exceeds the 50 MB size limit", data["detail"])

    def test_04_background_job_and_subject_a_grounded_extraction(self):
        """Verifies background job initiation, polling, and grounded analysis for Computer Networks (Subject A)."""
        pdf_path = self.data_samples_dir / "computer_networks_syllabus.pdf"
        self.assertTrue(pdf_path.exists(), f"Sample PDF not found at {pdf_path}")

        with open(pdf_path, "rb") as f:
            pdf_bytes = f.read()

        files = [
            ("files", ("computer_networks_syllabus.pdf", io.BytesIO(pdf_bytes), "application/pdf"))
        ]
        res = self.client.post(
            f"/api/question-paper/{self.course_a.id}/analyze-materials",
            files=files,
            data={"session_id": "test_session_net_01"},
            headers=self.headers,
        )
        self.assertEqual(res.status_code, 200)
        init_data = res.json()
        self.assertIn("job_id", init_data)
        job_id = init_data["job_id"]

        # Poll background job until complete
        completed = False
        job_info = None
        for _ in range(30):
            poll_res = self.client.get(f"/api/question-paper/jobs/{job_id}", headers=self.headers)
            self.assertEqual(poll_res.status_code, 200)
            job_info = poll_res.json()
            if job_info["status"] in ("complete", "partial", "failed"):
                completed = True
                break
            time.sleep(0.5)

        self.assertTrue(completed, "Background analysis job timed out without finishing.")
        self.assertIn(job_info["status"], ("complete", "partial"))
        self.assertEqual(job_info["progress"], 100)

        # Verify Grounded Content Hierarchy for Subject A (Computer Networks)
        summary = job_info.get("analysis_summary", {})
        modules = summary.get("modules", [])
        self.assertGreater(len(modules), 0, "No modules extracted from Computer Networks syllabus.")

        all_summary_text = json.dumps(summary).lower()

        # Subject A MUST contain core networking concepts
        networking_keywords = ["network", "osi", "tcp", "layer", "ip", "routing", "data link", "transport"]
        found_net_keywords = [kw for kw in networking_keywords if kw in all_summary_text]
        self.assertGreater(len(found_net_keywords), 2, f"Expected networking terms in summary, found: {found_net_keywords}")

        # Subject A MUST NOT contain sports / physical education terms
        sports_keywords = ["cricket", "badminton", "athletics", "football", "fitness test", "sports training", "gymnastics"]
        found_sports_keywords = [kw for kw in sports_keywords if kw in all_summary_text]
        self.assertEqual(
            found_sports_keywords,
            [],
            f"Cross-domain contamination detected! Found sports terms in Computer Networks summary: {found_sports_keywords}",
        )

    def test_05_background_job_and_cross_domain_isolation_subject_b(self):
        """Verifies background job and domain isolation for Physical Education and Sports (Subject B)."""
        pdf_path = self.data_samples_dir / "physical_education_sports_syllabus.pdf"
        self.assertTrue(pdf_path.exists(), f"Sample PDF not found at {pdf_path}")

        with open(pdf_path, "rb") as f:
            pdf_bytes = f.read()

        files = [
            ("files", ("physical_education_sports_syllabus.pdf", io.BytesIO(pdf_bytes), "application/pdf"))
        ]
        res = self.client.post(
            f"/api/question-paper/{self.course_b.id}/analyze-materials",
            files=files,
            data={"session_id": "test_session_sports_02"},
            headers=self.headers,
        )
        self.assertEqual(res.status_code, 200)
        init_data = res.json()
        job_id = init_data["job_id"]

        # Poll background job until complete
        completed = False
        job_info = None
        for _ in range(30):
            poll_res = self.client.get(f"/api/question-paper/jobs/{job_id}", headers=self.headers)
            self.assertEqual(poll_res.status_code, 200)
            job_info = poll_res.json()
            if job_info["status"] in ("complete", "partial", "failed"):
                completed = True
                break
            time.sleep(0.5)

        self.assertTrue(completed, "Background analysis job timed out without finishing.")
        self.assertIn(job_info["status"], ("complete", "partial"))

        # Verify Grounded Content Hierarchy for Subject B (Physical Education)
        summary = job_info.get("analysis_summary", {})
        all_summary_text = json.dumps(summary).lower()

        # Subject B MUST contain core physical education concepts
        sports_keywords = ["physical education", "fitness", "sports", "training", "health", "game"]
        found_sports = [kw for kw in sports_keywords if kw in all_summary_text]
        self.assertGreater(len(found_sports), 2, f"Expected sports terms in summary, found: {found_sports}")

        # Subject B MUST NOT contain computer networking terms
        networking_keywords = ["tcp/ip", "osi layer", "subnet", "routing protocol", "packet switching", "ethernet"]
        found_net = [kw for kw in networking_keywords if kw in all_summary_text]
        self.assertEqual(
            found_net,
            [],
            f"Cross-domain contamination detected! Found networking terms in Physical Education summary: {found_net}",
        )

    def test_06_scanned_pdf_image_detection(self):
        """Verifies that scanned PDF pages with unextractable text are detected and reported as partial (never full)."""
        # Create a synthetic PDF with 1 normal page and 1 image-only scanned page
        doc = pymupdf.open()

        # Page 1: normal selectable text
        p1 = doc.new_page(width=595, height=842)
        p1.insert_text((50, 50), "Module 1: Advanced Routing Protocols\nThis page has full selectable text.")

        # Page 2: image only (simulated scan, no text)
        p2 = doc.new_page(width=595, height=842)
        # Create a dummy image
        img = Image.new("RGB", (300, 300), color=(200, 200, 200))
        img_bytes = io.BytesIO()
        img.save(img_bytes, format="PNG")
        p2.insert_image(pymupdf.Rect(50, 50, 350, 350), stream=img_bytes.getvalue())

        temp_pdf_path = Path("storage") / "reference_materials" / "test_scanned_sample.pdf"
        temp_pdf_path.parent.mkdir(parents=True, exist_ok=True)
        doc.save(str(temp_pdf_path))
        doc.close()

        # Test extraction function directly
        detailed = extract_pdf_detailed(temp_pdf_path)
        self.assertEqual(detailed["total_pages"], 2)
        self.assertIn(2, detailed["scanned_pages"], "Page 2 should be detected as scanned/unreadable")
        self.assertTrue(detailed["is_partial"])

        # Test through API background analysis job
        with open(temp_pdf_path, "rb") as f:
            pdf_data = f.read()

        files = [("files", ("test_scanned_sample.pdf", io.BytesIO(pdf_data), "application/pdf"))]
        res = self.client.post(
            f"/api/question-paper/{self.course_a.id}/analyze-materials",
            files=files,
            data={"session_id": "test_session_scanned_03"},
            headers=self.headers,
        )
        self.assertEqual(res.status_code, 200)
        job_id = res.json()["job_id"]

        # Poll
        job_info = None
        for _ in range(30):
            poll_res = self.client.get(f"/api/question-paper/jobs/{job_id}", headers=self.headers)
            job_info = poll_res.json()
            if job_info["status"] in ("complete", "partial", "failed"):
                break
            time.sleep(0.5)

        # Status must be partial, NEVER claiming 100% full clean analysis
        self.assertEqual(job_info["status"], "partial")
        summary = job_info.get("analysis_summary", {})
        failed_pages = summary.get("failed_pages", [])
        self.assertGreater(len(failed_pages), 0, "Failed pages warning must be present in analysis summary")
        self.assertIn(2, failed_pages[0]["scanned_pages"])

    def test_07_workflow_draft_persistence_and_reset(self):
        """Verifies that workflow draft state is persisted across reloads and can be cleanly reset."""
        # Save draft
        sample_draft_payload = {
            "current_stage": "summary",
            "session_id": "test_draft_session_999",
            "uploaded_files": [
                {"id": "file-1", "filename": "chapter1.pdf", "file_type": "textbook", "file_size": 102400}
            ],
            "analysis_summary": {
                "modules": [
                    {
                        "module_number": "1",
                        "title": "Network Core Architecture",
                        "topics": ["Packet Switching", "Virtual Circuits"],
                        "content_types": ["definitions", "formulas"],
                        "confidence": 0.95,
                        "low_confidence": False,
                    }
                ],
                "total_modules": 1,
                "has_low_confidence": False,
                "failed_pages": [],
            },
            "blueprint_config": {
                "exam_type": "MSE-2",
                "total_marks": 20,
            },
        }

        save_res = self.client.post(
            f"/api/question-paper/{self.course_a.id}/workflow-draft",
            json=sample_draft_payload,
            headers=self.headers,
        )
        self.assertEqual(save_res.status_code, 200)
        self.assertEqual(save_res.json()["current_stage"], "summary")

        # Fetch draft (simulate browser reload)
        get_res = self.client.get(
            f"/api/question-paper/{self.course_a.id}/workflow-draft",
            headers=self.headers,
        )
        self.assertEqual(get_res.status_code, 200)
        draft_data = get_res.json()
        self.assertTrue(draft_data["exists"])
        self.assertEqual(draft_data["current_stage"], "summary")
        self.assertEqual(draft_data["session_id"], "test_draft_session_999")
        self.assertEqual(len(draft_data["uploaded_files"]), 1)
        self.assertEqual(draft_data["uploaded_files"][0]["filename"], "chapter1.pdf")
        self.assertEqual(draft_data["analysis_summary"]["modules"][0]["title"], "Network Core Architecture")

        # Reset draft
        del_res = self.client.delete(
            f"/api/question-paper/{self.course_a.id}/workflow-draft",
            headers=self.headers,
        )
        self.assertEqual(del_res.status_code, 200)

        # Verify draft is reset
        get_after_del = self.client.get(
            f"/api/question-paper/{self.course_a.id}/workflow-draft",
            headers=self.headers,
        )
        self.assertEqual(get_after_del.status_code, 200)
        self.assertFalse(get_after_del.json()["exists"])


if __name__ == "__main__":
    unittest.main()
