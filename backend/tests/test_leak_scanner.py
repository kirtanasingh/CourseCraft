import copy
import os
os.environ["SKIP_LLM_HANDBOOK"] = "1"
os.environ["TESTING"] = "1"
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
import docx

# Ensure backend root is in sys.path
BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from app.services.export_service import generate_course_documents_bundle
from app.services.generators.question_paper_generator import fill_question_paper_template
from app.services.generators.audit_generator import fill_audit_template

BANNED_TEMPLATE_STRINGS = [
    "santosh tamboli",
    "neha kudu",
    "it41t",
    "text, web",
    "social media mining",
    "icon 2026",
    "9:45am",
    "10:45am",
    "web-minning",
]

BANNED_FALLBACK_PHRASES = [
    "paradigm",
    "pipeline",
    "latency bottleneck",
]


def extract_docx_text(docx_path: Path) -> str:
    """Extracts all text from paragraphs, tables, headers, and footers of a DOCX file."""
    doc = docx.Document(str(docx_path))
    chunks = []
    for p in doc.paragraphs:
        if p.text:
            chunks.append(p.text)
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                if cell.text:
                    chunks.append(cell.text)
    for s in doc.sections:
        for header_footer in [s.header, s.footer, getattr(s, "first_page_header", None), getattr(s, "first_page_footer", None)]:
            if header_footer:
                for p in header_footer.paragraphs:
                    if p.text:
                        chunks.append(p.text)
                for t in header_footer.tables:
                    for row in t.rows:
                        for cell in row.cells:
                            if cell.text:
                                chunks.append(cell.text)
    return " ".join(chunks)


class TestLeakScanner(unittest.TestCase):
    def setUp(self):
        self.pe_course = {
            "course_name": "Physical Education",
            "course_code": "PE090",
            "semester": "1",
            "department": "Physical Education",
            "program": "B.Tech in Computer Engineering",
            "faculty_name": "Dr. Fitness Coach",
            "academic_year": "2026-27",
        }

        self.os_course = {
            "course_name": "Operating Systems",
            "course_code": "OS201",
            "semester": "4",
            "department": "Computer Engineering",
            "program": "B.Tech in Computer Engineering",
            "faculty_name": "Prof. Systems Lead",
            "academic_year": "2026-27",
        }

        self.ml_course = {
            "course_name": "Machine Learning",
            "course_code": "ML101",
            "semester": "5",
            "department": "Artificial Intelligence",
            "program": "B.Tech in Artificial Intelligence",
            "faculty_name": "Dr. Data Scientist",
            "academic_year": "2026-27",
        }

        self.pe_cos = [
            {"code": "CO1", "statement": "Understand exercise physiology and cardio fitness."},
            {"code": "CO2", "statement": "Apply training intensity calculations using heart rate zones."},
            {"code": "CO3", "statement": "Analyze biomechanics of body movements and athletic posture."},
            {"code": "CO4", "statement": "Design structured physical conditioning regimens."},
            {"code": "CO5", "statement": "Evaluate nutrition plans for optimal post-workout recovery."},
        ]

        self.os_cos = [
            {"code": "CO1", "statement": "Understand operating system structures and context switching."},
            {"code": "CO2", "statement": "Apply process synchronization and deadlock detection algorithms."},
            {"code": "CO3", "statement": "Analyze virtual memory paging and page replacement strategies."},
            {"code": "CO4", "statement": "Design concurrent synchronization primitives."},
        ]

        self.ml_cos = [
            {"code": "CO1", "statement": "Understand supervised regression and classification frameworks."},
            {"code": "CO2", "statement": "Apply gradient descent optimization on parameterized models."},
            {"code": "CO3", "statement": "Analyze generalization bounds and regularization methods."},
            {"code": "CO4", "statement": "Design ensemble learning architectures for predictive modeling."},
        ]

        self.pe_approved_questions = [
            {
                "question_number": 1,
                "sub_letter": "A",
                "choice_rule": "Answer any two (5 marks each)",
                "module_no": "1",
                "question_text": "Explain the physiological adaptations of the human cardiovascular system during prolonged endurance training.",
                "co_mapped": "CO1",
                "bloom_level": "Understand",
                "category": "30% From Assignments",
                "marks": 5,
                "status": "approved",
                "needs_faculty_edit": False,
            },
            {
                "question_number": 1,
                "sub_letter": "B",
                "choice_rule": "Answer any two (5 marks each)",
                "module_no": "1",
                "question_text": "Calculate the target aerobic heart rate zone for a 22-year-old athlete using the Karvonen formula with a resting heart rate of 60 bpm.",
                "co_mapped": "CO2",
                "bloom_level": "Apply",
                "category": "40% Other than Assignments & Advanced",
                "marks": 5,
                "status": "approved",
                "needs_faculty_edit": False,
            },
            {
                "question_number": 1,
                "sub_letter": "C",
                "choice_rule": "Answer any two (5 marks each)",
                "module_no": "2",
                "question_text": "Analyze the biomechanical forces and angular momentum exerted on the knee joints during heavy squatting exercises.",
                "co_mapped": "CO3",
                "bloom_level": "Analyze",
                "category": "30% GATE / Thought Provoking",
                "marks": 5,
                "status": "approved",
                "needs_faculty_edit": False,
            },
            {
                "question_number": 2,
                "sub_letter": "A",
                "choice_rule": "Answer any one (10 marks each)",
                "module_no": "3",
                "question_text": "Design a 16-week periodized physical training schedule for collegiate track athletes, detailing mesocycles and microcycles.",
                "co_mapped": "CO4",
                "bloom_level": "Create",
                "category": "40% Other than Assignments & Advanced",
                "marks": 10,
                "status": "approved",
                "needs_faculty_edit": False,
            },
            {
                "question_number": 2,
                "sub_letter": "B",
                "choice_rule": "Answer any one (10 marks each)",
                "module_no": "4",
                "question_text": "Critically evaluate the efficacy of carbohydrate loading versus ketogenic adaptations for sustained athletic performance in marathon runners.",
                "co_mapped": "CO5",
                "bloom_level": "Evaluate",
                "category": "30% GATE / Thought Provoking",
                "marks": 5,
                "status": "approved",
                "needs_faculty_edit": False,
            },
        ]

        self.os_approved_questions = [
            {
                "question_number": 1,
                "sub_letter": "A",
                "choice_rule": "Answer any two (5 marks each)",
                "module_no": "1",
                "question_text": "Explain the architectural steps involved in hardware interrupts and context switching between user space processes.",
                "co_mapped": "CO1",
                "bloom_level": "Understand",
                "category": "30% From Assignments",
                "marks": 5,
                "status": "approved",
                "needs_faculty_edit": False,
            },
            {
                "question_number": 1,
                "sub_letter": "B",
                "choice_rule": "Answer any two (5 marks each)",
                "module_no": "2",
                "question_text": "Apply the Banker's deadlock avoidance algorithm to verify if a system state with 3 resource types is strictly safe.",
                "co_mapped": "CO2",
                "bloom_level": "Apply",
                "category": "40% Other than Assignments & Advanced",
                "marks": 5,
                "status": "approved",
                "needs_faculty_edit": False,
            },
            {
                "question_number": 2,
                "sub_letter": "A",
                "choice_rule": "Answer any one (10 marks each)",
                "module_no": "3",
                "question_text": "Analyze the page fault frequency and thrashing behavior under FIFO and LRU page replacement policies.",
                "co_mapped": "CO3",
                "bloom_level": "Analyze",
                "category": "30% GATE / Thought Provoking",
                "marks": 10,
                "status": "approved",
                "needs_faculty_edit": False,
            },
        ]

        self.ml_approved_questions = [
            {
                "question_number": 1,
                "sub_letter": "A",
                "choice_rule": "Answer any two (5 marks each)",
                "module_no": "1",
                "question_text": "Explain how the bias-variance decomposition guides model complexity selection in regularized linear models.",
                "co_mapped": "CO1",
                "bloom_level": "Understand",
                "category": "30% From Assignments",
                "marks": 5,
                "status": "approved",
                "needs_faculty_edit": False,
            },
            {
                "question_number": 1,
                "sub_letter": "B",
                "choice_rule": "Answer any two (5 marks each)",
                "module_no": "2",
                "question_text": "Apply batch gradient descent to calculate weight updates for a single layer neural network minimizing binary cross-entropy loss.",
                "co_mapped": "CO2",
                "bloom_level": "Apply",
                "category": "40% Other than Assignments & Advanced",
                "marks": 5,
                "status": "approved",
                "needs_faculty_edit": False,
            },
            {
                "question_number": 2,
                "sub_letter": "A",
                "choice_rule": "Answer any one (10 marks each)",
                "module_no": "3",
                "question_text": "Analyze margin maximization and kernel trick transformations in Support Vector Machines for non-linearly separable data.",
                "co_mapped": "CO3",
                "bloom_level": "Analyze",
                "category": "30% GATE / Thought Provoking",
                "marks": 10,
                "status": "approved",
                "needs_faculty_edit": False,
            },
        ]

    def _build_context(self, course, cos):
        return {
            "course": course,
            "course_outcomes": cos,
            "modules": [
                {"title": f"Module 1 for {course['course_name']}", "hours": 6, "content": f"Foundational concepts in {course['course_name']}"},
                {"title": f"Module 2 for {course['course_name']}", "hours": 6, "content": f"Core methods and principles in {course['course_name']}"},
                {"title": f"Module 3 for {course['course_name']}", "hours": 6, "content": f"Advanced applications of {course['course_name']}"},
                {"title": f"Module 4 for {course['course_name']}", "hours": 6, "content": f"Evaluation and case studies in {course['course_name']}"},
                {"title": f"Module 5 for {course['course_name']}", "hours": 6, "content": f"Contemporary developments in {course['course_name']}"},
                {"title": f"Module 6 for {course['course_name']}", "hours": 6, "content": f"Summary and practical frameworks for {course['course_name']}"},
            ],
            "textbooks": [f"Standard Textbook of {course['course_name']}"],
            "references": [f"Reference Guide to {course['course_name']}"],
        }

    def test_unapproved_paper_behavior_pe090(self):
        """Rule 2: When no approved paper exists, Question Paper is not generated and Audit has Part B blank and numbers blank."""
        ctx = self._build_context(self.pe_course, self.pe_cos)
        res = generate_course_documents_bundle(
            context=ctx,
            paper_data={"is_approved": False, "questions": []},
            audit_data={"has_approved_paper": False, "question_rows": []},
        )

        qp_entry = next((d for d in res["documents"] if d["key"] == "question_paper"), None)
        self.assertIsNotNone(qp_entry)
        self.assertEqual(
            qp_entry["status"],
            "Not created: create and approve a paper in Question Paper Studio",
            "Question paper must have exact unapproved status",
        )
        self.assertNotIn("question_paper", res["successful_files"])

        # Check Audit document
        audit_path = Path(res["successful_files"]["audit"])
        self.assertTrue(audit_path.exists())
        audit_text = extract_docx_text(audit_path).lower()

        # Audit should not contain any fallback questions
        for banned_phrase in ["analyze the fundamental", "evaluate the implementation", "design and develop an end-to-end"]:
            self.assertNotIn(banned_phrase, audit_text)

        # Inspect tables in the generated audit document
        doc = docx.Document(str(audit_path))

        # Table 0: Module weights should be blank (no 20 / 50% / 57.14% / 15)
        t0 = doc.tables[0]
        for row_idx in range(2, min(9, len(t0.rows))):
            for col_idx in [1, 2, 3, 4]:
                cell_txt = t0.rows[row_idx].cells[col_idx].text.strip()
                self.assertEqual(cell_txt, "", f"Table 0 row {row_idx} col {col_idx} should be blank when unapproved, got '{cell_txt}'")

        # Table 1: Blooms total column (col 7) should NOT have "100", "35"
        t1 = doc.tables[1]
        for row_idx in range(1, 4):
            tot_cell = t1.rows[row_idx].cells[7].text.strip()
            self.assertEqual(tot_cell, "", f"Table 1 row {row_idx} total col should be blank when unapproved, got '{tot_cell}'")

        # Table 2: Timing should be blank (no "9:45am", "10:45am")
        t2 = doc.tables[2]
        self.assertEqual(t2.rows[2].cells[0].text.strip(), "")
        self.assertEqual(t2.rows[2].cells[1].text.strip(), "")
        self.assertEqual(t2.rows[2].cells[2].text.strip(), "")

        # Table 3: Row 3 category counts should be blank (no "4 | 11 | 16")
        t3 = doc.tables[3]
        for col_idx in [5, 6, 7]:
            self.assertEqual(t3.rows[3].cells[col_idx].text.strip(), "", f"Table 3 category count col {col_idx} should be blank")

        # Table 3: Part B questions should have 0 question rows
        # Table 3 in audit has 4 header rows (indices 0..3). Any question rows start at 4.
        self.assertLessEqual(len(t3.rows), 4, f"Table 3 should have no question rows when unapproved, got {len(t3.rows)} rows")

    def test_approved_paper_behavior_pe090(self):
        """Rule 3: Audit numbers computed from approved paper, header from course record, used COs only."""
        ctx = self._build_context(self.pe_course, self.pe_cos)
        paper_data = {
            "is_approved": True,
            "course_name": "Physical Education",
            "course_code": "PE090",
            "semester": "1",
            "department": "Physical Education",
            "program": "B.Tech in Computer Engineering",
            "exam_type": "MSE-2",
            "total_marks": 20,
            "questions": self.pe_approved_questions,
            "course_outcomes": self.pe_cos,
        }
        audit_data = {
            "has_approved_paper": True,
            "course": self.pe_course,
            "total_marks": 20,
            "question_rows": self.pe_approved_questions,
            "course_outcomes": self.pe_cos,
        }

        res = generate_course_documents_bundle(
            context=ctx,
            paper_data=paper_data,
            audit_data=audit_data,
        )

        self.assertIn("question_paper", res["successful_files"])
        self.assertIn("audit", res["successful_files"])

        qp_path = Path(res["successful_files"]["question_paper"])
        audit_path = Path(res["successful_files"]["audit"])

        # Check Question Paper
        qp_text = extract_docx_text(qp_path)
        self.assertIn("cardiovascular system", qp_text.lower())
        self.assertIn("karvonen formula", qp_text.lower())
        self.assertNotIn("INFT", qp_text, "Question paper header must not hardcode INFT for PE course")

        # Check Audit document
        audit_doc = docx.Document(str(audit_path))

        # Header of Audit
        hdr_txt = audit_doc.sections[0].header.paragraphs[1].text
        self.assertNotIn("INFT", hdr_txt, "Audit header must not hardcode INFT")
        self.assertIn("Physical Education", hdr_txt)

        # Audit Table 0: Module weights should be populated
        t0 = audit_doc.tables[0]
        # Module 1 has 10 marks actual (5+5), Module 2 has 5 marks, Module 3 has 10, Module 4 has 10.
        # Check that actual marks cells are populated
        m1_actual = t0.rows[2].cells[4].text.strip()
        self.assertNotEqual(m1_actual, "", "Module 1 actual marks should be populated")

        # Audit Table 1: Blooms total column should not be template's 100/100/35
        t1 = audit_doc.tables[1]
        t1_tot_marks = t1.rows[3].cells[7].text.strip()
        self.assertNotEqual(t1_tot_marks, "35", "Blooms total actual marks should be computed, not template 35")

        # Audit Table 2: Timing must stay blank since not entered by faculty
        t2 = audit_doc.tables[2]
        self.assertEqual(t2.rows[2].cells[0].text.strip(), "")
        self.assertEqual(t2.rows[2].cells[1].text.strip(), "")

        # Audit Table 3: Part B questions must be only the approved questions
        t3 = audit_doc.tables[3]
        t3_text = " ".join(c.text for row in t3.rows for c in row.cells).lower()
        self.assertIn("cardiovascular system", t3_text)
        self.assertIn("karvonen formula", t3_text)
        self.assertNotIn("paradigm", t3_text.lower())
        self.assertNotIn("pipeline", t3_text.lower())

    def test_full_bundle_leak_scanner_all_three_courses(self):
        """Rule 4: Opens all 5 generated docx for PE090, Operating Systems, Machine Learning and verifies 0 leaks."""
        test_matrix = [
            (
                self.pe_course,
                self.pe_cos,
                self.pe_approved_questions,
                ["operating system", "virtual memory", "machine learning", "gradient descent", "os201", "ml101"],
            ),
            (
                self.os_course,
                self.os_cos,
                self.os_approved_questions,
                ["physical education", "cardio endurance", "karvonen", "machine learning", "pe090", "ml101"],
            ),
            (
                self.ml_course,
                self.ml_cos,
                self.ml_approved_questions,
                ["physical education", "cardio endurance", "karvonen", "operating system", "pe090", "os201"],
            ),
        ]

        scanned_docs_count = 0

        for course, cos, approved_qs, other_course_terms in test_matrix:
            code = course["course_code"]
            ctx = self._build_context(course, cos)
            paper_data = {
                "is_approved": True,
                "course_name": course["course_name"],
                "course_code": code,
                "semester": course["semester"],
                "department": course["department"],
                "program": course["program"],
                "exam_type": "MSE-2",
                "total_marks": 20,
                "questions": approved_qs,
                "course_outcomes": cos,
            }
            audit_data = {
                "has_approved_paper": True,
                "course": course,
                "total_marks": 20,
                "question_rows": approved_qs,
                "course_outcomes": cos,
            }

            res = generate_course_documents_bundle(
                context=ctx,
                paper_data=paper_data,
                audit_data=audit_data,
            )

            # Must have generated all 5 documents
            self.assertEqual(len(res["successful_files"]), 5, f"All 5 documents must be generated for {code}")

            for doc_key, doc_path_str in res["successful_files"].items():
                doc_path = Path(doc_path_str)
                self.assertTrue(doc_path.exists(), f"File {doc_path} must exist")
                full_text = extract_docx_text(doc_path).lower()
                scanned_docs_count += 1

                # 1. Check old template sample strings
                for sample_str in BANNED_TEMPLATE_STRINGS:
                    self.assertNotIn(
                        sample_str,
                        full_text,
                        f"Old template string '{sample_str}' leaked into {code} [{doc_key}]",
                    )

                # 2. Check cross-course contamination
                for term in other_course_terms:
                    self.assertNotIn(
                        term,
                        full_text,
                        f"Cross-course contamination: Term '{term}' leaked into {code} [{doc_key}]",
                    )

                # 3. Check banned fallback phrases
                for phrase in BANNED_FALLBACK_PHRASES:
                    self.assertNotIn(
                        phrase,
                        full_text,
                        f"Banned fallback phrase '{phrase}' found in {code} [{doc_key}]",
                    )

                # 4. Never render placeholder CO statements like "Course Outcome CO4 for Machine Learning."
                import re
                self.assertIsNone(
                    re.search(r"course outcome co\d+\s+for\b", full_text),
                    f"Placeholder CO leak found in {code} [{doc_key}]",
                )

        self.assertEqual(scanned_docs_count, 15, "Scanner must inspect all 15 documents (3 courses x 5 documents)")

    def test_no_placeholder_co_text_when_co_missing(self):
        with TemporaryDirectory() as tmp:
            out_qp = Path(tmp) / "missing_co_qp.docx"
            out_aud = Path(tmp) / "missing_co_aud.docx"
            fill_question_paper_template(
                {
                    "course_name": "Machine Learning",
                    "course_code": "PCIT15T",
                    "semester": "5",
                    "department": "Information Technology",
                    "exam_type": "MSE-2",
                    "exam_date": "2026-10-05",
                    "total_marks": 20,
                    "questions": [
                        {
                            "question_number": 1,
                            "sub_letter": "A",
                            "choice_rule": "Attempt all",
                            "question_text": "Compare bagging and boosting ensembles on tabular data.",
                            "co_mapped": "CO4",
                            "marks": 5,
                        }
                    ],
                    # Intentionally provide only CO1..CO3 so CO4 has no statement
                    "course_outcomes": [
                        {"co_id": "CO1", "statement": "Formulate supervised learning problems."},
                    ],
                },
                out_qp,
            )
            qp_text = extract_docx_text(out_qp).lower()
            self.assertNotIn("course outcome co4 for machine learning", qp_text)
            self.assertIn("--", qp_text)

            fill_audit_template(
                {
                    "course": {"course_name": "Machine Learning", "course_code": "PCIT15T", "semester": "5", "department": "Information Technology"},
                    "has_approved_paper": True,
                    "total_marks": 20,
                    "question_rows": [
                        {
                            "question_number": 1,
                            "sub_letter": "A",
                            "unit": "1",
                            "question_text": "Compare bagging and boosting.",
                            "co_mapped": "CO4",
                            "bloom_level": "Analyze",
                            "marks": 5,
                        }
                    ],
                    "course_outcomes": [],
                },
                out_aud,
            )
            aud_text = extract_docx_text(out_aud).lower()
            self.assertNotIn("course outcome co4 for machine learning", aud_text)


if __name__ == "__main__":
    unittest.main()
