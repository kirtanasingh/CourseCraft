import os
import sys
import uuid
import unittest
from datetime import datetime
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient
from main import app
from app.core.database import SessionLocal
from app.models.user import User
from app.models.course import Course
from app.models.activity_event import ActivityEvent
from app.core.security import hash_password, create_access_token
from app.services.analytics_service import log_activity_event


class TestAnalytics(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.db = SessionLocal()

        # User 1: Fresh user with zero courses
        cls.user1_email = f"user1_{uuid.uuid4().hex[:8]}@vit.edu"
        cls.user1 = User(
            id=uuid.uuid4(),
            email=cls.user1_email,
            hashed_password=hash_password("UserPass123!"),
            full_name="Fresh User",
            token_version=1,
        )
        cls.db.add(cls.user1)

        # User 2: Active user with 2 courses and activity events
        cls.user2_email = f"user2_{uuid.uuid4().hex[:8]}@vit.edu"
        cls.user2 = User(
            id=uuid.uuid4(),
            email=cls.user2_email,
            hashed_password=hash_password("UserPass123!"),
            full_name="Active Faculty",
            token_version=1,
        )
        cls.db.add(cls.user2)
        cls.db.commit()

        cls.token1 = create_access_token(data={"sub": str(cls.user1.id), "token_version": 1})
        cls.token2 = create_access_token(data={"sub": str(cls.user2.id), "token_version": 1})

        # Add 2 courses for User 2
        cls.course1 = Course(
            id=uuid.uuid4(),
            user_id=cls.user2.id,
            course_name="Machine Learning",
            course_code="CS401",
            semester="VII",
            status="complete",
            context_snapshot={
                "course_outcomes": [
                    {"co_id": "CO1", "blooms_level": "Understand", "mappings": ["PO1"]},
                    {"co_id": "CO2", "blooms_level": "Apply", "mappings": ["PO2", "PO3"]},
                    {"co_id": "CO3", "blooms_level": "Analyze", "mappings": ["PO3"]},
                ],
                "nba_compliance": {"overall_pass": True},
            },
        )
        cls.course2 = Course(
            id=uuid.uuid4(),
            user_id=cls.user2.id,
            course_name="Compiler Design",
            course_code="CS402",
            semester="VII",
            status="draft",
            context_snapshot={
                "course_outcomes": [
                    {"co_id": "CO1", "blooms_level": "Understand", "mappings": ["PO1"]},
                    {"co_id": "CO2", "blooms_level": "Analyze", "mappings": []},
                ],
                "nba_compliance": {"overall_pass": False},
            },
        )
        cls.db.add(cls.course1)
        cls.db.add(cls.course2)
        cls.db.commit()

        # Add activity events for User 2
        log_activity_event(
            db=cls.db,
            user_id=cls.user2.id,
            event_type="course_created",
            course_id=cls.course1.id,
            metadata={"description": "Created course CS401: Machine Learning"},
        )
        log_activity_event(
            db=cls.db,
            user_id=cls.user2.id,
            event_type="file_uploaded",
            course_id=cls.course1.id,
            metadata={"description": "Uploaded syllabus for CS401"},
        )
        log_activity_event(
            db=cls.db,
            user_id=cls.user2.id,
            event_type="document_generated",
            course_id=cls.course1.id,
            metadata={"description": "Generated complete AAP dossier for CS401"},
        )

    @classmethod
    def tearDownClass(cls):
        try:
            # Delete events
            cls.db.query(ActivityEvent).filter(ActivityEvent.user_id.in_([cls.user1.id, cls.user2.id])).delete(synchronize_session=False)
            # Delete courses
            cls.db.query(Course).filter(Course.user_id.in_([cls.user1.id, cls.user2.id])).delete(synchronize_session=False)
            # Delete users
            cls.db.query(User).filter(User.id.in_([cls.user1.id, cls.user2.id])).delete(synchronize_session=False)
            cls.db.commit()
        finally:
            cls.db.close()

    def test_01_fresh_account_returns_clean_empty_state(self):
        """User 1 with zero courses should receive empty=True with 0 totals and zero crash."""
        res = self.client.get(
            "/api/analytics/dashboard",
            headers={"Authorization": f"Bearer {self.token1}"},
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data["empty"])
        self.assertEqual(data["total_courses"], 0)
        self.assertEqual(data["total_aaps"], 0)
        self.assertEqual(data["hours_saved"], 0)
        self.assertEqual(data["traditional_hours"], 0)
        self.assertEqual(data["coursecraft_hours"], 0)
        self.assertEqual(len(data["recent_activity"]), 0)
        self.assertEqual(len(data["kpis"]), 5)

    def test_02_populated_account_aggregates_real_stats(self):
        """User 2 should receive real aggregated stats, KPIs, and recent activity."""
        res = self.client.get(
            "/api/analytics/dashboard",
            headers={"Authorization": f"Bearer {self.token2}"},
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertFalse(data["empty"])
        self.assertEqual(data["total_courses"], 2)
        self.assertEqual(data["total_aaps"], 1)  # course1 is complete
        # 2 courses * 40h = 80h traditional, 2 * 8h = 16h coursecraft -> 64h saved
        self.assertEqual(data["traditional_hours"], 80)
        self.assertEqual(data["coursecraft_hours"], 16)
        self.assertEqual(data["hours_saved"], 64)

        # Check Bloom distribution counts
        bloom_levels = {b["level"]: b["count"] for b in data["bloom_data"]}
        self.assertGreater(bloom_levels["L2"], 0)  # Understand
        self.assertGreater(bloom_levels["L4"], 0)  # Analyze

        # Check recent activity
        self.assertGreaterEqual(len(data["recent_activity"]), 3)
        descriptions = [e["description"] for e in data["recent_activity"]]
        self.assertTrue(any("CS401" in d for d in descriptions))

    def test_03_strict_user_isolation(self):
        """User 1 must never see User 2's courses or activities in analytics."""
        res = self.client.get(
            "/api/analytics/dashboard",
            headers={"Authorization": f"Bearer {self.token1}"},
        )
        data = res.json()
        self.assertTrue(data["empty"])
        self.assertEqual(data["total_courses"], 0)
        self.assertEqual(len(data["recent_activity"]), 0)

    def test_04_date_range_query(self):
        """Testing date range parameter does not crash and returns schema."""
        for r in ["This Semester", "Last 30 Days", "All Time"]:
            res = self.client.get(
                f"/api/analytics/dashboard?range={r}",
                headers={"Authorization": f"Bearer {self.token2}"},
            )
            self.assertEqual(res.status_code, 200)
            self.assertIn("kpis", res.json())


if __name__ == "__main__":
    unittest.main()
