"""
Idempotent Demo Seed Service (`is_demo=True`) for VIT Information Technology clusters,
realistic faculty & cluster mentor accounts, and clean PCIT15T demo course(s).

Usage:
  python -m app.services.demo_seed seed
  python -m app.services.demo_seed remove
"""
from __future__ import annotations

import argparse
import sys
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

import sqlalchemy as sa
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.core.security import hash_password
from app.models.aap_section import AAPSection
from app.models.course import Course
from app.models.detailed_syllabus import DetailedSyllabus
from app.models.review import (
    Cluster,
    ClusterMembership,
    ReviewComment,
    ReviewEvent,
    ReviewSubmission,
)
from app.models.user import User
from app.services.document_schemas import DOCUMENT_SECTIONS_MAP
from app.services.review_workflow_service import (
    build_immutable_document_snapshot,
    create_cluster_and_assign_member,
    push_notification,
    record_review_event,
)

DEMO_PASSWORD = "CourseCraftDemo@2026"
DEMO_DEPARTMENT = "Information Technology"

DEMO_CLUSTERS: List[Dict[str, str]] = [
    {"name": "Computer Networks", "department": DEMO_DEPARTMENT, "description": "Computer Networks, Protocols, Distributed Systems cluster"},
    {"name": "Cyber Security", "department": DEMO_DEPARTMENT, "description": "Information Security, Cryptography, Network Defense cluster"},
    {"name": "Data Visualisation", "department": DEMO_DEPARTMENT, "description": "Data Analytics, Visualisation, and Business Intelligence cluster"},
    {"name": "Database Systems", "department": DEMO_DEPARTMENT, "description": "Database Management Systems, Data Warehousing, NoSQL cluster"},
    {"name": "Machine Learning", "department": DEMO_DEPARTMENT, "description": "AI, Machine Learning, Deep Learning, and Pattern Recognition cluster"},
    {"name": "Natural Language Processing", "department": DEMO_DEPARTMENT, "description": "Natural Language Processing, Text Mining, and Computational Linguistics cluster"},
    {"name": "Operating Systems", "department": DEMO_DEPARTMENT, "description": "Operating Systems, System Programming, Virtualization cluster"},
    {"name": "Software Engineering", "department": DEMO_DEPARTMENT, "description": "Software Engineering, DevOps, Architecture, Testing cluster"},
]


def _upsert_demo_user(
    db: Session,
    *,
    email: str,
    full_name: str,
    roles: List[str],
    employee_id: str,
    department: str = DEMO_DEPARTMENT,
) -> User:
    u = db.query(User).filter(User.email == email).first()
    if not u:
        u = User(
            id=uuid.uuid4(),
            email=email,
            hashed_password=hash_password(DEMO_PASSWORD),
            full_name=full_name,
            employee_id=employee_id,
            department=department,
            program="B.Tech Information Technology",
            university_name="Vidyalankar Institute of Technology",
            roles=roles,
            is_demo=True,
            token_version=1,
        )
        db.add(u)
        db.flush()
    else:
        u.full_name = full_name
        u.roles = roles
        u.department = department
        u.is_demo = True
        db.add(u)
        db.flush()
    return u


def _ensure_pcit15t_syllabus_and_sections(db: Session, course: Course, owner: User) -> None:
    ds_existing = db.query(DetailedSyllabus).filter(DetailedSyllabus.course_id == course.id).first()
    if not ds_existing:
        modules = [
            {"module_no": 1, "title": "Foundations of Machine Learning", "topics": "Supervised vs Unsupervised learning, Hypothesis space, Inductive bias, Bias-Variance tradeoff", "hours": 5},
            {"module_no": 2, "title": "Linear Models and Regression", "topics": "Linear Regression, Ridge, Lasso, Logistic Regression, Gradient Descent", "hours": 5},
            {"module_no": 3, "title": "Classification and Tree Models", "topics": "Decision Trees, Entropy, Gini Index, Random Forests, Naive Bayes, KNN", "hours": 5},
            {"module_no": 4, "title": "Support Vector Machines & Kernel Methods", "topics": "Maximum margin classifiers, Soft margin SVM, RBF and Polynomial kernels", "hours": 5},
            {"module_no": 5, "title": "Unsupervised Learning & Dimensionality Reduction", "topics": "K-Means clustering, Hierarchical clustering, DBSCAN, PCA", "hours": 5},
            {"module_no": 6, "title": "Ensemble Learning and Model Evaluation", "topics": "Bagging, Boosting, AdaBoost, Gradient Boosting, ROC-AUC, Cross-Validation", "hours": 5},
        ]
        db.add(
            DetailedSyllabus(
                id=uuid.uuid4(),
                course_id=course.id,
                user_id=owner.id,
                title=f"{course.course_code} - {course.course_name}",
                course_code=course.course_code,
                version=1,
                status="Approved",
                content={
                    "modules": modules,
                    "course_objectives": [
                        "Understand core supervised and unsupervised machine learning paradigms.",
                        "Apply regression, classification, and clustering models to engineering datasets.",
                        "Evaluate and tune generalization performance using validation metrics.",
                    ],
                    "course_outcomes": [
                        "CO1: Formulate engineering problems as supervised or unsupervised ML tasks.",
                        "CO2: Implement and evaluate linear and tree-based models.",
                        "CO3: Apply SVM, PCA, and ensemble algorithms with cross-validation.",
                    ],
                },
            )
        )

    for doc_type, approved_flag in (("aap", True), ("detailed_syllabus", True), ("question_paper", True), ("audit", False), ("handbook", True)):
        existing = (
            db.query(AAPSection)
            .filter(AAPSection.course_id == course.id, AAPSection.document_type == doc_type)
            .count()
        )
        if existing == 0:
            for item in DOCUMENT_SECTIONS_MAP.get(doc_type, []):
                db.add(
                    AAPSection(
                        id=uuid.uuid4(),
                        course_id=course.id,
                        document_type=doc_type,
                        section_key=item["key"],
                        content={
                            "summary": f"{course.course_code} {course.course_name} — {item['title']}",
                            "course_code": course.course_code,
                            "total_hours": course.teaching_hours or 30,
                        },
                        status="approved" if approved_flag else "draft",
                        approved=approved_flag,
                        version=1,
                    )
                )
    db.flush()


def seed_demo_data(db: Session) -> Dict[str, Any]:
    """
    Idempotently seeds realistic VIT Information Technology demo clusters, faculty/mentor
    accounts, and clean demo courses (`is_demo=True`).
    """
    clusters_by_name: Dict[str, Cluster] = {}
    for spec in DEMO_CLUSTERS:
        cl = create_cluster_and_assign_member(
            db,
            cluster_name=spec["name"],
            department=spec["department"],
            description=spec["description"],
        )
        cl.is_demo = True
        db.add(cl)
        clusters_by_name[cl.name] = cl
    db.flush()

    meera = _upsert_demo_user(
        db,
        email="meera.iyer@vit.edu",
        full_name="Prof. Meera Iyer",
        roles=["faculty"],
        employee_id="VIT-IT-104",
    )
    anil = _upsert_demo_user(
        db,
        email="anil.deshpande@vit.edu",
        full_name="Dr. Anil Deshpande",
        roles=["faculty", "cluster_mentor"],
        employee_id="VIT-IT-201",
    )
    kavita = _upsert_demo_user(
        db,
        email="kavita.rao@vit.edu",
        full_name="Dr. Kavita Rao",
        roles=["cluster_mentor"],
        employee_id="VIT-IT-208",
    )

    # Assign faculty & mentor memberships cleanly across the 8 IT clusters
    for cname in clusters_by_name:
        create_cluster_and_assign_member(
            db, cluster_name=cname, department=DEMO_DEPARTMENT, user=meera, member_role="faculty"
        )
    for cname in ("Machine Learning", "Data Visualisation"):
        create_cluster_and_assign_member(
            db, cluster_name=cname, department=DEMO_DEPARTMENT, user=anil, member_role="mentor"
        )
    for cname in (
        "Natural Language Processing",
        "Cyber Security",
        "Computer Networks",
        "Operating Systems",
        "Database Systems",
        "Software Engineering",
    ):
        create_cluster_and_assign_member(
            db, cluster_name=cname, department=DEMO_DEPARTMENT, user=kavita, member_role="mentor"
        )

    # Keep Dr. Kavita Rao strictly mentor-only (explicit roles check)
    kavita.roles = ["cluster_mentor"]
    db.add(kavita)
    db.flush()

    # Demo course 1: PCIT15T - Machine Learning (clean name, no hash suffix)
    ml_cluster = clusters_by_name["Machine Learning"]
    pcit = (
        db.query(Course)
        .filter(Course.user_id == meera.id, Course.course_code == "PCIT15T", Course.is_demo.is_(True))
        .first()
    )
    if not pcit:
        pcit = Course(
            id=uuid.uuid4(),
            user_id=meera.id,
            course_name="Machine Learning",
            course_code="PCIT15T",
            semester="5",
            academic_year="2026-27",
            program="B.Tech Information Technology",
            department=DEMO_DEPARTMENT,
            cluster_id=ml_cluster.id,
            teaching_hours=30,
            credits=3,
            status="active",
            is_demo=True,
        )
        db.add(pcit)
        db.flush()
    _ensure_pcit15t_syllabus_and_sections(db, pcit, meera)

    # Demo course 2: PCIT18T - Data Visualisation
    dv_cluster = clusters_by_name["Data Visualisation"]
    pcit_dv = (
        db.query(Course)
        .filter(Course.user_id == meera.id, Course.course_code == "PCIT18T", Course.is_demo.is_(True))
        .first()
    )
    if not pcit_dv:
        pcit_dv = Course(
            id=uuid.uuid4(),
            user_id=meera.id,
            course_name="Data Visualisation",
            course_code="PCIT18T",
            semester="6",
            academic_year="2026-27",
            program="B.Tech Information Technology",
            department=DEMO_DEPARTMENT,
            cluster_id=dv_cluster.id,
            teaching_hours=30,
            credits=3,
            status="active",
            is_demo=True,
        )
        db.add(pcit_dv)
        db.flush()
    _ensure_pcit15t_syllabus_and_sections(db, pcit_dv, meera)

    # Idempotent sample submissions for Dr. Anil Deshpande (waiting / approved / changes_requested)
    now = datetime.now(timezone.utc)
    if (
        db.query(ReviewSubmission)
        .filter(ReviewSubmission.course_id == pcit.id, ReviewSubmission.document_type == "detailed_syllabus")
        .count()
        == 0
    ):
        snap_ds = build_immutable_document_snapshot(db, pcit, "detailed_syllabus")
        sub_ds = ReviewSubmission(
            id=uuid.uuid4(),
            course_id=pcit.id,
            document_type="detailed_syllabus",
            version_no=1,
            snapshot=snap_ds,
            cluster_id=ml_cluster.id,
            faculty_id=meera.id,
            mentor_id=anil.id,
            status="approved",
            rating=5,
            overall_feedback="Clear 30-hour module progression and well-aligned COs.",
            submitted_at=now - timedelta(days=4),
            decided_at=now - timedelta(days=2),
        )
        db.add(sub_ds)
        db.flush()
        record_review_event(db, submission_id=sub_ds.id, actor_id=meera.id, event="submitted", payload={"version_no": 1})
        record_review_event(db, submission_id=sub_ds.id, actor_id=anil.id, event="approved", payload={"rating": 5})

    if (
        db.query(ReviewSubmission)
        .filter(ReviewSubmission.course_id == pcit.id, ReviewSubmission.document_type == "aap")
        .count()
        == 0
    ):
        snap_aap = build_immutable_document_snapshot(db, pcit, "aap")
        sub_aap = ReviewSubmission(
            id=uuid.uuid4(),
            course_id=pcit.id,
            document_type="aap",
            version_no=1,
            snapshot=snap_aap,
            cluster_id=ml_cluster.id,
            faculty_id=meera.id,
            mentor_id=anil.id,
            status="changes_requested",
            rating=4,
            overall_feedback="Verify university benchmark dates in Section 4.",
            submitted_at=now - timedelta(days=3),
            decided_at=now - timedelta(days=1),
        )
        db.add(sub_aap)
        db.flush()
        db.add(
            ReviewComment(
                id=uuid.uuid4(),
                submission_id=sub_aap.id,
                section_key="learning_resources",
                author_id=anil.id,
                kind="improvement",
                text="Confirm textbook edition years against library holdings.",
                resolved=False,
            )
        )
        record_review_event(db, submission_id=sub_aap.id, actor_id=meera.id, event="submitted", payload={"version_no": 1})
        record_review_event(db, submission_id=sub_aap.id, actor_id=anil.id, event="changes_requested", payload={"rating": 4})

    if (
        db.query(ReviewSubmission)
        .filter(ReviewSubmission.course_id == pcit_dv.id, ReviewSubmission.document_type == "aap")
        .count()
        == 0
    ):
        snap_dv = build_immutable_document_snapshot(db, pcit_dv, "aap")
        sub_dv = ReviewSubmission(
            id=uuid.uuid4(),
            course_id=pcit_dv.id,
            document_type="aap",
            version_no=1,
            snapshot=snap_dv,
            cluster_id=dv_cluster.id,
            faculty_id=meera.id,
            mentor_id=anil.id,
            status="submitted",
            submitted_at=now - timedelta(days=6),
        )
        db.add(sub_dv)
        db.flush()
        record_review_event(db, submission_id=sub_dv.id, actor_id=meera.id, event="submitted", payload={"version_no": 1})
        push_notification(
            db,
            user_id=anil.id,
            title="New AAP review assigned (PCIT18T)",
            description="Prof. Meera Iyer submitted Data Visualisation AAP v1.",
            variant="info",
            submission_id=sub_dv.id,
            link=f"/mentor/review/{sub_dv.id}",
        )

    db.commit()
    return {
        "clusters": len(clusters_by_name),
        "users": 3,
        "courses": 2,
        "credentials": {
            "faculty": "meera.iyer@vit.edu",
            "mentor_dual": "anil.deshpande@vit.edu",
            "mentor_only": "kavita.rao@vit.edu",
            "password": DEMO_PASSWORD,
        },
    }


def remove_demo_data(db: Session) -> Dict[str, int]:
    """Removes all `is_demo=True` seed records and their child rows in one transaction."""
    demo_users = [r[0] for r in db.query(User.id).filter(User.is_demo.is_(True)).all()]
    demo_courses = [r[0] for r in db.query(Course.id).filter(Course.is_demo.is_(True)).all()]
    demo_clusters = [r[0] for r in db.query(Cluster.id).filter(Cluster.is_demo.is_(True)).all()]

    if not demo_users and not demo_courses and not demo_clusters:
        return {"users": 0, "courses": 0, "clusters": 0, "submissions": 0}

    bind = db.get_bind()
    r_notifs = db.execute(
        sa.text(
            "DELETE FROM notifications WHERE user_id = ANY(:uids) OR submission_id IN "
            "(SELECT id FROM review_submissions WHERE cluster_id = ANY(:cids) OR course_id = ANY(:crids) "
            "OR faculty_id = ANY(:uids) OR mentor_id = ANY(:uids))"
        ),
        {"uids": demo_users, "cids": demo_clusters, "crids": demo_courses},
    ).rowcount
    db.execute(
        sa.text(
            "DELETE FROM review_comments WHERE author_id = ANY(:uids) OR submission_id IN "
            "(SELECT id FROM review_submissions WHERE cluster_id = ANY(:cids) OR course_id = ANY(:crids) "
            "OR faculty_id = ANY(:uids) OR mentor_id = ANY(:uids))"
        ),
        {"uids": demo_users, "cids": demo_clusters, "crids": demo_courses},
    )
    db.execute(
        sa.text(
            "DELETE FROM review_events WHERE actor_id = ANY(:uids) OR submission_id IN "
            "(SELECT id FROM review_submissions WHERE cluster_id = ANY(:cids) OR course_id = ANY(:crids) "
            "OR faculty_id = ANY(:uids) OR mentor_id = ANY(:uids))"
        ),
        {"uids": demo_users, "cids": demo_clusters, "crids": demo_courses},
    )
    r_subs = db.execute(
        sa.text(
            "DELETE FROM review_submissions WHERE cluster_id = ANY(:cids) OR course_id = ANY(:crids) "
            "OR faculty_id = ANY(:uids) OR mentor_id = ANY(:uids)"
        ),
        {"uids": demo_users, "cids": demo_clusters, "crids": demo_courses},
    ).rowcount
    db.execute(
        sa.text("DELETE FROM cluster_memberships WHERE cluster_id = ANY(:cids) OR user_id = ANY(:uids)"),
        {"uids": demo_users, "cids": demo_clusters},
    )
    if demo_courses:
        db.execute(
            sa.text("UPDATE courses SET cluster_id = NULL WHERE cluster_id = ANY(:cids) AND NOT (id = ANY(:crids))"),
            {"cids": demo_clusters, "crids": demo_courses},
        )
        db.execute(
            sa.text(
                "DELETE FROM section_versions WHERE section_id IN (SELECT id FROM aap_sections WHERE course_id = ANY(:crids))"
            ),
            {"crids": demo_courses},
        )
        db.execute(sa.text("DELETE FROM aap_sections WHERE course_id = ANY(:crids)"), {"crids": demo_courses})
        db.execute(sa.text("DELETE FROM detailed_syllabi WHERE course_id = ANY(:crids)"), {"crids": demo_courses})
        db.execute(sa.text("DELETE FROM question_papers WHERE course_id = ANY(:crids)"), {"crids": demo_courses})
        db.execute(sa.text("DELETE FROM question_paper_workflow_drafts WHERE course_id = ANY(:crids)"), {"crids": demo_courses})
        db.execute(sa.text("DELETE FROM generation_jobs WHERE course_id = ANY(:crids)"), {"crids": demo_courses})
        db.execute(sa.text("DELETE FROM reference_materials WHERE course_id = ANY(:crids)"), {"crids": demo_courses})
        db.execute(sa.text("DELETE FROM document_chunks WHERE course_id = ANY(:crids)"), {"crids": demo_courses})
    if demo_users:
        db.execute(sa.text("DELETE FROM activity_events WHERE user_id = ANY(:uids)"), {"uids": demo_users})
    r_courses = db.execute(sa.text("DELETE FROM courses WHERE id = ANY(:crids)"), {"crids": demo_courses}).rowcount if demo_courses else 0
    r_clusters = db.execute(sa.text("DELETE FROM clusters WHERE id = ANY(:cids)"), {"cids": demo_clusters}).rowcount if demo_clusters else 0
    r_users = db.execute(sa.text("DELETE FROM users WHERE id = ANY(:uids)"), {"uids": demo_users}).rowcount if demo_users else 0
    db.commit()
    return {
        "users": r_users,
        "courses": r_courses,
        "clusters": r_clusters,
        "submissions": r_subs,
        "notifications": r_notifs,
    }


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Manage CourseCraft demo seed records (is_demo=True).")
    parser.add_argument("action", choices=["seed", "remove"], help="Seed or remove demo records.")
    args = parser.parse_args(argv)
    db = SessionLocal()
    try:
        if args.action == "seed":
            res = seed_demo_data(db)
            print("DEMO SEED APPLIED:", res)
        else:
            res = remove_demo_data(db)
            print("DEMO SEED REMOVED:", res)
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
