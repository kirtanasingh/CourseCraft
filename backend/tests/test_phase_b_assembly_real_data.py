"""
Phase B Tests:
- Real assembly preview + bundle generation for PCIT15T and AEC01T
- Verifies exact filenames (<Code>_1_AAP.docx ... <Code>_VIT_Course_Documents.zip), real sizes,
  approved section counts, and job start -> poll step statuses (no unrun/failed step marked completed)
"""
from __future__ import annotations

import time
import uuid
from unittest.mock import patch
from fastapi.testclient import TestClient

from main import app
from app.core.database import SessionLocal
from app.core.security import create_access_token
from app.models.aap_section import AAPSection
from app.models.course import Course
from app.models.user import User
from app.services.document_schemas import DOCUMENT_SECTIONS_MAP

client = TestClient(app)


def _create_course_with_sections(db, owner: User, code: str, name: str, approved_count: int = 4) -> Course:
    course = Course(
        id=uuid.uuid4(),
        user_id=owner.id,
        course_code=code,
        course_name=name,
        semester="5",
        department="Information Technology",
        program="B.Tech Information Technology",
        teaching_hours=30,
        credits=3,
        context_snapshot={
            "course": {"course_code": code, "course_name": name, "semester": "5", "teaching_hours": 30},
            "modules": [
                {"module_no": 1, "title": f"{name} Basics", "topics": "Core principles", "hours": 15},
                {"module_no": 2, "title": f"{name} Applications", "topics": "Practical case studies", "hours": 15},
            ],
            "course_outcomes": [
                {"co": "CO1", "description": f"Understand {name} concepts.", "blooms_level": "L2"},
                {"co": "CO2", "description": f"Apply {name} algorithms.", "blooms_level": "L3"},
            ],
        },
    )
    db.add(course)
    db.flush()

    aap_defs = DOCUMENT_SECTIONS_MAP["aap"]
    co_list = [
        {"co_code": "CO1", "co": "CO1", "description": f"Understand {name} concepts.", "statement": f"Understand {name} concepts.", "blooms_level": "L2"},
        {"co_code": "CO2", "co": "CO2", "description": f"Apply {name} algorithms.", "statement": f"Apply {name} algorithms.", "blooms_level": "L3"},
    ]
    for idx, sec in enumerate(aap_defs):
        is_ok = idx < approved_count
        content = co_list if sec["key"] == "course_outcomes" else {"text": f"{code} {sec['title']}"}
        db.add(
            AAPSection(
                id=uuid.uuid4(),
                course_id=course.id,
                document_type="aap",
                section_key=sec["key"],
                content=content,
                status="approved" if is_ok else "draft",
                approved=is_ok,
                version=1,
            )
        )
    db.commit()
    return course


def test_assembly_preview_and_real_bundle_pcit15t_and_aec01t():
    db = SessionLocal()
    try:
        owner = User(
            id=uuid.uuid4(),
            email=f"asm_{uuid.uuid4().hex[:6]}@vit.edu",
            hashed_password="x",
            full_name="Prof. Meera Iyer",
            department="Information Technology",
            roles=["faculty"],
            token_version=1,
        )
        db.add(owner)
        db.flush()

        pcit = _create_course_with_sections(db, owner, "PCIT15T", "Machine Learning", approved_count=6)
        aec = _create_course_with_sections(db, owner, "AEC01T", "Effective Communication", approved_count=3)
        headers = {"Authorization": f"Bearer {create_access_token({'sub': str(owner.id), 'token_version': owner.token_version})}"}

        with patch("app.services.external_verifier_service.fetch_url", return_value=None):
            for course, expected_aap_approved in ((pcit, 6), (aec, 3)):
                r_prev = client.get(f"/api/generate/{course.id}/documents/assembly-preview", headers=headers)
                assert r_prev.status_code == 200
                prev = r_prev.json()
                assert prev["course_code"] == course.course_code
                assert prev["course_name"] == course.course_name
                assert prev["aap_approved_count"] == expected_aap_approved
                assert prev["zip_filename"] == f"{course.course_code}_VIT_Course_Documents.zip"
                fnames = {d["key"]: d["filename"] for d in prev["documents"]}
                assert fnames["aap"] == f"{course.course_code}_1_AAP.docx"
                assert fnames["handbook"] == f"{course.course_code}_2_Lecturer_Handbook.docx"
                assert fnames["detailed_syllabus"] == f"{course.course_code}_3_Detailed_Syllabus.docx"
                assert fnames["audit"] == f"{course.course_code}_4_Question_Paper_Audit.docx"

                # Start real job & poll until complete/partial
                r_start = client.post(f"/api/generate/{course.id}/documents/job?doc_type=all", headers=headers)
                assert r_start.status_code == 200
                job_id = r_start.json()["job_id"]
                assert len(r_start.json()["steps"]) == 6

                job_data = None
                for _ in range(40):
                    r_poll = client.get(f"/api/generate/{course.id}/documents/job/{job_id}", headers=headers)
                    assert r_poll.status_code == 200
                    job_data = r_poll.json()
                    if job_data["status"] in ("success", "complete", "partial", "failed"):
                        break
                    time.sleep(0.25)

                assert job_data is not None
                assert job_data["status"] in ("success", "complete", "partial")
                assert job_data["progress"] == 100
                assert job_data["zip_filename"] == f"{course.course_code}_VIT_Course_Documents.zip"
                assert job_data["zip_size_bytes"] > 0

                # Question paper was not created for synthetic test course -> its step MUST NOT claim completed
                qp_step = next(s for s in job_data["steps"] if s["key"] == "question_paper")
                assert qp_step["status"] == "failed"
                assert qp_step["reason"]

                aap_doc = next(d for d in job_data["documents"] if d["key"] == "aap")
                assert aap_doc["status"] == "generated"
                assert (aap_doc["size_bytes"] or 0) > 0
                assert aap_doc["filename"] == f"{course.course_code}_1_AAP.docx"
    finally:
        db.close()
