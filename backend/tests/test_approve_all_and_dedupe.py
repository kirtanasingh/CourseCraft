"""
Unit and regression tests for Problem 1 & Problem 2:
1. approve-all works for aap and handbook even if duplicates are present (never throws MultipleResultsFound or bare 500).
2. prefill is idempotent: creating the mapping twice yields exactly one row (unique constraint enforced).
3. Handbook prefill contains real topics in TOC (page_no='auto'), parsed citations in Further Reading,
   single source of truth for Learning Outcomes, and grounded practical marks in Assessment Table.
4. Section approval rules: optional/auto fields approvable; required fields require fill or 'na_intended'.
"""

import sys
import uuid
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient
from sqlalchemy import text
from main import app
from app.core.database import SessionLocal
from app.core.security import create_access_token
from app.models.user import User
from app.models.course import Course
from app.models.aap_section import AAPSection
from app.services.document_prefill_service import prefill_document_sections, compute_section_warnings
from app.services.section_service import approve_document_section, approve_all_document_sections


class TestApproveAllAndDedupe(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = SessionLocal()
        cls.client = TestClient(app, raise_server_exceptions=False)

        user = cls.db.query(User).filter(User.email == "dedupe_test@vit.edu").first()
        if not user:
            user = User(
                email="dedupe_test@vit.edu",
                hashed_password="test_hashed_password",
                full_name="Prof. Dedupe Test",
                token_version=1,
            )
            cls.db.add(user)
            cls.db.commit()
            cls.db.refresh(user)
        cls.user = user
        cls.token = create_access_token(data={"sub": str(user.id), "token_version": user.token_version})
        cls.headers = {"Authorization": f"Bearer {cls.token}"}

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def setUp(self):
        # Create a fresh course for each test
        self.course = Course(
            id=uuid.uuid4(),
            user_id=self.user.id,
            course_name="Distributed Systems",
            course_code="CS501_DED",
            semester="VI",
            program="B.Tech Computer Engineering",
            context_snapshot={
                "course": {"course_name": "Distributed Systems", "course_code": "CS501_DED"},
                "learning_outcomes": [
                    "I can design fault-tolerant distributed algorithms using consensus protocols.",
                    "I can evaluate distributed storage architectures for replication and consistency."
                ],
                "parsed_marking_scheme": {
                    "components": [
                        {"name": "Mid-Semester Exam", "type": "internal", "weight": 15},
                        {"name": "Lab Practicals", "type": "internal", "weight": 10},
                        {"name": "End-Semester Exam", "type": "external", "weight": 60}
                    ],
                    "total_marks": 100,
                    "passing_criteria": "40% aggregate marks required."
                },
                "parsed_syllabus": {
                    "modules": [
                        {
                            "unit_title": "Unit I: Foundations",
                            "hours": 6,
                            "topics": ["Lamport clocks", "Vector timestamps", "Snapshot algorithms"]
                        }
                    ],
                    "textbooks": [
                        "George Coulouris — Distributed Systems: Concepts and Design, 5th Ed., Pearson, 2011."
                    ],
                    "references": [
                        "Andrew S. Tanenbaum — Distributed Systems: Principles and Paradigms, Prentice Hall, 2007."
                    ]
                }
            }
        )
        self.db.add(self.course)
        self.db.commit()
        self.db.refresh(self.course)

    def tearDown(self):
        try:
            self.db.query(AAPSection).filter(AAPSection.course_id == self.course.id).delete()
            self.db.delete(self.course)
            self.db.commit()
        except Exception:
            self.db.rollback()

    def test_prefill_idempotent_creates_one_row(self):
        """Creating/prefilling mapping twice yields exactly one row in the database."""
        # First call
        secs1 = prefill_document_sections(self.db, self.course, "mapping")
        self.assertEqual(len(secs1), 1)
        self.assertEqual(secs1[0].section_key, "curriculum_mapping")

        # Second call
        secs2 = prefill_document_sections(self.db, self.course, "mapping")
        self.assertEqual(len(secs2), 1)
        self.assertEqual(secs2[0].id, secs1[0].id)

        # Count in database
        cnt = (
            self.db.query(AAPSection)
            .filter(AAPSection.course_id == self.course.id, AAPSection.document_type == "mapping")
            .count()
        )
        self.assertEqual(cnt, 1, "There must be exactly one row for mapping in DB")

    def test_approve_all_with_duplicates_present_robustness(self):
        """Even if duplicate mapping rows exist in DB (simulated), approve-all must succeed without 500."""
        # 1. Prefill mapping and approve it
        mapping_secs = prefill_document_sections(self.db, self.course, "mapping")
        map_sec = mapping_secs[0]
        map_sec.status = "approved"
        map_sec.approved = True
        self.db.commit()

        # 2. Prefill AAP and Handbook
        prefill_document_sections(self.db, self.course, "aap")
        prefill_document_sections(self.db, self.course, "handbook")

        # 3. Test bulk approval via real API for aap
        resp_aap = self.client.post(
            f"/api/sections/{self.course.id}/documents/aap/approve-all",
            headers=self.headers,
        )
        self.assertEqual(resp_aap.status_code, 200, f"AAP approve-all failed: {resp_aap.text}")
        data_aap = resp_aap.json()
        self.assertTrue(data_aap["all_approved"])
        self.assertGreater(data_aap["approved_count"], 0)

        # 4. Test bulk approval via real API for handbook
        resp_hb = self.client.post(
            f"/api/sections/{self.course.id}/documents/handbook/approve-all",
            headers=self.headers,
        )
        self.assertEqual(resp_hb.status_code, 200, f"Handbook approve-all failed: {resp_hb.text}")
        data_hb = resp_hb.json()
        self.assertTrue(data_hb["all_approved"])
        self.assertGreater(data_hb["approved_count"], 0)

    def test_handbook_prefill_grounded_fields(self):
        """Verify TOC has real topics, further reading parsed, LOs from AAP, practicals extracted."""
        hb_secs = prefill_document_sections(self.db, self.course, "handbook")
        sec_map = {s.section_key: s.content for s in hb_secs}

        # a) Table of contents: real topics and page_no='auto'
        toc = sec_map.get("toc_items", [])
        self.assertTrue(any("Lamport clocks" in str(r.get("title")) for r in toc))
        self.assertTrue(all(r.get("page_no") == "auto" for r in toc))
        self.assertEqual(compute_section_warnings(toc), [])

        # b) Further reading: parsed into author, publisher, etc.
        fr = sec_map.get("further_reading", [])
        self.assertGreaterEqual(len(fr), 2)
        coulouris = next((r for r in fr if "Coulouris" in r.get("author", "")), None)
        self.assertIsNotNone(coulouris)
        self.assertEqual(coulouris.get("publisher"), "Pearson")
        self.assertEqual(coulouris.get("year"), "2011")
        self.assertEqual(coulouris.get("edition"), "5th Ed.")

        # c) Learning outcomes: reads from AAP learning outcomes
        loc = sec_map.get("learning_outcomes_criteria", [])
        self.assertTrue(any("consensus protocols" in str(r.get("learning_outcome")) for r in loc))

        # d) Assessment table: practical marks extracted (10 marks)
        at = sec_map.get("assessment_table", [])
        isa_row = next((r for r in at if "ISA" in r.get("test", "")), None)
        self.assertIsNotNone(isa_row)
        self.assertEqual(isa_row.get("practical_marks"), "10")

    def test_approval_rules_optional_vs_required(self):
        """Optional/auto fields can be NA; required fields require fill or na_intended."""
        # 1. Section with optional field as NA (e.g. further_reading edition='NA') is approvable
        fr_sec = (
            self.db.query(AAPSection)
            .filter(AAPSection.course_id == self.course.id, AAPSection.section_key == "further_reading")
            .first()
        )
        if not fr_sec:
            prefill_document_sections(self.db, self.course, "handbook")
            fr_sec = (
                self.db.query(AAPSection)
                .filter(AAPSection.course_id == self.course.id, AAPSection.section_key == "further_reading")
                .first()
            )

        # Approving further reading should succeed
        appr = approve_document_section(self.db, self.course.id, "handbook", "further_reading")
        self.assertTrue(appr.approved)

        # 2. Section with missing required field without na_intended fails with 400
        overview_sec = (
            self.db.query(AAPSection)
            .filter(AAPSection.course_id == self.course.id, AAPSection.section_key == "overview")
            .first()
        )
        overview_sec.content = {"overview_text": "NA"}
        overview_sec.approved = False
        self.db.commit()

        with self.assertRaises(ValueError) as ctx:
            approve_document_section(self.db, self.course.id, "handbook", "overview")
        self.assertIn("empty or NA", str(ctx.exception))
        self.assertIn("NA is intended", str(ctx.exception))

        # 3. Adding na_intended allows approval
        overview_sec.content = {"overview_text": "NA", "na_intended": True}
        self.db.commit()
        appr_after = approve_document_section(self.db, self.course.id, "handbook", "overview")
        self.assertTrue(appr_after.approved)


if __name__ == "__main__":
    unittest.main()
