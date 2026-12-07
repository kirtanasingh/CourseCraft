"""
Document Schemas for Review & Approve Hub.
Mirrors real template sections in exact order for:
1. Handbook (templates/hand_book.docx)
2. Detailed Syllabus (templates/detailed_syllabus.docx)
3. Audit (templates/audit.docx)
4. AAP (templates/AAP template.docx)
5. Question Paper (templates/question paper format.docx)
"""

from typing import Any, Dict, List, Optional

DOCUMENT_TYPES = ["mapping", "aap", "detailed_syllabus", "handbook", "audit", "question_paper"]

DOCUMENT_DISPLAY_NAMES = {
    "mapping": "Curriculum Mapping (CO-LO-PI-PO)",
    "aap": "Academic Activity Plan (AAP)",
    "detailed_syllabus": "Detailed Syllabus",
    "handbook": "Course Handbook",
    "audit": "Question Paper Audit",
    "question_paper": "Question Paper",
}

MAPPING_SECTIONS = [
    {
        "key": "curriculum_mapping",
        "title": "Curriculum Mapping & Evidence Chain",
        "description": "Single-source CO-LO-PI-PO/PSO fractional mapping derived from course outcomes and programme catalogue",
    }
]

# Canonical section definitions in exact template order
HANDBOOK_SECTIONS = [
    {"key": "cover", "title": "Cover Page", "description": "Course title, course codes, and lecturer guide heading"},
    {"key": "toc_items", "title": "Table of Contents", "description": "Structured breakdown of topics and subsections with page numbers"},
    {"key": "overview", "title": "Course Overview", "description": "Comprehensive course overview and pedagogical introduction"},
    {"key": "learning_outcomes_criteria", "title": "Learning Outcomes & Criteria", "description": "Mapped table of learning outcomes and assessment criteria"},
    {"key": "syllabus_table", "title": "Syllabus Table", "description": "Module-wise topic titles, proportions, hours, and lecture contents"},
    {"key": "resources", "title": "Resources & Guides", "description": "Lecturer guide, delivery approach, student guide, and lab requirements"},
    {"key": "pedagogic_approach_learning_hours", "title": "Pedagogic Approach & Hours", "description": "Pedagogic notes and suggested learning hours table"},
    {"key": "assessment_table", "title": "Assessment Table", "description": "Evaluation breakdown (ISA, MSE, ESE theory and practical weights)"},
    {"key": "further_reading", "title": "Further Reading", "description": "Recommended academic publications, textbooks, and web resources"},
    {"key": "module_topic_blocks", "title": "Module Topic Blocks (1.1 - 1.6)", "description": "In-depth guidance per module: objectives, timings, lecture notes, labs, and private study"},
]

DETAILED_SYLLABUS_SECTIONS = [
    {"key": "course_info", "title": "Course Information", "description": "Course name, code, vertical, K-S-A mapping, prerequisites, and recommended semester"},
    {"key": "scheme_tables", "title": "Course Scheme & Exam Scheme", "description": "Contact hours and examination evaluation scheme tables"},
    {"key": "assessment_guidelines", "title": "Assessment Guidelines", "description": "Assessment and evaluation regulations"},
    {"key": "preamble", "title": "Course Preamble", "description": "Foundational rationale and scope of the course"},
    {"key": "objectives", "title": "Course Objectives", "description": "Overarching academic objectives for the learner"},
    {"key": "outcomes_with_blooms", "title": "Course Outcomes with Bloom's Level", "description": "Course outcome statements mapped to revised Bloom's taxonomy levels"},
    {"key": "detailed_syllabus_table", "title": "Detailed Module Syllabus", "description": "Module-by-module breakdown of content, units, and contact hours"},
    {"key": "practicals", "title": "Suggested List of Practicals", "description": "Laboratory experiments, hands-on tasks, and implementation problems"},
    {"key": "performance_indicators", "title": "Performance Indicators", "description": "National Board of Accreditation (NBA) Performance Indicator (PI) alignments"},
    {"key": "mappings", "title": "Mappings (CO-LO, PO, PSO)", "description": "Mapping matrices linking COs to LOs, Program Outcomes (PO1-12), and PSOs"},
    {"key": "textbooks", "title": "Textbooks & References", "description": "Recommended core textbooks and reference publications"},
]

AUDIT_SECTIONS = [
    {"key": "part_a1_weightage_table", "title": "Part A1: Module Weightage Table", "description": "Module-wise coverage, target AAP percentages, MSE allocation, and actual marks"},
    {"key": "part_a2_blooms_table", "title": "Part A2: Bloom's Taxonomy Table", "description": "Distribution across Bloom's levels: Remember, Understand, Apply, Analyze, Evaluate, Create"},
    {"key": "time_required", "title": "Time Required & Solution Timing", "description": "Time analysis required to write model answers and examination duration"},
    {"key": "part_b_question_rows", "title": "Part B: Question Paper Audit", "description": "Question-by-question audit: unit, statement, CO, Bloom level, category, and marks"},
    {"key": "part_c_remarks_checklist", "title": "Part C: Auditor Remarks Checklist", "description": "Quality assurance checklist verifying ambiguity, syllabus coverage, and marking keys"},
    {"key": "modification_table", "title": "Modification Table", "description": "Recorded modifications, reasons, and revised question text"},
    {"key": "final_remarks", "title": "Final Remarks", "description": "Overall audit summary, compliance approval, and final auditor sign-off"},
    {"key": "signatures", "title": "Signatures & Verification", "description": "Signatures of Paper Setter, Cluster Mentor, and Head of Department"},
]

AAP_SECTIONS = [
    {"key": "course_details", "title": "Course Details", "description": "Course metadata, faculty, and basic information"},
    {"key": "course_outcomes", "title": "Course Outcomes", "description": "CO statements and Bloom's taxonomy levels"},
    {"key": "course_foundations", "title": "Prerequisites, Future Courses & Real-Life Scenarios (2.b–2.d)", "description": "Editable rows for 2.b Prerequisites, 2.c Future Courses, and 2.d Real-Life Scenarios"},
    {"key": "lesson_plan", "title": "Lesson Plan", "description": "Consolidated theory-only lecture delivery schedule distributed by programme structure theory hours"},
    {"key": "evaluation_scheme", "title": "Evaluation Scheme", "description": "Assessment breakdown across ISA, MSE, and ESE"},
    {"key": "mapping_matrix", "title": "CO-PO-PSO Mapping", "description": "Curriculum mapping matrix"},
    {"key": "section_4_resources", "title": "Section 4 Resources (4.a–4.p)", "description": "Editable rows for books, papers, problem statements, companies, speakers, competitions, top univ courses, certifications, training, best practices, web links, and MOOCs"},
    {"key": "section_10_activity_comparison", "title": "Section 10.A University Activity Comparison", "description": "Suggested teaching/learning comparisons with reputed university courses (evidence-backed suggestions; editable rows)"},
    {"key": "nba_annexure", "title": "NBA Annexure", "description": "Accreditation alignment check"},
    {"key": "verification_audit", "title": "Sources and Verification", "description": "Audit log of verified external resources: research papers, MOOCs, web links, books, and companies with verification timestamps and status"},
]

QUESTION_PAPER_SECTIONS = [
    {"key": "header_details", "title": "Paper Header & Exam Details", "description": "Exam name, semester, date, duration, max marks, and general instructions"},
    {"key": "blueprint", "title": "Paper Blueprint & Weightage", "description": "Module and Bloom distribution blueprint"},
    {"key": "questions", "title": "Questions & Sub-Questions", "description": "Sample questions auto-generated from the syllabus. Faculty to review."},
    {"key": "model_answers", "title": "Model Answers & Marking Scheme", "description": "Model answers, step-by-step marking rubrics, and source file citations"},
]

DOCUMENT_SECTIONS_MAP = {
    "mapping": MAPPING_SECTIONS,
    "aap": AAP_SECTIONS,
    "detailed_syllabus": DETAILED_SYLLABUS_SECTIONS,
    "handbook": HANDBOOK_SECTIONS,
    "audit": AUDIT_SECTIONS,
    "question_paper": QUESTION_PAPER_SECTIONS,
}


def get_document_sections(doc_type: str) -> List[Dict[str, Any]]:
    """Returns canonical section list for given document type."""
    return DOCUMENT_SECTIONS_MAP.get(doc_type, [])
