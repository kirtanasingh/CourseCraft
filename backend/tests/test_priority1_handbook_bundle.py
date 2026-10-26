import io
import json
import sys
import uuid
import zipfile
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient
from main import app
from app.core.database import SessionLocal
from app.core.security import create_access_token
from app.models.user import User
from app.models.course import Course
from app.models.aap_section import AAPSection
from app.services.docx_validation_service import validate_docx_file
from app.services.export_service import generate_course_documents_bundle


class TestPriority1HandbookAndBundle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = SessionLocal()
        cls.client = TestClient(app, raise_server_exceptions=False)

        # Get or create test user
        user = cls.db.query(User).filter(User.email == "test_p1@vit.edu").first()
        if not user:
            user = User(
                email="test_p1@vit.edu",
                hashed_password="hashed_pw_test",
                full_name="Dr. Test Priority1",
                token_version=1,
            )
            cls.db.add(user)
            cls.db.commit()
            cls.db.refresh(user)
        cls.user = user
        cls.token = create_access_token(data={"sub": str(user.id), "token_version": user.token_version})
        cls.headers = {"Authorization": f"Bearer {cls.token}"}

        # Setup 3 sample courses
        cls.sample_courses = []
        samples_data = [
            ("CE2021", "Data Structures and Algorithms", "IV", [
                {"title": "Introduction and Algorithm Analysis", "hours": 9, "content": "Asymptotic notations, complexity analysis"},
                {"title": "Linear Data Structures", "hours": 10, "content": "Arrays, linked lists, stacks, queues"},
                {"title": "Trees", "hours": 9, "content": "Binary trees, BST, AVL trees, heaps"},
                {"title": "Graphs", "hours": 8, "content": "BFS, DFS, Dijkstra, Prim, Kruskal"},
                {"title": "Sorting and Searching", "hours": 6, "content": "Quick sort, merge sort, hash tables"},
            ], [
                "Cormen, Leiserson, Rivest, Stein - Introduction to Algorithms, MIT Press",
                "Mark Allen Weiss - Data Structures and Algorithm Analysis in C++",
            ], [
                "Sartaj Sahni - Data Structures, Algorithms and Applications in C++",
                "Robert Sedgewick - Algorithms, Addison-Wesley",
            ]),
            ("CE3041", "Computer Networks", "V", [
                {"title": "Introduction and Physical Layer", "hours": 8, "content": "Topologies, OSI, TCP/IP, switching"},
                {"title": "Data Link Layer", "hours": 9, "content": "Framing, error correction, ARQ, Ethernet"},
                {"title": "Network Layer", "hours": 10, "content": "IPv4, IPv6, routing algorithms, OSPF, BGP"},
                {"title": "Transport Layer", "hours": 9, "content": "UDP, TCP, congestion control, sockets"},
                {"title": "Application Layer and Security", "hours": 6, "content": "DNS, HTTP, SMTP, TLS, firewalls"},
            ], [
                "Andrew S. Tanenbaum - Computer Networks, Pearson",
                "James F. Kurose - Computer Networking: A Top-Down Approach, Pearson",
            ], [
                "Behrouz A. Forouzan - Data Communications and Networking, McGraw-Hill",
                "William Stallings - Data and Computer Communications, Pearson",
            ]),
            ("PE1011", "Physical Education and Sports", "I", [
                {"title": "Introduction to Physical Education", "hours": 4, "content": "Meaning, objectives, Olympic movement"},
                {"title": "Physical Fitness and Nutrition", "hours": 6, "content": "Fitness testing, training, diet, hydration"},
                {"title": "Yoga and Wellness", "hours": 6, "content": "Asanas, pranayama, stress management"},
                {"title": "Team Sports", "hours": 8, "content": "Football, cricket, basketball, volleyball"},
                {"title": "Individual Sports and Injuries", "hours": 6, "content": "Badminton, athletics, RICE protocol"},
            ], [
                "M. L. Kamlesh - Physical Education: Facets and Aspects",
                "Werner Hoeger - Fitness and Wellness, Cengage",
            ], [
                "ACSM - Guidelines for Exercise Testing and Prescription",
                "B. K. S. Iyengar - Light on Yoga, Harper",
            ]),
        ]

        for code, name, sem, raw_units, textbooks, references in samples_data:
            course = cls.db.query(Course).filter(Course.course_code == code, Course.user_id == user.id).first()
            if not course:
                course = Course(
                    user_id=user.id,
                    course_code=code,
                    course_name=name,
                    semester=sem,
                    academic_year="2026-27",
                    program="B.Tech",
                    department="Engineering",
                    status="draft",
                )
                cls.db.add(course)
                cls.db.commit()
                cls.db.refresh(course)

            # Add context snapshot and sections
            course.context_snapshot = {
                "course": {
                    "course_id": str(course.id),
                    "course_name": name,
                    "course_code": code,
                    "semester": sem,
                },
                "modules": raw_units,
                "textbooks": textbooks,
                "references": references,
                "course_outcomes": [
                    {"co_id": f"CO{i+1}", "statement": f"Competence statement {i+1} for {name}"}
                    for i in range(5)
                ],
            }
            cls.db.commit()
            cls.sample_courses.append(course)

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_01_handbook_download_three_sample_courses(self):
        """Generates and downloads handbook for all 3 sample courses, confirming HTTP 200 and XML/docx validity."""
        for course in self.sample_courses:
            url = f"/api/generate/{course.id}/documents/download/handbook"
            res = self.client.get(url, headers=self.headers)
            self.assertEqual(res.status_code, 200, f"Failed downloading handbook for {course.course_code}: {res.text}")
            self.assertIn("application/vnd.openxmlformats-officedocument.wordprocessingml.document", res.headers.get("content-type", ""))
            disp = res.headers.get("content-disposition", "")
            self.assertIn(f"{course.course_code}_2_Lecturer_Handbook.docx", disp)
            self.assertGreater(len(res.content), 5000, "Handbook file is too small")

            # Validate the bytes with our docx validator
            tmp_path = Path("storage") / "exports" / f"test_val_{course.course_code}_Handbook.docx"
            tmp_path.write_bytes(res.content)
            valid, err = validate_docx_file(tmp_path)
            self.assertTrue(valid, f"Handbook docx validation failed for {course.course_code}: {err}")

    def test_02_zip_bundle_download_three_sample_courses(self):
        """Downloads the full ZIP bundle for all 3 sample courses and confirms each archive contains valid docs."""
        for course in self.sample_courses:
            url = f"/api/generate/{course.id}/documents/download-all"
            res = self.client.get(url, headers=self.headers)
            self.assertEqual(res.status_code, 200, f"Failed downloading ZIP for {course.course_code}: {res.text}")
            self.assertIn("application/zip", res.headers.get("content-type", ""))

            zf = zipfile.ZipFile(io.BytesIO(res.content))
            namelist = zf.namelist()
            self.assertNotIn("manifest.json", namelist)
            self.assertNotIn("GENERATION_NOTES.txt", namelist, "Notes file must only exist when something failed")
            docx_names = sorted(n for n in namelist if n.endswith(".docx"))
            code = course.course_code
            self.assertEqual(docx_names, sorted([
                f"{code}_1_AAP.docx", f"{code}_2_Lecturer_Handbook.docx", f"{code}_3_Detailed_Syllabus.docx",
                f"{code}_4_Question_Paper_Audit.docx", f"{code}_5_Question_Paper.docx",
            ]))

            # Verify every .docx file in the zip is valid
            for name in namelist:
                if name.endswith(".docx"):
                    tmp_docx = Path("storage") / "exports" / f"test_zip_val_{Path(name).name}"
                    tmp_docx.write_bytes(zf.read(name))
                    valid, err = validate_docx_file(tmp_docx)
                    self.assertTrue(valid, f"Extracted docx {name} is corrupted: {err}")

    def test_03_deliberate_failure_fault_tolerance(self):
        """Confirms that a failing document generator does NOT block the ZIP bundle or other documents."""
        course = self.sample_courses[0]
        context = dict(course.context_snapshot)

        # Monkey-patch detailed syllabus generator to deliberately fail
        import app.services.export_service as exp
        original_gen = exp.generate_detailed_syllabus_docx
        try:
            def broken_syllabus_gen(ctx):
                raise ValueError("Deliberately induced failure in Detailed Syllabus")

            exp.generate_detailed_syllabus_docx = broken_syllabus_gen

            result = generate_course_documents_bundle(context)
            # Confirms bundle was still created
            self.assertEqual(result["status"], "partial")
            self.assertIn("detailed_syllabus", result["errors"])
            self.assertIn("Deliberately induced failure", result["errors"]["detailed_syllabus"])
            # Confirms other 4 succeeded
            self.assertEqual(len(result["files"]), 4)
            self.assertIn("aap", result["files"])
            self.assertIn("handbook", result["files"])
            self.assertIn("question_paper", result["files"])
            self.assertIn("audit", result["files"])

            # Verify ZIP can still be opened and contains the 4 good files + manifest
            zf = zipfile.ZipFile(result["zip_path"])
            self.assertIn(f"{course.course_code}_1_AAP.docx", zf.namelist())
            self.assertIn(f"{course.course_code}_2_Lecturer_Handbook.docx", zf.namelist())
            self.assertNotIn(f"{course.course_code}_3_Detailed_Syllabus.docx", zf.namelist())
            self.assertNotIn("manifest.json", zf.namelist())
            self.assertIn("GENERATION_NOTES.txt", zf.namelist())
            notes = zf.read("GENERATION_NOTES.txt").decode("utf-8")
            self.assertIn(f"{course.course_code}_3_Detailed_Syllabus.docx", notes)
            self.assertIn("Deliberately induced failure", notes)
            self.assertEqual(result["summary"]["total_failed"], 1)
            self.assertEqual(result["summary"]["total_succeeded"], 4)
            failed_doc = [d for d in result["documents"] if d["status"] == "failed"]
            self.assertEqual([d["key"] for d in failed_doc], ["detailed_syllabus"])
        finally:
            exp.generate_detailed_syllabus_docx = original_gen

    def test_04_asynchronous_job_pattern(self):
        """Tests the background job enqueue and status polling endpoints."""
        import time
        course = self.sample_courses[1]

        # Enqueue job
        res = self.client.post(f"/api/generate/{course.id}/documents/job?doc_type=all", headers=self.headers)
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertIn("job_id", data)
        job_id = data["job_id"]

        # Poll status
        for _ in range(60):
            status_res = self.client.get(f"/api/generate/{course.id}/documents/job/{job_id}", headers=self.headers)
            self.assertEqual(status_res.status_code, 200)
            status_data = status_res.json()
            if status_data["status"] in ("complete", "success", "partial", "failed"):
                break
            time.sleep(1.0)

        self.assertIn(status_data["status"], ("complete", "success"))
        self.assertEqual(status_data["progress"], 100)
        self.assertIn("handbook", status_data["files"])
        self.assertIn("aap", status_data["files"])


if __name__ == "__main__":
    unittest.main()
