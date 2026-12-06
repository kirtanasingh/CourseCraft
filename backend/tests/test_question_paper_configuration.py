import os
import shutil
import tempfile
import unittest
import uuid
from pathlib import Path
import docx

from app.services.question_paper_service import validate_paper_structure, plan_paper_slots
from app.services.generators.question_paper_generator import fill_question_paper_template


class TestQuestionPaperConfiguration(unittest.TestCase):
    """Test suite for Question Paper configuration steps:
    1. Structure 1: 2 questions, simple
    2. Structure 2: 4 questions x 3 sub-questions
    3. Structure 3: 5 questions with mixed marks and one 'any 2 of 3'
    4. Blocking rules (marks mismatch, missing marks/module, empty skeleton, empty module)
    5. Warning rule (weightage deviation >10% and target-vs-actual table)
    6. Module change invalidation detection
    7. Header filling in docx export
    """

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_structure_1_two_questions_simple(self):
        """Structure 1: 2 questions, simple.
        Q1: Attempt all (A: 5M, B: 5M) = 10M
        Q2: Attempt all (A: 10M) = 10M
        Total = 20M
        """
        paper_details = {
            "exam_type": "MSE-2",
            "subject": "Distributed Cloud Systems",
            "course_code": "CS701",
            "semester": "VII",
            "department": "INFT",
            "exam_date": "10/11/2026",
            "duration": "45 min",
            "total_marks": 20,
        }
        modules_config = [
            {"id": "1", "name": "Module 1: Cloud Architecture", "target_marks": 10},
            {"id": "2", "name": "Module 2: Distributed Consensus", "target_marks": 10},
        ]
        questions_config = [
            {
                "question_number": 1,
                "attempt_rule": "attempt_all",
                "sub_questions": [
                    {"sub_letter": "A", "marks": 5, "module_id": "1", "topic": "Virtualization", "co_mapped": "CO1"},
                    {"sub_letter": "B", "marks": 5, "module_id": "1", "topic": "Microservices", "co_mapped": "CO1"},
                ],
            },
            {
                "question_number": 2,
                "attempt_rule": "attempt_all",
                "sub_questions": [
                    {"sub_letter": "A", "marks": 10, "module_id": "2", "topic": "Raft Consensus", "co_mapped": "CO2"},
                ],
            },
        ]

        settings = {
            "total_marks": 20,
            "paper_details": paper_details,
            "modules_config": modules_config,
            "questions_config": questions_config,
        }

        res = validate_paper_structure(settings, modules_config=modules_config)
        self.assertTrue(res["valid"], f"Expected valid, got errors: {res['errors']}")
        self.assertEqual(res["computed_attempted_marks"], 20.0)
        self.assertEqual(len(res["errors"]), 0)
        self.assertFalse(res["has_weightage_warning"])

        # Check target vs actual
        for row in res["target_vs_actual"]:
            self.assertEqual(row["target_marks"], 10.0)
            self.assertEqual(row["actual_marks"], 10.0)
            self.assertEqual(row["deviation_pct"], 0.0)

    def test_structure_2_four_questions_three_subquestions(self):
        """Structure 2: 4 questions x 3 sub-questions.
        Each question: 3 sub-questions of 2.5M, attempt all = 7.5M each
        Total: 4 * 7.5 = 30M
        """
        modules_config = [
            {"id": "1", "name": "Module 1: Foundations", "target_marks": 7.5},
            {"id": "2", "name": "Module 2: Routing Protocols", "target_marks": 7.5},
            {"id": "3", "name": "Module 3: Transport Layer", "target_marks": 7.5},
            {"id": "4", "name": "Module 4: Network Security", "target_marks": 7.5},
        ]
        questions_config = []
        for q_i in range(1, 5):
            mod_id = str(q_i)
            questions_config.append({
                "question_number": q_i,
                "attempt_rule": "attempt_all",
                "sub_questions": [
                    {"sub_letter": "A", "marks": 2.5, "module_id": mod_id, "topic": f"Topic {mod_id}.1", "co_mapped": f"CO{q_i}"},
                    {"sub_letter": "B", "marks": 2.5, "module_id": mod_id, "topic": f"Topic {mod_id}.2", "co_mapped": f"CO{q_i}"},
                    {"sub_letter": "C", "marks": 2.5, "module_id": mod_id, "topic": f"Topic {mod_id}.3", "co_mapped": f"CO{q_i}"},
                ],
            })

        settings = {
            "total_marks": 30,
            "modules_config": modules_config,
            "questions_config": questions_config,
        }

        res = validate_paper_structure(settings, modules_config=modules_config)
        self.assertTrue(res["valid"], f"Expected valid, got errors: {res['errors']}")
        self.assertEqual(res["computed_attempted_marks"], 30.0)
        self.assertFalse(res["has_weightage_warning"])
        self.assertEqual(len(res["target_vs_actual"]), 4)
        for row in res["target_vs_actual"]:
            self.assertEqual(row["target_marks"], 7.5)
            self.assertEqual(row["actual_marks"], 7.5)
            self.assertEqual(row["deviation_pct"], 0.0)

    def test_structure_3_five_questions_mixed_marks_with_choice(self):
        """Structure 3: 5 questions with mixed marks and one 'any 2 of 3'.
        Q1: Solve any 2 of 3 (5M each) -> 10M
        Q2: Attempt all (10M) -> 10M
        Q3: Attempt all (A: 5M, B: 5M) -> 10M
        Q4: Attempt all (A: 10M, B: 10M) -> 20M
        Q5: Attempt all (10M) -> 10M
        Total: 10 + 10 + 10 + 20 + 10 = 60M
        """
        modules_config = [
            {"id": "1", "name": "Module 1", "target_marks": 10},
            {"id": "2", "name": "Module 2", "target_marks": 10},
            {"id": "3", "name": "Module 3", "target_marks": 10},
            {"id": "4", "name": "Module 4", "target_marks": 20},
            {"id": "5", "name": "Module 5", "target_marks": 10},
        ]
        questions_config = [
            {
                "question_number": 1,
                "attempt_rule": "solve_any",
                "num_attempt": 2,
                "choice_rule": "Solve any two of three (5 marks each)",
                "sub_questions": [
                    {"sub_letter": "A", "marks": 5, "module_id": "1", "topic": "M1.1", "co_mapped": "CO1"},
                    {"sub_letter": "B", "marks": 5, "module_id": "1", "topic": "M1.2", "co_mapped": "CO1"},
                    {"sub_letter": "C", "marks": 5, "module_id": "1", "topic": "M1.3", "co_mapped": "CO1"},
                ],
            },
            {
                "question_number": 2,
                "attempt_rule": "attempt_all",
                "sub_questions": [
                    {"sub_letter": "A", "marks": 10, "module_id": "2", "topic": "M2.1", "co_mapped": "CO2"},
                ],
            },
            {
                "question_number": 3,
                "attempt_rule": "attempt_all",
                "sub_questions": [
                    {"sub_letter": "A", "marks": 5, "module_id": "3", "topic": "M3.1", "co_mapped": "CO3"},
                    {"sub_letter": "B", "marks": 5, "module_id": "3", "topic": "M3.2", "co_mapped": "CO3"},
                ],
            },
            {
                "question_number": 4,
                "attempt_rule": "attempt_all",
                "sub_questions": [
                    {"sub_letter": "A", "marks": 10, "module_id": "4", "topic": "M4.1", "co_mapped": "CO4"},
                    {"sub_letter": "B", "marks": 10, "module_id": "4", "topic": "M4.2", "co_mapped": "CO4"},
                ],
            },
            {
                "question_number": 5,
                "attempt_rule": "attempt_all",
                "sub_questions": [
                    {"sub_letter": "A", "marks": 10, "module_id": "5", "topic": "M5.1", "co_mapped": "CO5"},
                ],
            },
        ]

        settings = {
            "total_marks": 60,
            "modules_config": modules_config,
            "questions_config": questions_config,
        }

        res = validate_paper_structure(settings, modules_config=modules_config)
        self.assertTrue(res["valid"], f"Expected valid, got errors: {res['errors']}")
        self.assertEqual(res["computed_attempted_marks"], 60.0)
        self.assertFalse(res["has_weightage_warning"])

    def test_blocking_total_marks_mismatch(self):
        """Blocking rule 1: Paper attempted marks must match expected total marks."""
        settings = {
            "total_marks": 20,
            "questions_config": [
                {
                    "question_number": 1,
                    "attempt_rule": "attempt_all",
                    "sub_questions": [
                        {"sub_letter": "A", "marks": 5, "module_id": "1"},
                        {"sub_letter": "B", "marks": 5, "module_id": "1"},
                    ],  # 10M != 20M
                }
            ],
        }
        res = validate_paper_structure(settings)
        self.assertFalse(res["valid"])
        self.assertTrue(res["has_blocking_errors"])
        self.assertTrue(any("do not match total marks" in err for err in res["errors"]))

    def test_blocking_subquestion_missing_marks_or_module(self):
        """Blocking rule 2: Every sub-question must have valid marks (> 0) and an assigned module."""
        settings = {
            "total_marks": 20,
            "questions_config": [
                {
                    "question_number": 1,
                    "attempt_rule": "attempt_all",
                    "sub_questions": [
                        {"sub_letter": "A", "marks": 0, "module_id": "1"},  # Marks is 0!
                        {"sub_letter": "B", "marks": 10, "module_id": ""},  # Missing module!
                        {"sub_letter": "C", "marks": 10, "module_id": "1"},
                    ],
                }
            ],
        }
        res = validate_paper_structure(settings)
        self.assertFalse(res["valid"])
        errors_text = " ".join(res["errors"])
        self.assertIn("must have valid marks (> 0)", errors_text)
        self.assertIn("has no assigned module", errors_text)

    def test_blocking_empty_skeleton(self):
        """Blocking rule 3: Skeleton cannot be empty or have questions without sub-questions."""
        res1 = validate_paper_structure({"total_marks": 20, "questions_config": []})
        self.assertFalse(res1["valid"])
        self.assertIn("cannot be empty", res1["errors"][0])

        res2 = validate_paper_structure({
            "total_marks": 20,
            "questions_config": [{"question_number": 1, "sub_questions": []}],
        })
        self.assertFalse(res2["valid"])
        self.assertTrue(any("Question 1 has no sub-questions" in err for err in res2["errors"]))

    def test_blocking_module_with_no_content(self):
        """Blocking rule 4: Every module confirmed in weightage step must have at least one question mapped."""
        modules_config = [
            {"id": "1", "name": "Module 1: Basics", "target_marks": 10},
            {"id": "2", "name": "Module 2: Advanced", "target_marks": 10},
        ]
        # Skeleton maps everything to Module 1, Module 2 is untouched
        questions_config = [
            {
                "question_number": 1,
                "attempt_rule": "attempt_all",
                "sub_questions": [
                    {"sub_letter": "A", "marks": 10, "module_id": "1"},
                    {"sub_letter": "B", "marks": 10, "module_id": "1"},
                ],
            }
        ]
        res = validate_paper_structure(
            {"total_marks": 20, "questions_config": questions_config},
            modules_config=modules_config,
        )
        self.assertFalse(res["valid"])
        errors_text = " ".join(res["errors"])
        self.assertIn("Module 'Module 2: Advanced' has no questions mapped to it", errors_text)

    def test_warning_weightage_deviation_and_target_vs_actual(self):
        """Warning rule: per-module marks deviating by > 10% from weightage trigger warning and target_vs_actual table."""
        modules_config = [
            {"id": "1", "name": "Module 1: Basics", "target_marks": 10},
            {"id": "2", "name": "Module 2: Advanced", "target_marks": 10},
        ]
        # Faculty gave 14 marks to Module 1 and 6 marks to Module 2 (deviates by 40% from 10 marks target)
        questions_config = [
            {
                "question_number": 1,
                "attempt_rule": "attempt_all",
                "sub_questions": [
                    {"sub_letter": "A", "marks": 7, "module_id": "1"},
                    {"sub_letter": "B", "marks": 7, "module_id": "1"},
                    {"sub_letter": "C", "marks": 6, "module_id": "2"},
                ],
            }
        ]
        res = validate_paper_structure(
            {"total_marks": 20, "questions_config": questions_config},
            modules_config=modules_config,
        )
        # No blocking errors: total marks = 20, all sub-qs have marks & modules, both modules covered
        self.assertTrue(res["valid"])
        self.assertEqual(len(res["errors"]), 0)
        # But weightage warning is triggered:
        self.assertTrue(res["has_weightage_warning"])
        self.assertTrue(len(res["warnings"]) > 0)
        self.assertTrue(any("deviate by 40%" in w for w in res["warnings"]))

        # Verify target vs actual table has both modules with exact metrics
        t_vs_a = {row["module_id"]: row for row in res["target_vs_actual"]}
        self.assertEqual(t_vs_a["1"]["target_marks"], 10.0)
        self.assertEqual(t_vs_a["1"]["actual_marks"], 14.0)
        self.assertEqual(t_vs_a["1"]["deviation_pct"], 40.0)

        self.assertEqual(t_vs_a["2"]["target_marks"], 10.0)
        self.assertEqual(t_vs_a["2"]["actual_marks"], 6.0)
        self.assertEqual(t_vs_a["2"]["deviation_pct"], 40.0)

    def test_invalidation_detection_on_module_deletion(self):
        """Verify logic that detects affected sub-questions when a module is removed in back-navigation."""
        current_modules = [
            {"id": "1", "name": "Module 1: Networking"},
            {"id": "2", "name": "Module 2: Cryptography"},
            {"id": "3", "name": "Module 3: Cloud"},
        ]
        questions_config = [
            {
                "question_number": 1,
                "sub_questions": [
                    {"sub_letter": "A", "module_id": "1"},
                    {"sub_letter": "B", "module_id": "2"},
                ],
            },
            {
                "question_number": 2,
                "sub_questions": [
                    {"sub_letter": "A", "module_id": "2"},
                    {"sub_letter": "B", "module_id": "3"},
                ],
            },
        ]

        # Faculty goes back to Step 2 and removes Module 2
        removed_module_id = "2"
        affected_subquestions = []
        for q in questions_config:
            q_num = q["question_number"]
            for sq in q.get("sub_questions", []):
                if sq.get("module_id") == removed_module_id:
                    affected_subquestions.append(f"Q{q_num}({sq.get('sub_letter')})")

        self.assertEqual(affected_subquestions, ["Q1(B)", "Q2(A)"])

    def test_docx_export_header_filled_with_paper_details(self):
        """Verify that templates/question_paper_format.docx is filled with exact paper details."""
        paper_data = {
            "exam_type": "MSE-2",
            "exam_name": "Mid Semester Assessment – 2",
            "exam_date": "15/11/2026",
            "duration": "90 min",
            "total_marks": 30,
            "course_name": "Cloud Computing Infrastructure",
            "course_code": "CS702",
            "semester": "VII",
            "department": "INFT",
            "questions": [
                {
                    "question_number": 1,
                    "choice_rule": "Solve any two (5 marks each)",
                    "sub_letter": "A",
                    "question_text": "Examine the hypervisor lifecycle under memory overcommit constraints.",
                    "co_mapped": "CO1",
                },
                {
                    "question_number": 1,
                    "choice_rule": "Solve any two (5 marks each)",
                    "sub_letter": "B",
                    "question_text": "Analyze the consistency latency trade-offs in distributed object storage.",
                    "co_mapped": "CO2",
                },
            ],
            "course_outcomes": [
                {"co_id": "CO1", "statement": "Analyze cloud resource allocation."},
                {"co_id": "CO2", "statement": "Evaluate distributed object stores."},
            ],
        }

        out_file = Path(self.temp_dir) / "test_out_qp.docx"
        fill_question_paper_template(paper_data, out_file)
        self.assertTrue(out_file.exists())

        # Inspect generated docx
        doc = docx.Document(str(out_file))
        p1 = doc.paragraphs[1].text
        self.assertIn("Semester VII – INFT - Mid Semester Assessment – 2", p1)

        t0 = doc.tables[0]
        self.assertIn("Date: 15/11/2026", t0.rows[0].cells[0].text)
        self.assertIn("Cloud Computing Infrastructure", t0.rows[0].cells[1].text)
        self.assertIn("CS702", t0.rows[0].cells[2].text)
        self.assertIn("30 Marks / 90 min", t0.rows[0].cells[3].text)


if __name__ == "__main__":
    unittest.main()
