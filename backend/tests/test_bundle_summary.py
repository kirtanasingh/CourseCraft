"""
Bundle generation: summary API, naming, no manifest.json, GENERATION_NOTES.txt on failure,
retry, and docx validity (Word -> PDF) for PE090, Operating Systems and Machine Learning.
"""
import io
import json
import sys
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient
from main import app
from app.core.database import SessionLocal
from app.core.security import create_access_token
from app.models.aap_section import AAPSection
from app.models.course import Course
from app.models.user import User
from app.services import export_service as exp
from app.services.docx_validation_service import validate_docx_file

EXPECTED = lambda code: [
    f"{code}_1_AAP.docx",
    f"{code}_2_Lecturer_Handbook.docx",
    f"{code}_3_Detailed_Syllabus.docx",
    f"{code}_4_Question_Paper_Audit.docx",
    f"{code}_5_Question_Paper.docx",
]
OUT_DIR = Path("storage") / "test_outputs" / "bundle_check"


def _headers_for(db, user_id):
    user = db.get(User, user_id)
    token = create_access_token(data={"sub": str(user.id), "token_version": user.token_version})
    return {"Authorization": f"Bearer {token}"}


class TestBundleSummary(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = SessionLocal()
        cls.client = TestClient(app, raise_server_exceptions=False)
        cls.courses = {}
        cls.temp_course = None

        pe = cls.db.query(Course).filter(Course.course_code == "PE090").first()
        ml = cls.db.query(Course).filter(Course.course_code == "ML101").first()
        assert pe and ml, "PE090 and ML101 must exist in the local DB"
        cls.courses["PE090"] = pe
        cls.courses["ML101"] = ml

        os_course = Course(
            user_id=ml.user_id,
            course_name="Operating Systems",
            course_code="OS301",
            semester="V",
            academic_year="2026-27",
            program="B.Tech",
            department="Information Technology",
            status="draft",
            context_snapshot={
                "modules": [
                    {"title": "Introduction and Processes", "hours": 8, "content": "Process model, threads, scheduling"},
                    {"title": "Synchronization and Deadlocks", "hours": 8, "content": "Semaphores, monitors, deadlock handling"},
                    {"title": "Memory Management", "hours": 8, "content": "Paging, segmentation, virtual memory"},
                    {"title": "File Systems and I/O", "hours": 8, "content": "File organisation, disk scheduling"},
                ],
                "textbooks": ["Silberschatz, Galvin, Gagne - Operating System Concepts, Wiley"],
                "course_outcomes": [
                    {"co_id": f"CO{i+1}", "statement": f"Outcome {i+1} for Operating Systems"} for i in range(5)
                ],
            },
        )
        cls.db.add(os_course)
        cls.db.commit()
        cls.db.refresh(os_course)
        cls.temp_course = os_course
        cls.courses["OS301"] = os_course

    @classmethod
    def tearDownClass(cls):
        try:
            if cls.temp_course is not None:
                cls.db.query(AAPSection).filter(AAPSection.course_id == cls.temp_course.id).delete()
                cls.db.delete(cls.temp_course)
                cls.db.commit()
        finally:
            cls.db.close()

    def _bundle(self, code, only=None):
        course = self.courses[code]
        url = f"/api/generate/{course.id}/documents/bundle" + (f"?only={only}" if only else "")
        res = self.client.post(url, headers=_headers_for(self.db, course.user_id))
        self.assertEqual(res.status_code, 200, res.text)
        data = res.json()
        zf = zipfile.ZipFile(Path("storage") / "exports" / data["zip_filename"])
        return data, zf

    def test_01_bundles_for_three_courses(self):
        for code in ("PE090", "OS301", "ML101"):
            data, zf = self._bundle(code)
            names = zf.namelist()
            print(f"\n=== {code}: status={data['status']} summary={data['summary']}")
            for info in zf.infolist():
                print(f"    {info.filename}  ({info.file_size} bytes)")
            self.assertEqual(data["status"], "success", f"{code}: {data['errors']}")
            self.assertNotIn("manifest.json", names)
            self.assertNotIn("GENERATION_NOTES.txt", names)
            self.assertEqual(sorted(names), sorted(EXPECTED(code)))
            self.assertEqual([d["filename"] for d in data["documents"]], EXPECTED(code))
            self.assertTrue(all(d["status"] == "generated" for d in data["documents"]))

    def test_02_forced_failure_summary_notes_and_retry(self):
        code = "PE090"
        original = exp.generate_aap_docx
        try:
            def broken(_ctx):
                raise KeyError(0)

            exp.generate_aap_docx = broken
            data, zf = self._bundle(code)
            print("\n=== FORCED FAILURE (AAP raises KeyError(0)) API summary:")
            print(json.dumps({"status": data["status"], "summary": data["summary"], "errors": data["errors"]}, indent=2))
            print(json.dumps([{k: d[k] for k in ("number", "filename", "status", "reason")} for d in data["documents"]], indent=2))
            names = zf.namelist()
            print("zip listing:", names)
            self.assertEqual(data["status"], "partial")
            self.assertNotIn("manifest.json", names)
            self.assertNotIn(f"{code}_1_AAP.docx", names)
            self.assertEqual(len([n for n in names if n.endswith(".docx")]), 4)
            self.assertIn("GENERATION_NOTES.txt", names)
            self.assertNotEqual(data["errors"]["aap"].strip(), "0", "error must not be just str(e)")
            self.assertIn("KeyError", data["errors"]["aap"])
            notes = zf.read("GENERATION_NOTES.txt").decode("utf-8")
            print("--- GENERATION_NOTES.txt ---\n" + notes)
            self.assertIn(f"{code}_1_AAP.docx", notes)
        finally:
            exp.generate_aap_docx = original

        # Retry only the failed document
        data, zf = self._bundle(code, only="aap")
        print("=== AFTER RETRY ===", data["status"], data["summary"], zf.namelist())
        self.assertEqual(data["status"], "success")
        self.assertNotIn("GENERATION_NOTES.txt", zf.namelist())
        self.assertEqual(sorted(zf.namelist()), sorted(EXPECTED(code)))

    def test_03_download_all_endpoint_has_no_manifest(self):
        course = self.courses["PE090"]
        res = self.client.get(f"/api/generate/{course.id}/documents/download-all", headers=_headers_for(self.db, course.user_id))
        self.assertEqual(res.status_code, 200, res.text)
        names = zipfile.ZipFile(io.BytesIO(res.content)).namelist()
        self.assertNotIn("manifest.json", names)
        self.assertEqual(sorted(names), sorted(EXPECTED("PE090")))

    def test_04_every_docx_is_valid_and_converts_to_pdf(self):
        try:
            import fitz
            import pythoncom
            import win32com.client
            pythoncom.CoInitialize()
            word = win32com.client.DispatchEx("Word.Application")
            word.Visible = False
            word.DisplayAlerts = 0
        except Exception as e:
            self.skipTest(f"Word COM not available: {e}")
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        report = []
        try:
            for code in ("PE090", "OS301", "ML101"):
                _, zf = self._bundle(code)
                for name in zf.namelist():
                    docx_path = (OUT_DIR / name).resolve()
                    docx_path.write_bytes(zf.read(name))
                    valid, err = validate_docx_file(docx_path)
                    self.assertTrue(valid, f"{name}: {err}")
                    pdf_path = docx_path.with_suffix(".pdf")
                    if pdf_path.exists():
                        pdf_path.unlink()
                    doc = word.Documents.Open(str(docx_path), ReadOnly=True)
                    doc.SaveAs(str(pdf_path), FileFormat=17)
                    doc.Close(SaveChanges=0)
                    pages = len(fitz.open(str(pdf_path)))
                    self.assertGreater(pages, 0, f"{name}: PDF has no pages")
                    report.append((name, pages))
        finally:
            word.Quit()
        print("\n=== docx -> PDF (Word) ===")
        for name, pages in report:
            print(f"    OK  {name}: {pages} pages")


if __name__ == "__main__":
    unittest.main(verbosity=2)
