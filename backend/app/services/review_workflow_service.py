"""
Cluster Mentor Review Workflow Domain Service (Phase A & Phase B backend core).

Handles:
- Explicit document-type mapping (including Lecturer Guide -> Course Handbook and Lecturer Notes note)
- Separate three-state lifecycle computation: ai_generated | faculty_approved | mentor_approved
- Role and cluster-membership access control guards (403/404 for unauthorized actors)
- Immutable frozen JSON snapshot capture at submit/resubmit time + inter-version section diffing
- Cluster creation, member assignment, and default cluster seeding (ML, Data Visualisation, NLP)
"""

from __future__ import annotations

import copy
import json
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.paths import STRUCTURE_CACHE_DIR
from app.models.aap_section import AAPSection
from app.models.course import Course
from app.models.detailed_syllabus import DetailedSyllabus
from app.models.question_paper import QuestionPaper
from app.models.review import (
    Cluster,
    ClusterMembership,
    ClusterSubject,
    Notification,
    ReviewComment,
    ReviewEvent,
    ReviewSubmission,
)
from app.models.user import User
from app.services.document_schemas import DOCUMENT_DISPLAY_NAMES, DOCUMENT_SECTIONS_MAP
from app.services.programme_structure_scanner import clean_course_code, strip_tp_suffix

# Canonical document type mapping between review workflow names and existing CourseCraft generators/schemas.
# Notably:
#   - "lecturer_guide" maps directly to "handbook" (Course Handbook / Lecturer Guide in handbook_generator.py)
#   - "question_paper_audit" maps directly to "audit" (Question Paper Audit in audit_generator.py)
#   - "lecturer_notes" has NO standalone document generator in CourseCraft (module lecture notes live inside
#     handbook.module_topic_blocks); we document this gap cleanly rather than inventing a new generator.
REVIEW_DOCUMENT_MAP: Dict[str, Dict[str, Any]] = {
    "aap": {
        "canonical_type": "aap",
        "internal_type": "aap",
        "label": "Academic Activity Plan (AAP)",
        "has_equivalent": True,
        "notes": "Maps directly to aap (templates/AAP template.docx via aap_generator.py).",
    },
    "detailed_syllabus": {
        "canonical_type": "detailed_syllabus",
        "internal_type": "detailed_syllabus",
        "label": "Detailed Syllabus",
        "has_equivalent": True,
        "notes": "Maps directly to detailed_syllabus (detailed_syllabus_studio_docx.py / detailed_syllabus_generator.py).",
    },
    "question_paper": {
        "canonical_type": "question_paper",
        "internal_type": "question_paper",
        "label": "Question Paper",
        "has_equivalent": True,
        "notes": "Maps directly to question_paper (question_paper_generator.py).",
    },
    "question_paper_audit": {
        "canonical_type": "question_paper_audit",
        "internal_type": "audit",
        "label": "Question Paper Audit",
        "has_equivalent": True,
        "notes": "Maps to audit (audit_generator.py).",
    },
    "audit": {
        "canonical_type": "question_paper_audit",
        "internal_type": "audit",
        "label": "Question Paper Audit",
        "has_equivalent": True,
        "notes": "Alias of question_paper_audit -> audit (audit_generator.py).",
    },
    "lecturer_guide": {
        "canonical_type": "lecturer_guide",
        "internal_type": "handbook",
        "label": "Lecturer Guide (Course Handbook)",
        "has_equivalent": True,
        "notes": "Maps to handbook (Course Handbook / Lecturer Guide via handbook_generator.py).",
    },
    "handbook": {
        "canonical_type": "lecturer_guide",
        "internal_type": "handbook",
        "label": "Lecturer Guide (Course Handbook)",
        "has_equivalent": True,
        "notes": "Alias of lecturer_guide -> handbook (handbook_generator.py).",
    },
    "lecturer_notes": {
        "canonical_type": "lecturer_notes",
        "internal_type": None,
        "label": "Lecturer Notes",
        "has_equivalent": False,
        "notes": "No standalone Lecturer Notes generator exists in CourseCraft (module lecture notes are subsections of handbook).",
    },
}

IT_DEPARTMENT = "Information Technology"

DEFAULT_CLUSTERS: List[Dict[str, str]] = [
    {
        "name": "Artificial Intelligence & Machine Learning",
        "department": IT_DEPARTMENT,
        "description": "AI, Machine Learning, Deep Learning, NLP, Graphical Models, and Recommendation Systems",
    },
    {
        "name": "Data Science & Analytics",
        "department": IT_DEPARTMENT,
        "description": "Data Warehousing, Mining, Big Data, Feature Engineering, and Visualisation",
    },
    {
        "name": "Systems, Networks & Cloud",
        "department": IT_DEPARTMENT,
        "description": "Operating Systems, Computer Networks, Distributed & Cloud Computing, Mobile Systems",
    },
    {
        "name": "Cyber Security",
        "department": IT_DEPARTMENT,
        "description": "Network & System Security, Ethical Hacking, Digital Forensics, Malware & Web Security",
    },
    {
        "name": "IoT & Embedded Systems",
        "department": IT_DEPARTMENT,
        "description": "Microprocessors, Modern Sensors, Embedded Systems, Edge & Industrial IoT",
    },
    {
        "name": "Software Engineering & Development",
        "department": IT_DEPARTMENT,
        "description": "Data Structures, Programming, Java, Software Engineering, Testing & DevOps",
    },
    {
        "name": "Databases",
        "department": IT_DEPARTMENT,
        "description": "Database Management Systems and Advanced Databases",
    },
    {
        "name": "Computing Foundations",
        "department": IT_DEPARTMENT,
        "description": "Computer Graphics, Automata Theory, Computer Organization, Mathematics & Basic Sciences",
    },
    {
        "name": "Communication & Humanities",
        "department": IT_DEPARTMENT,
        "description": "Ability Enhancement, Humanities, Design Thinking, IKS, Value Education & Liberal Learning",
    },
]

LEGACY_IT_CLUSTER_RENAMES: Dict[str, str] = {
    "machine learning": "Artificial Intelligence & Machine Learning",
    "natural language processing": "Artificial Intelligence & Machine Learning",
    "data visualisation": "Data Science & Analytics",
    "computer networks": "Systems, Networks & Cloud",
    "operating systems": "Systems, Networks & Cloud",
    "database systems": "Databases",
    "software engineering": "Software Engineering & Development",
}

EXACT_PREFIX_CLUSTER_MAP: Dict[str, str] = {
    # Artificial Intelligence & Machine Learning
    "PCIT15": "Artificial Intelligence & Machine Learning",
    "PEIT21": "Artificial Intelligence & Machine Learning",
    "PEIT37": "Artificial Intelligence & Machine Learning",
    "PEIT29": "Artificial Intelligence & Machine Learning",
    "PEIT41": "Artificial Intelligence & Machine Learning",
    "PEIT25": "Artificial Intelligence & Machine Learning",
    "PEIT38": "Artificial Intelligence & Machine Learning",
    "PEIT42": "Artificial Intelligence & Machine Learning",
    # Data Science & Analytics
    "PCIT10": "Data Science & Analytics",
    "PEIT34": "Data Science & Analytics",
    "PEIT26": "Data Science & Analytics",
    "PEIT33": "Data Science & Analytics",
    # Systems, Networks & Cloud
    "PCIT05": "Systems, Networks & Cloud",
    "PCIT06": "Systems, Networks & Cloud",
    "PCIT53": "Systems, Networks & Cloud",
    "PCIT13": "Systems, Networks & Cloud",
    "PCIT30": "Systems, Networks & Cloud",
    # Cyber Security
    "PEIT24": "Cyber Security",
    "PEIT28": "Cyber Security",
    "PEIT32": "Cyber Security",
    "PEIT40": "Cyber Security",
    "PEIT44": "Cyber Security",
    "PEIT36": "Cyber Security",
    "PEIT39": "Cyber Security",
    # IoT & Embedded Systems
    "PEIT23": "IoT & Embedded Systems",
    "PEIT27": "IoT & Embedded Systems",
    "PEIT35": "IoT & Embedded Systems",
    "PEIT43": "IoT & Embedded Systems",
    "PEIT31": "IoT & Embedded Systems",
    "PCIT17": "IoT & Embedded Systems",
    # Software Engineering & Development
    "PCIT12": "Software Engineering & Development",
    "PCIT14": "Software Engineering & Development",
    "PCIT16": "Software Engineering & Development",
    "PCIT02": "Software Engineering & Development",
    "PCIT01": "Software Engineering & Development",
    # Databases
    "PCIT07": "Databases",
    "PEIT22": "Databases",
    # Computing Foundations
    "PCIT03": "Computing Foundations",
    "PCIT09": "Computing Foundations",
    "ESC08": "Computing Foundations",
}

FAMILY_PREFIX_CLUSTER_RULES: List[Tuple[Tuple[str, ...], str]] = [
    (("VSEC",), "Software Engineering & Development"),
    (("BSC",), "Computing Foundations"),
    (("AEC", "EEMC", "IKS", "VEC", "CEP", "CC"), "Communication & Humanities"),
]

INFT_SUBJECT_TITLES_FALLBACK: Dict[str, str] = {
    "PCIT15": "Machine Learning",
    "PEIT21": "Artificial Intelligence",
    "PEIT37": "Deep Learning",
    "PEIT29": "Probabilistic Graphical Model",
    "PEIT41": "Natural Language Processing",
    "PEIT25": "Soft Computing",
    "PEIT38": "Recommendation System",
    "PEIT42": "Text, Web & Social Media Analytics",
    "PCIT10": "Data Warehousing & Mining",
    "PEIT34": "Big Data Analytics",
    "PEIT26": "Data & Feature Engineering",
    "PEIT33": "Data Analytics & Visualization",
    "PCIT05": "Operating Systems",
    "PCIT06": "Computer Networks",
    "PCIT53": "Distributed Computing",
    "PCIT13": "Cloud Computing",
    "PCIT30": "Mobile Communication & Computing",
    "PEIT24": "Computer & Network Security",
    "PEIT28": "System Security & Ethical Hacking",
    "PEIT32": "Digital Forensic",
    "PEIT40": "Malware Analysis",
    "PEIT44": "Web Application Security",
    "PEIT36": "Mobile and Wireless Security",
    "PEIT39": "IoT Security & Trust",
    "PEIT23": "Modern Sensors for IoT",
    "PEIT27": "Principles of IoT",
    "PEIT35": "IoT Network & Protocols & Edge Computing",
    "PEIT43": "Industrial IoT",
    "PEIT31": "Embedded System Design with Tiny OS",
    "PCIT17": "Microprocessor",
    "PCIT12": "Software Engineering with WDL",
    "PCIT14": "Software Testing & Quality Assurance",
    "PCIT16": "DevOps Lab",
    "PCIT02": "Advanced Java",
    "PCIT01": "Data Structure & Analysis",
    "VSEC01": "Structured Programming",
    "VSEC02": "Object-Oriented Programming",
    "VSEC03": "Python Programming",
    "PCIT07": "Database Management Systems",
    "PEIT22": "Advanced Database System",
    "PCIT03": "Computer Graphics",
    "PCIT09": "Automata Theory",
    "ESC08": "Computer Organization and Architecture",
    "BSC01": "Engineering Mathematics-I",
    "BSC02": "Engineering Mathematics-II",
    "BSC03": "Engineering Mathematics-II",
    "BSC05": "Engineering Mathematics-III",
    "BSC07": "Engineering Mathematics-IV",
    "BSC09": "Physics",
    "AEC01": "Effective Communication",
    "AEC02": "Technical and Business Writing",
    "AEC03": "Presentation Skills",
    "AEC04": "Voice Culture for Professional Speaking",
    "EEMC01": "Design Thinking",
    "EEMC02": "Principles of Economics and Management",
    "EEMC03": "Engineering Economics",
    "IKS01": "Indian Traditional Knowledge System",
    "IKS02": "Indian Constitution",
    "IKS03": "Exploring Indian Art",
    "VEC01": "Professional Skills",
    "VEC02": "E-waste and Environmental Management",
    "VEC03": "Universal Human Values",
    "VEC04": "Responsibility towards sustainable environment",
    "VEC05": "Four Pillars of Democratic Nation",
    "CEP01": "Social Service Internship/ Project",
    "CC01": "Various Dance Forms",
    "CC02": "Corporate and Social Etiquettes",
    "CC03": "Global Citizenship Education",
    "CC04": "Wellness – Body, Mind & Spirit",
    "CC05": "IQ vs EQ",
    "CC06": "Nutrition and Physical Wellness",
    "CC07": "Facets of Astronomy",
    "CC08": "Railways - Wonders of Infrastructure",
    "CC09": "Financial Literacy for Engineers",
    "CC10": "Mastering Advanced Excel",
    "CC11": "Personal Grooming Essentials",
    "CC12": "Various Music Forms",
}


def normalize_subject_prefix(course_code: Optional[str]) -> str:
    """Normalizes a course code by stripping whitespace/markers and trailing T/P suffix."""
    cleaned = clean_course_code(course_code)
    if not cleaned:
        return ""
    return strip_tp_suffix(cleaned)


def map_code_prefix_to_cluster_name(course_code: Optional[str]) -> Optional[str]:
    """Maps a course code (ignoring T/P suffix) deterministically to its INFT cluster name or None."""
    prefix = normalize_subject_prefix(course_code)
    if not prefix:
        return None
    if prefix in EXACT_PREFIX_CLUSTER_MAP:
        return EXACT_PREFIX_CLUSTER_MAP[prefix]
    for prefixes, cluster_name in FAMILY_PREFIX_CLUSTER_RULES:
        if any(prefix.startswith(p) for p in prefixes):
            return cluster_name
    return None


def load_inft_programme_structure_subjects() -> Dict[str, Dict[str, Any]]:
    """
    Loads INFT subject prefixes + titles from cached programme_structure_scanner JSON(s)
    combined with canonical fallbacks so every mapped INFT subject has a clean title.
    """
    subjects: Dict[str, Dict[str, Any]] = {}
    cache_dir = Path(STRUCTURE_CACHE_DIR)
    if cache_dir.exists():
        for cache_file in sorted(cache_dir.glob("*.json")):
            try:
                data = json.loads(cache_file.read_text(encoding="utf-8"))
            except Exception:
                continue
            courses = data.get("courses")
            items = list(courses.values()) if isinstance(courses, dict) else (list(courses) if isinstance(courses, list) else [])
            if not any(
                "IT" in str((it.get("code") or it.get("course_code") or "")).upper()
                for it in items if isinstance(it, dict)
            ):
                continue
            for it in items:
                if not isinstance(it, dict):
                    continue
                raw_code = str(it.get("code") or it.get("course_code") or "").strip()
                prefix = normalize_subject_prefix(raw_code)
                if not prefix:
                    continue
                title = str(it.get("title") or it.get("course_name") or "").strip()
                is_lab = clean_course_code(raw_code).endswith("P")
                # Prefer theory course title over "X Lab" when both T and P entries appear
                if prefix not in subjects or (not is_lab and subjects[prefix].get("_is_lab")):
                    clean_title = title[:-4].strip() if (is_lab and title.lower().endswith(" lab")) else title
                    subjects[prefix] = {
                        "subject_prefix": prefix,
                        "subject_title": clean_title or title,
                        "vertical": str(it.get("vertical") or ""),
                        "_is_lab": is_lab,
                    }

    for prefix, title in INFT_SUBJECT_TITLES_FALLBACK.items():
        if prefix not in subjects:
            subjects[prefix] = {
                "subject_prefix": prefix,
                "subject_title": title,
                "vertical": "",
                "_is_lab": False,
            }
    return subjects


def get_inft_subject_mapping_report() -> Dict[str, Any]:
    """Returns full INFT subject -> cluster mapping report plus any unassigned INFT codes."""
    catalogue = load_inft_programme_structure_subjects()
    by_cluster: Dict[str, List[Dict[str, str]]] = {c["name"]: [] for c in DEFAULT_CLUSTERS}
    unassigned: List[Dict[str, str]] = []
    for prefix in sorted(catalogue.keys()):
        entry = catalogue[prefix]
        cname = map_code_prefix_to_cluster_name(prefix)
        row = {"subject_prefix": prefix, "subject_title": entry.get("subject_title") or ""}
        if cname and cname in by_cluster:
            by_cluster[cname].append(row)
        else:
            unassigned.append(row)
    return {"by_cluster": by_cluster, "unassigned": unassigned}


def normalize_department(department: Optional[str]) -> str:
    """Normalizes common VIT department abbreviations (e.g. INFT / IT <-> Information Technology)."""
    raw = str(department or "").strip()
    low = raw.lower()
    if low in {"it", "inft", "information technology", "info tech", "infotech", "i.t.", "dept of it", "department of information technology"}:
        return "Information Technology"
    if low in {"cs", "ce", "comps", "cmpn", "computer", "computer engineering", "computer science"}:
        return "Computer Engineering"
    if low in {"extc", "et", "electronics", "electronics and telecommunication"}:
        return "Electronics & Telecommunication"
    if low in {"ec", "etrx", "electronics engineering"}:
        return "Electronics Engineering"
    if low in {"biomed", "bm", "biomedical", "biomedical engineering"}:
        return "Biomedical Engineering"
    return raw


def normalize_review_document_type(raw_doc_type: str) -> Dict[str, Any]:
    key = str(raw_doc_type or "").strip().lower()
    entry = REVIEW_DOCUMENT_MAP.get(key)
    if not entry:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported document_type '{raw_doc_type}'. Expected one of {sorted(REVIEW_DOCUMENT_MAP.keys())}.",
        )
    return entry


RUBRIC_CRITERIA: Tuple[str, ...] = (
    "syllabus_coverage",
    "co_po_pso_mapping",
    "assessment_alignment",
    "resource_quality",
    "presentation",
)


def compute_rubric_rating(
    rubric_scores: Optional[Dict[str, Any]],
    explicit_rating: Optional[int] = None,
) -> Tuple[Optional[Dict[str, int]], Optional[int]]:
    """
    Validates 5-criterion rubric scores (1..5 each) and computes rounded average -> rating
    unless mentor explicitly supplied an edited rating override (also 1..5).
    """
    if rubric_scores is None:
        return None, explicit_rating
    cleaned: Dict[str, int] = {}
    for k in RUBRIC_CRITERIA:
        if k in rubric_scores and rubric_scores[k] is not None:
            val = int(rubric_scores[k])
            if val < 1 or val > 5:
                raise HTTPException(status_code=422, detail=f"Rubric criterion '{k}' must be between 1 and 5")
            cleaned[k] = val
    if not cleaned:
        return None, explicit_rating
    if explicit_rating is not None:
        return cleaned, explicit_rating
    avg_rounded = max(1, min(5, int(round(sum(cleaned.values()) / len(cleaned)))))
    return cleaned, avg_rounded


def get_user_roles(db: Session, user: User) -> List[str]:
    """Combines explicit `user.roles` column with live ClusterMembership roles without forcing faculty on mentor-only users."""
    raw = list(user.roles) if isinstance(getattr(user, "roles", None), list) and user.roles else []
    roles: List[str] = [str(r) for r in raw if r]
    if not roles:
        roles = ["faculty"]

    mems = db.query(ClusterMembership.role).filter(ClusterMembership.user_id == user.id).all()
    mem_roles = {m[0] for m in mems}
    if "mentor" in mem_roles and "cluster_mentor" not in roles:
        roles.append("cluster_mentor")
    if "faculty" in mem_roles and "faculty" not in roles:
        roles.insert(0, "faculty")
    return list(dict.fromkeys(roles))


def sync_user_role_flag(db: Session, user: User, role_name: str) -> None:
    roles = list(user.roles) if isinstance(user.roles, list) else ["faculty"]
    mapped = "cluster_mentor" if role_name in ("mentor", "cluster_mentor") else role_name
    if mapped not in roles:
        roles.append(mapped)
        user.roles = roles
        db.add(user)


def create_cluster_and_assign_member(
    db: Session,
    *,
    cluster_name: str,
    department: Optional[str] = None,
    description: Optional[str] = None,
    user: Optional[User] = None,
    member_role: Optional[str] = None,
) -> Cluster:
    """Idempotently creates/loads a Cluster and optionally assigns `user` as 'faculty' or 'mentor'."""
    cluster = (
        db.query(Cluster)
        .filter(Cluster.name == cluster_name, Cluster.department == department)
        .first()
    )
    if not cluster:
        cluster = Cluster(
            id=uuid.uuid4(),
            name=cluster_name,
            department=department,
            description=description,
        )
        db.add(cluster)
        db.flush()

    if user is not None and member_role:
        norm_role = "mentor" if member_role in ("mentor", "cluster_mentor") else "faculty"
        existing_mem = (
            db.query(ClusterMembership)
            .filter(
                ClusterMembership.user_id == user.id,
                ClusterMembership.cluster_id == cluster.id,
                ClusterMembership.role == norm_role,
            )
            .first()
        )
        if not existing_mem:
            db.add(ClusterMembership(
                id=uuid.uuid4(),
                user_id=user.id,
                cluster_id=cluster.id,
                role=norm_role,
            ))
        sync_user_role_flag(db, user, norm_role)
        db.flush()
    return cluster


def _merge_cluster_into(db: Session, src: Cluster, dst: Cluster) -> None:
    """Moves all memberships, courses, review submissions, and subjects from `src` into `dst`, then deletes `src`."""
    if src.id == dst.id:
        return
    src_mems = db.query(ClusterMembership).filter(ClusterMembership.cluster_id == src.id).all()
    for mem in src_mems:
        exists = (
            db.query(ClusterMembership)
            .filter(
                ClusterMembership.user_id == mem.user_id,
                ClusterMembership.cluster_id == dst.id,
                ClusterMembership.role == mem.role,
            )
            .first()
        )
        if not exists:
            mem.cluster_id = dst.id
            db.add(mem)
        else:
            db.delete(mem)
    db.flush()

    db.query(Course).filter(Course.cluster_id == src.id).update({"cluster_id": dst.id}, synchronize_session=False)
    db.query(ReviewSubmission).filter(ReviewSubmission.cluster_id == src.id).update({"cluster_id": dst.id}, synchronize_session=False)
    db.query(ClusterSubject).filter(ClusterSubject.cluster_id == src.id).update({"cluster_id": dst.id}, synchronize_session=False)
    db.flush()
    db.delete(src)
    db.flush()


def migrate_legacy_it_clusters(db: Session) -> bool:
    """
    Renames legacy 'Machine Learning' -> 'Artificial Intelligence & Machine Learning' (preserving
    memberships & history) and consolidates older single-subject IT demo clusters cleanly.
    Returns True if any cluster rows changed.
    """
    all_clusters = db.query(Cluster).all()
    it_clusters = [c for c in all_clusters if normalize_department(c.department) == IT_DEPARTMENT or not (c.department or "").strip()]
    if not it_clusters:
        return False

    changed = False
    by_low: Dict[str, Cluster] = {(c.name or "").strip().lower(): c for c in it_clusters}

    # Step 1: Rename/merge Machine Learning -> Artificial Intelligence & Machine Learning first
    # so existing ML cluster UUID + history stays as the canonical AI & ML cluster.
    legacy_ml = by_low.get("machine learning")
    aiml_target_name = "Artificial Intelligence & Machine Learning"
    aiml_cluster = by_low.get(aiml_target_name.lower())
    if legacy_ml:
        if not aiml_cluster:
            legacy_ml.name = aiml_target_name
            legacy_ml.department = IT_DEPARTMENT
            legacy_ml.description = next(d["description"] for d in DEFAULT_CLUSTERS if d["name"] == aiml_target_name)
            db.add(legacy_ml)
            db.flush()
            by_low[aiml_target_name.lower()] = legacy_ml
            changed = True
        else:
            _merge_cluster_into(db, legacy_ml, aiml_cluster)
            changed = True
        by_low.pop("machine learning", None)

    # Step 2: Consolidate remaining legacy IT clusters into the 9 canonical subject-area clusters
    for legacy_low, canonical_name in LEGACY_IT_CLUSTER_RENAMES.items():
        if legacy_low == "machine learning":
            continue
        legacy_row = by_low.get(legacy_low)
        if not legacy_row:
            continue
        dst_row = by_low.get(canonical_name.lower())
        if not dst_row:
            spec_desc = next((d["description"] for d in DEFAULT_CLUSTERS if d["name"] == canonical_name), legacy_row.description)
            legacy_row.name = canonical_name
            legacy_row.department = IT_DEPARTMENT
            legacy_row.description = spec_desc
            db.add(legacy_row)
            db.flush()
            by_low[canonical_name.lower()] = legacy_row
            by_low.pop(legacy_low, None)
            changed = True
        elif dst_row.id != legacy_row.id:
            _merge_cluster_into(db, legacy_row, dst_row)
            by_low.pop(legacy_low, None)
            changed = True
    return changed


def seed_default_clusters(db: Session, *, is_demo: bool = False) -> List[Cluster]:
    """
    Migrates legacy cluster names (e.g. Machine Learning -> Artificial Intelligence & Machine Learning),
    seeds the 9 IT subject-area clusters alphabetically, and seeds default ClusterSubject mappings
    from the INFT programme structure index without overwriting existing manual moves.
    """
    migrate_legacy_it_clusters(db)

    created_by_name: Dict[str, Cluster] = {}
    for item in DEFAULT_CLUSTERS:
        c = create_cluster_and_assign_member(
            db,
            cluster_name=item["name"],
            department=item["department"],
            description=item["description"],
        )
        if is_demo and not getattr(c, "is_demo", False):
            c.is_demo = True
            db.add(c)
        created_by_name[c.name] = c
    db.flush()

    # Seed INFT subject prefixes without overwriting faculty/mentor-customised moves
    existing_prefixes = {
        row.subject_prefix
        for row in db.query(ClusterSubject).filter(ClusterSubject.department == IT_DEPARTMENT).all()
    }
    inft_subjects = load_inft_programme_structure_subjects()
    for prefix, info in sorted(inft_subjects.items()):
        if prefix in existing_prefixes:
            continue
        cluster_name = map_code_prefix_to_cluster_name(prefix)
        if not cluster_name:
            continue
        target_cluster = created_by_name.get(cluster_name)
        if not target_cluster:
            continue
        db.add(
            ClusterSubject(
                id=uuid.uuid4(),
                department=IT_DEPARTMENT,
                subject_prefix=prefix,
                subject_title=info.get("subject_title") or prefix,
                cluster_id=target_cluster.id,
            )
        )
        existing_prefixes.add(prefix)

    db.commit()
    return sorted(created_by_name.values(), key=lambda x: x.name.lower())


def resolve_cluster_for_course(
    db: Session,
    *,
    course_code: Optional[str],
    course_name: Optional[str] = None,
    department: Optional[str] = IT_DEPARTMENT,
) -> Tuple[Optional[Cluster], str, bool]:
    """
    Resolves a course code (ignoring T/P suffix) to ONE primary Cluster for its department.
    Returns (cluster_or_none, subject_prefix, is_unassigned).
    Unknown codes return (None, subject_prefix, True) -> 'Unassigned'.
    """
    norm_dept = normalize_department(department) or IT_DEPARTMENT
    prefix = normalize_subject_prefix(course_code)
    if prefix:
        mapped = (
            db.query(ClusterSubject)
            .filter(ClusterSubject.department == norm_dept, ClusterSubject.subject_prefix == prefix)
            .first()
        )
        if mapped:
            cl = db.get(Cluster, mapped.cluster_id)
            if cl:
                return cl, prefix, False

        rule_name = map_code_prefix_to_cluster_name(prefix)
        if rule_name:
            cl = (
                db.query(Cluster)
                .filter(Cluster.name == rule_name, Cluster.department == norm_dept)
                .first()
            )
            if cl:
                return cl, prefix, False

    return None, prefix, True


def move_subject_to_cluster(
    db: Session,
    *,
    subject_prefix: str,
    target_cluster_id: uuid.UUID,
    subject_title: Optional[str] = None,
    department: Optional[str] = None,
) -> ClusterSubject:
    """Moves `subject_prefix` to ONE primary `target_cluster_id` and syncs matching courses."""
    target = db.get(Cluster, target_cluster_id)
    if not target:
        raise HTTPException(status_code=404, detail="Target cluster not found")
    norm_dept = normalize_department(department or target.department) or IT_DEPARTMENT
    prefix = normalize_subject_prefix(subject_prefix)
    if not prefix:
        raise HTTPException(status_code=400, detail="Valid subject code/prefix is required")

    row = (
        db.query(ClusterSubject)
        .filter(ClusterSubject.department == norm_dept, ClusterSubject.subject_prefix == prefix)
        .first()
    )
    if row:
        row.cluster_id = target.id
        if subject_title and subject_title.strip():
            row.subject_title = subject_title.strip()
        db.add(row)
    else:
        fallback_title = INFT_SUBJECT_TITLES_FALLBACK.get(prefix, prefix)
        row = ClusterSubject(
            id=uuid.uuid4(),
            department=norm_dept,
            subject_prefix=prefix,
            subject_title=(subject_title or "").strip() or fallback_title,
            cluster_id=target.id,
        )
        db.add(row)

    # Sync Courses in this department whose code (ignoring T/P) matches this prefix
    all_courses = db.query(Course).all()
    for c in all_courses:
        c_dept = normalize_department(c.department) or IT_DEPARTMENT
        if c_dept == norm_dept and normalize_subject_prefix(c.course_code) == prefix:
            c.cluster_id = target.id
            db.add(c)

    db.flush()
    return row


def assert_can_manage_clusters(db: Session, user: User) -> List[str]:
    """Enforces that only Cluster Mentors or Admins may create/edit clusters, memberships, or subject mappings."""
    roles = get_user_roles(db, user)
    if any(r in ("admin", "cluster_mentor") for r in roles):
        return roles
    has_mentor_mem = (
        db.query(ClusterMembership.id)
        .filter(ClusterMembership.user_id == user.id, ClusterMembership.role == "mentor")
        .first()
        is not None
    )
    if has_mentor_mem:
        return roles
    raise HTTPException(status_code=403, detail="Only Cluster Mentors or Admins can manage clusters and subject mappings")


def assert_user_is_cluster_member(
    db: Session,
    *,
    user: User,
    cluster_id: uuid.UUID,
    role: str,
) -> ClusterMembership:
    norm_role = "mentor" if role in ("mentor", "cluster_mentor") else "faculty"
    mem = (
        db.query(ClusterMembership)
        .filter(
            ClusterMembership.user_id == user.id,
            ClusterMembership.cluster_id == cluster_id,
            ClusterMembership.role == norm_role,
        )
        .first()
    )
    if not mem:
        raise HTTPException(
            status_code=403,
            detail=f"User does not hold '{norm_role}' membership for the requested cluster.",
        )
    return mem


def assert_faculty_submission_access(
    db: Session,
    submission_id: uuid.UUID,
    user: User,
) -> ReviewSubmission:
    sub = db.get(ReviewSubmission, submission_id)
    if not sub:
        raise HTTPException(status_code=404, detail="Review submission not found")
    if sub.faculty_id != user.id:
        raise HTTPException(status_code=403, detail="Only the submitting faculty owner can access this submission")
    return sub


def assert_mentor_submission_access(
    db: Session,
    submission_id: uuid.UUID,
    user: User,
) -> ReviewSubmission:
    # Enforce mentor role before probing submission existence so non-mentors always get 403.
    roles = get_user_roles(db, user)
    if "cluster_mentor" not in roles and "admin" not in roles:
        has_mentor_mem = (
            db.query(ClusterMembership.id)
            .filter(ClusterMembership.user_id == user.id, ClusterMembership.role == "mentor")
            .first()
            is not None
        )
        if not has_mentor_mem:
            raise HTTPException(
                status_code=403,
                detail="Cluster Mentor role required to access review actions.",
            )
    sub = db.get(ReviewSubmission, submission_id)
    if not sub:
        raise HTTPException(status_code=404, detail="Review submission not found")
    assert_user_is_cluster_member(db, user=user, cluster_id=sub.cluster_id, role="mentor")
    return sub


def assert_submission_participant_access(
    db: Session,
    submission_id: uuid.UUID,
    user: User,
) -> Tuple[ReviewSubmission, str]:
    """Allows either the owning faculty OR a mentor belonging to `sub.cluster_id` (403 for all others)."""
    sub = db.get(ReviewSubmission, submission_id)
    if not sub:
        raise HTTPException(status_code=404, detail="Review submission not found")
    is_mentor = (
        db.query(ClusterMembership.id)
        .filter(
            ClusterMembership.user_id == user.id,
            ClusterMembership.cluster_id == sub.cluster_id,
            ClusterMembership.role == "mentor",
        )
        .first()
        is not None
    )
    if sub.faculty_id == user.id and is_mentor:
        # User holds both roles; treat as mentor if explicitly assigned mentor else faculty owner
        return sub, ("mentor" if sub.mentor_id == user.id else "faculty")
    if is_mentor:
        return sub, "mentor"
    if sub.faculty_id == user.id:
        return sub, "faculty"
    raise HTTPException(status_code=403, detail="Access denied: you are neither the course faculty nor a mentor of this cluster")


def is_document_faculty_approved(db: Session, course: Course, raw_doc_type: str) -> Tuple[bool, str, Dict[str, Any]]:
    """Checks whether `(course, document_type)` is currently Faculty-approved."""
    meta = normalize_review_document_type(raw_doc_type)
    if not meta["has_equivalent"]:
        return False, meta["notes"], meta

    internal = meta["internal_type"]
    canonical_defs = DOCUMENT_SECTIONS_MAP.get(internal, [])
    sec_rows = (
        db.query(AAPSection)
        .filter(AAPSection.course_id == course.id, AAPSection.document_type == internal)
        .all()
    )
    sec_by_key = {s.section_key: s for s in sec_rows}

    if canonical_defs:
        total = len(canonical_defs)
        appr = sum(
            1
            for d in canonical_defs
            if d["key"] in sec_by_key and (sec_by_key[d["key"]].status == "approved" or bool(sec_by_key[d["key"]].approved))
        )
        if appr >= total and total > 0:
            return True, f"All {total} {meta['label']} sections faculty-approved", meta

    # Fallbacks for dedicated Studio models when sections were approved via Studio endpoints
    if internal == "detailed_syllabus":
        ds_row = (
            db.query(DetailedSyllabus)
            .filter(DetailedSyllabus.course_id == course.id, DetailedSyllabus.status == "Approved")
            .first()
        )
        if ds_row:
            return True, "Detailed Syllabus approved in Studio", meta
    if internal == "question_paper":
        qp_row = (
            db.query(QuestionPaper)
            .filter(QuestionPaper.course_id == course.id, QuestionPaper.status.in_(["Approved", "Exported"]))
            .first()
        )
        if qp_row:
            return True, "Question Paper approved in Studio", meta

    return False, f"Document '{meta['label']}' must be Faculty-approved before submitting for Cluster Mentor review.", meta


def compute_document_lifecycle_state(db: Session, course: Course, raw_doc_type: str) -> Dict[str, Any]:
    """
    Strictly separates the three document states per (course, document_type):
      1. ai_generated ("AI generated")
      2. faculty_approved ("Faculty approved")
      3. mentor_approved ("Mentor approved")
    Independent per document_type — feedback/approval on one never leaks to another.
    """
    meta = normalize_review_document_type(raw_doc_type)
    canon = meta["canonical_type"]
    fac_ok, reason, _ = is_document_faculty_approved(db, course, canon)

    latest_sub = (
        db.query(ReviewSubmission)
        .filter(ReviewSubmission.course_id == course.id, ReviewSubmission.document_type == canon)
        .order_by(ReviewSubmission.version_no.desc())
        .first()
    )
    mentor_ok = bool(latest_sub and latest_sub.status == "approved")

    if mentor_ok:
        state = "mentor_approved"
        badge = "Mentor approved"
    elif fac_ok:
        state = "faculty_approved"
        badge = "Faculty approved"
    else:
        state = "ai_generated"
        badge = ""

    mentor_user = db.get(User, latest_sub.mentor_id) if latest_sub else None
    mentor_name = None
    if mentor_user:
        fn = str(getattr(mentor_user, "full_name", "") or "").strip()
        mentor_name = fn if fn else mentor_user.email

    return {
        "document_type": canon,
        "internal_document_type": meta["internal_type"],
        "label": meta["label"],
        "has_equivalent": meta["has_equivalent"],
        "lifecycle_state": state,
        "badge_label": badge,
        "faculty_approved": fac_ok,
        "mentor_approved": mentor_ok,
        "reason": reason,
        "latest_submission_id": str(latest_sub.id) if latest_sub else None,
        "latest_review_status": latest_sub.status if latest_sub else None,
        "latest_version_no": latest_sub.version_no if latest_sub else None,
        "latest_rating": latest_sub.rating if latest_sub else None,
        "latest_mentor_id": str(latest_sub.mentor_id) if latest_sub else None,
        "latest_mentor_name": mentor_name,
        "latest_submitted_at": latest_sub.submitted_at.isoformat() if (latest_sub and latest_sub.submitted_at) else None,
        "latest_updated_at": (latest_sub.updated_at or latest_sub.submitted_at).isoformat()
        if (latest_sub and (latest_sub.updated_at or latest_sub.submitted_at))
        else None,
    }


def build_immutable_document_snapshot(db: Session, course: Course, raw_doc_type: str) -> Dict[str, Any]:
    """Builds an immutable frozen JSON copy of the document's sections & metadata at submit time."""
    meta = normalize_review_document_type(raw_doc_type)
    if not meta["has_equivalent"]:
        raise HTTPException(status_code=400, detail=meta["notes"])

    internal = meta["internal_type"]
    canonical_defs = DOCUMENT_SECTIONS_MAP.get(internal, [])
    meta_by_key = {d["key"]: d for d in canonical_defs}

    rows = (
        db.query(AAPSection)
        .filter(AAPSection.course_id == course.id, AAPSection.document_type == internal)
        .all()
    )
    by_key = {r.section_key: r for r in rows}

    sections_payload: List[Dict[str, Any]] = []
    for d in canonical_defs:
        k = d["key"]
        row = by_key.get(k)
        sections_payload.append({
            "section_key": k,
            "title": d["title"],
            "description": d.get("description") or "",
            "content": copy.deepcopy(row.content if row else {}),
            "version": int(row.version) if row and row.version else 1,
            "approved": bool(row and (row.status == "approved" or row.approved)),
        })

    # If Detailed Syllabus Studio has richer content when no AAPSection rows existed, capture it too
    if internal == "detailed_syllabus" and not rows:
        ds_row = (
            db.query(DetailedSyllabus)
            .filter(DetailedSyllabus.course_id == course.id)
            .order_by(DetailedSyllabus.version.desc())
            .first()
        )
        if ds_row and isinstance(ds_row.content, dict):
            for sec in sections_payload:
                k = sec["section_key"]
                if k in ds_row.content and not sec["content"]:
                    sec["content"] = copy.deepcopy(ds_row.content[k])

    return {
        "document_type": meta["canonical_type"],
        "internal_document_type": internal,
        "display_name": DOCUMENT_DISPLAY_NAMES.get(internal, meta["label"]),
        "course": {
            "id": str(course.id),
            "course_name": course.course_name,
            "course_code": course.course_code,
            "semester": course.semester,
            "department": course.department,
            "program": course.program,
        },
        "sections": sections_payload,
    }


def compute_snapshot_diff(
    prev_snapshot: Optional[Dict[str, Any]],
    curr_snapshot: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """Compares section contents between two immutable snapshots and identifies changed sections."""
    if not isinstance(prev_snapshot, dict) or not isinstance(curr_snapshot, dict):
        return {"changed_section_keys": [], "diffs": {}}

    prev_map = {
        s.get("section_key"): s.get("content")
        for s in (prev_snapshot.get("sections") or [])
        if isinstance(s, dict) and s.get("section_key")
    }
    curr_map = {
        s.get("section_key"): s.get("content")
        for s in (curr_snapshot.get("sections") or [])
        if isinstance(s, dict) and s.get("section_key")
    }

    changed: List[str] = []
    diffs: Dict[str, Dict[str, Any]] = {}
    all_keys = list(dict.fromkeys([*curr_map.keys(), *prev_map.keys()]))
    for k in all_keys:
        p_val = prev_map.get(k)
        c_val = curr_map.get(k)
        if json.dumps(p_val, sort_keys=True, default=str) != json.dumps(c_val, sort_keys=True, default=str):
            changed.append(k)
            diffs[k] = {
                "previous": copy.deepcopy(p_val),
                "current": copy.deepcopy(c_val),
            }
    return {"changed_section_keys": changed, "diffs": diffs}


def record_review_event(
    db: Session,
    *,
    submission_id: uuid.UUID,
    actor_id: uuid.UUID,
    event: str,
    payload: Optional[Dict[str, Any]] = None,
) -> ReviewEvent:
    ev = ReviewEvent(
        id=uuid.uuid4(),
        submission_id=submission_id,
        actor_id=actor_id,
        event=event,
        payload=payload or {},
    )
    db.add(ev)
    return ev


def push_notification(
    db: Session,
    *,
    user_id: uuid.UUID,
    title: str,
    description: str,
    variant: str = "info",
    submission_id: Optional[uuid.UUID] = None,
    link: Optional[str] = None,
) -> Notification:
    note = Notification(
        id=uuid.uuid4(),
        user_id=user_id,
        submission_id=submission_id,
        title=title[:200],
        description=description,
        variant=variant,
        link=link,
        read=False,
    )
    db.add(note)
    return note
