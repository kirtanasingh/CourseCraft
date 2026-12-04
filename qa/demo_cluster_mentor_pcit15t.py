"""
Phase D Demo Script: End-to-End Cluster Mentor Review Workflow on PCIT15T (Machine Learning).

Creates a cluster, one faculty user, and one cluster mentor user, then runs the complete
independent review cycle on PCIT15T (both AAP and Detailed Syllabus) via FastAPI TestClient,
printing the step-by-step document & review status table and event timelines.
"""

from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path
from typing import Any, Dict, List

os.environ.setdefault("TESTING", "1")

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from fastapi.testclient import TestClient  # noqa: E402
from main import app  # noqa: E402
from app.core.database import SessionLocal  # noqa: E402
from app.core.security import create_access_token, hash_password  # noqa: E402
from app.models.aap_section import AAPSection  # noqa: E402
from app.models.course import Course  # noqa: E402
from app.models.user import User  # noqa: E402
from app.services.document_schemas import DOCUMENT_SECTIONS_MAP  # noqa: E402
from app.services.review_workflow_service import create_cluster_and_assign_member  # noqa: E402


def _hdr(u: User) -> Dict[str, str]:
    tok = create_access_token({"sub": str(u.id), "token_version": u.token_version})
    return {"Authorization": f"Bearer {tok}"}


def _print_status_table(lines: List[str], step_title: str, client: TestClient, fac_hdr: Dict[str, str], course_id: uuid.UUID) -> None:
    lc = client.get(f"/api/reviews/course-status/{course_id}", headers=fac_hdr).json()["documents"]
    lines.append(f"\n--- {step_title} ---")
    lines.append("Document          | Lifecycle Badge  | Review Status     | Ver | Rating")
    lines.append("------------------+------------------+-------------------+-----+-------")
    for dt in ("aap", "detailed_syllabus", "lecturer_guide", "question_paper", "question_paper_audit", "lecturer_notes"):
        d = lc[dt]
        ver = f"v{d['latest_version_no']}" if d["latest_version_no"] else "--"
        rat = f"{d['latest_rating']}/5" if d["latest_rating"] else "--"
        st = d["latest_review_status"] or ("not_supported" if not d["has_equivalent"] else "not_submitted")
        lines.append(f"{dt:<17} | {d['badge_label']:<16} | {st:<17} | {ver:<3} | {rat}")


def main() -> None:
    out_dir = ROOT / "qa" / "e2e_outputs"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / "cluster_mentor_demo_pcit15t.txt"

    client = TestClient(app)
    db = SessionLocal()
    lines: List[str] = []
    lines.append("=== CLUSTER MENTOR WORKFLOW DEMO: PCIT15T (Machine Learning) ===")
    lines.append("Document Mapping Summary:")
    lines.append("  * aap -> Academic Activity Plan (aap_generator.py)")
    lines.append("  * detailed_syllabus -> Detailed Syllabus (detailed_syllabus_studio_docx.py)")
    lines.append("  * question_paper -> Question Paper (question_paper_generator.py)")
    lines.append("  * question_paper_audit (audit) -> Question Paper Audit (audit_generator.py)")
    lines.append("  * lecturer_guide (handbook) -> Course Handbook / Lecturer Guide (handbook_generator.py)")
    lines.append("  * lecturer_notes -> NO standalone generator in CourseCraft (module lecture notes are handbook subsections)")

    try:
        tag = uuid.uuid4().hex[:6]
        fac = User(
            id=uuid.uuid4(),
            email=f"pcit15t_faculty_{tag}@vit.edu",
            hashed_password=hash_password("DemoPass1!"),
            full_name="Prof. Aarav Mehta (Faculty)",
            department="Information Technology",
            roles=["faculty"],
            token_version=1,
        )
        mentor = User(
            id=uuid.uuid4(),
            email=f"pcit15t_mentor_{tag}@vit.edu",
            hashed_password=hash_password("DemoPass1!"),
            full_name="Dr. Priya Deshpande (Cluster Mentor)",
            department="Information Technology",
            roles=["faculty", "cluster_mentor"],
            token_version=1,
        )
        db.add_all([fac, mentor])
        db.flush()

        cluster = create_cluster_and_assign_member(
            db,
            cluster_name=f"Machine Learning Demo ({tag})",
            department="Information Technology",
            user=mentor,
            member_role="mentor",
        )
        create_cluster_and_assign_member(
            db,
            cluster_name=cluster.name,
            department=cluster.department,
            user=fac,
            member_role="faculty",
        )

        course = Course(
            id=uuid.uuid4(),
            user_id=fac.id,
            course_name="Machine Learning",
            course_code="PCIT15T",
            semester="5",
            department="Information Technology",
            cluster_id=cluster.id,
        )
        db.add(course)
        db.flush()

        for dt in ("aap", "detailed_syllabus"):
            for item in DOCUMENT_SECTIONS_MAP[dt]:
                db.add(
                    AAPSection(
                        id=uuid.uuid4(),
                        course_id=course.id,
                        document_type=dt,
                        section_key=item["key"],
                        content={"summary": f"PCIT15T {dt} - {item['title']} v1"},
                        status="pending",
                        approved=False,
                        version=1,
                    )
                )
        db.commit()

        fac_h = _hdr(fac)
        men_h = _hdr(mentor)

        # Step 1: Initial AI-generated state
        _print_status_table(lines, "STEP 1: Initial AI-generated documents (before faculty approval)", client, fac_h, course.id)

        # Step 2: Faculty approves AAP & Detailed Syllabus sections -> submits both
        db.query(AAPSection).filter(AAPSection.course_id == course.id).update({"status": "approved", "approved": True})
        db.commit()
        _print_status_table(lines, "STEP 2: Faculty approves AAP & Detailed Syllabus sections", client, fac_h, course.id)

        aap_v1 = client.post(
            "/api/reviews/submit",
            headers=fac_h,
            json={"course_id": str(course.id), "document_type": "aap", "cluster_id": str(cluster.id), "mentor_id": str(mentor.id)},
        ).json()
        ds_v1 = client.post(
            "/api/reviews/submit",
            headers=fac_h,
            json={"course_id": str(course.id), "document_type": "detailed_syllabus", "cluster_id": str(cluster.id), "mentor_id": str(mentor.id)},
        ).json()
        _print_status_table(lines, "STEP 3: Submitted PCIT15T AAP (v1) & Detailed Syllabus (v1)", client, fac_h, course.id)

        # Step 4: Mentor opens AAP -> adds required_change comment -> rates 3/5 -> Requests Changes; Mentor approves Detailed Syllabus
        client.get(f"/api/reviews/{aap_v1['id']}/document", headers=men_h)
        cm = client.post(
            f"/api/reviews/{aap_v1['id']}/comments",
            headers=men_h,
            json={"section_key": "course_outcomes", "kind": "required_change", "text": "Refine CO3 for Gradient Boosting & SVM generalization analysis."},
        ).json()
        client.post(
            f"/api/reviews/{aap_v1['id']}/request-changes",
            headers=men_h,
            json={"overall_feedback": "Update CO3 Bloom verb and add practical PCA rubric alignment.", "rating": 3},
        )
        client.get(f"/api/reviews/{ds_v1['id']}/document", headers=men_h)
        client.post(
            f"/api/reviews/{ds_v1['id']}/approve",
            headers=men_h,
            json={"overall_feedback": "Complete modules, CO-PO matrices, and practical alignment.", "rating": 5},
        )
        _print_status_table(lines, "STEP 4: Mentor requests changes on AAP (3/5) and approves Detailed Syllabus (5/5)", client, fac_h, course.id)

        # Step 5: Faculty replies & resolves comment, edits CO section, resubmits AAP -> v2
        client.post(
            f"/api/reviews/{aap_v1['id']}/reply",
            headers=fac_h,
            json={"comment_id": cm["id"], "faculty_reply": "Revised CO3 to 'Evaluate ensemble and kernel models on noisy datasets' + updated PCA rubric.", "resolve": True},
        )
        co_row = db.query(AAPSection).filter(
            AAPSection.course_id == course.id, AAPSection.document_type == "aap", AAPSection.section_key == "course_outcomes"
        ).first()
        co_row.content = {"summary": "PCIT15T revised CO3: Evaluate ensemble and kernel models on noisy datasets"}
        co_row.version = 2
        db.commit()
        aap_v2 = client.post(f"/api/reviews/{aap_v1['id']}/resubmit", headers=fac_h).json()
        _print_status_table(lines, "STEP 5: Faculty replies, updates COs, and resubmits AAP as v2", client, fac_h, course.id)

        # Step 6: Mentor checks v2 diff & faculty reply -> Approves AAP v2 (5/5)
        doc2 = client.get(f"/api/reviews/{aap_v2['id']}/document", headers=men_h).json()
        lines.append(f"\n[Mentor Resubmission Diff Check] changed_section_keys={doc2['changed_section_keys']} | prev_comments={len(doc2['previous_unresolved_comments'])}")
        client.post(
            f"/api/reviews/{aap_v2['id']}/approve",
            headers=men_h,
            json={"overall_feedback": "Verified CO3 revision in v2. Approved for semester release.", "rating": 5},
        )
        _print_status_table(lines, "STEP 6: Mentor verifies v2 diff & approves AAP v2 (5/5)", client, fac_h, course.id)

        det_v1 = client.get(f"/api/reviews/{aap_v1['id']}", headers=fac_h).json()
        det_v2 = client.get(f"/api/reviews/{aap_v2['id']}", headers=fac_h).json()
        lines.append("\n=== EVENT TIMELINE SUMMARY ===")
        lines.append("AAP v1 events: " + " -> ".join(e["event"] for e in det_v1["history"]))
        lines.append("AAP v2 events: " + " -> ".join(e["event"] for e in det_v2["history"]))

        report = "\n".join(lines)
        out_file.write_text(report, encoding="utf-8")
        print(report)
    finally:
        db.rollback()
        db.close()


if __name__ == "__main__":
    main()
