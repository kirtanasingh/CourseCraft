import os
import sys
import unittest
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

import docx
from app.services.generators.question_paper_generator import fill_question_paper_template
from app.services.question_paper_service import validate_paper_structure
from app.services.generators.base_generator import unique_cells

OUTPUT_DIR = Path("storage/test_outputs")
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


class TestDynamicQuestionPaper(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.course_outcomes = [
            {"co_id": "CO1", "statement": "Understand fundamental principles and algorithms of distributed systems."},
            {"co_id": "CO2", "statement": "Apply synchronization and consensus protocols in distributed architectures."},
            {"co_id": "CO3", "statement": "Analyze fault-tolerant replication and consistency trade-offs."},
            {"co_id": "CO4", "statement": "Design scalable cloud microservice patterns and message brokers."},
            {"co_id": "CO5", "statement": "Evaluate performance and security metrics of distributed databases."},
            {"co_id": "CO6", "statement": "Develop end-to-end resilient distributed enterprise solutions."},
        ]

    def test_01_structure_1_mse2_2_questions(self):
        """Structure 1: MSE-2 with 2 Questions (20 marks)."""
        paper_data = {
            "course_name": "Distributed Systems",
            "course_code": "CS701",
            "department": "INFT",
            "semester": "VII",
            "exam_type": "MSE-2",
            "exam_date": "10/11/2026",
            "duration": "45 min",
            "total_marks": 20,
            "course_outcomes": self.course_outcomes,
            "questions": [
                # Q1: 3 sub-questions
                {"question_number": 1, "sub_letter": "A", "choice_rule": "Solve any two (5 marks each)", "question_text": "Explain Lamport Logical Clocks with an example.", "co_mapped": "CO1", "marks": 5},
                {"question_number": 1, "sub_letter": "B", "choice_rule": "Solve any two (5 marks each)", "question_text": "Differentiate between Chandy-Lamport snapshot algorithm and vector timestamps.", "co_mapped": "CO2", "marks": 5},
                {"question_number": 1, "sub_letter": "C", "choice_rule": "Solve any two (5 marks each)", "question_text": "Analyze why causal ordering cannot guarantee total ordering in distributed networks.", "co_mapped": "CO2", "marks": 5},
                # Q2: 2 sub-questions
                {"question_number": 2, "sub_letter": "A", "choice_rule": "Solve any one (10 marks each)", "question_text": "Design a Paxos-based distributed consensus protocol for high-throughput leader election.", "co_mapped": "CO3", "marks": 10},
                {"question_number": 2, "sub_letter": "B", "choice_rule": "Solve any one (10 marks each)", "question_text": "Evaluate Raft consensus leader election and log replication under network partition conditions.", "co_mapped": "CO4", "marks": 10},
            ],
        }

        out_path = OUTPUT_DIR / "test_qp_structure_1_mse2.docx"
        fill_question_paper_template(paper_data, out_path)
        self.assertTrue(out_path.exists())

        doc = docx.Document(str(out_path))
        t1 = doc.tables[1]
        # Q1 header (1) + 3 subqs (3) + spacer (1) + Q2 header (1) + 2 subqs (2) = 8 rows
        self.assertEqual(len(t1.rows), 8)

        # Check Q1 Header
        u0 = unique_cells(t1.rows[0])
        self.assertEqual(u0[0].text, "1")
        self.assertIn("Solve any two", u0[1].text)
        self.assertEqual(u0[2].text, "COs")

        # Check Q2 Header
        u4 = unique_cells(t1.rows[4])  # spacer
        u5 = unique_cells(t1.rows[5])  # Q2 header
        self.assertEqual(u5[0].text, "2")
        self.assertIn("Solve any one", u5[1].text)

        # Check Table 2 (CO Statements): used COs are CO1, CO2, CO3, CO4 -> 4 rows
        t2 = doc.tables[2]
        self.assertEqual(len(t2.rows), 4)
        cos_in_t2 = [t2.rows[i].cells[0].text for i in range(len(t2.rows))]
        self.assertEqual(cos_in_t2, ["CO1", "CO2", "CO3", "CO4"])

    def test_02_structure_2_3_questions_30_marks(self):
        """Structure 2: Mid-term with 3 Questions (30 marks)."""
        paper_data = {
            "course_name": "Distributed Systems",
            "course_code": "CS701",
            "department": "INFT",
            "semester": "VII",
            "exam_type": "MSE-30",
            "exam_date": "15/11/2026",
            "duration": "60 min",
            "total_marks": 30,
            "course_outcomes": self.course_outcomes,
            "questions": [
                # Q1: 3 sub-questions (5m each)
                {"question_number": 1, "sub_letter": "A", "choice_rule": "Solve any two (5 marks each)", "question_text": "Explain distributed snapshot algorithms.", "co_mapped": "CO1", "marks": 5},
                {"question_number": 1, "sub_letter": "B", "choice_rule": "Solve any two (5 marks each)", "question_text": "Analyze NTP clock synchronization.", "co_mapped": "CO2", "marks": 5},
                {"question_number": 1, "sub_letter": "C", "choice_rule": "Solve any two (5 marks each)", "question_text": "Compare Berkeley and Cristian algorithms.", "co_mapped": "CO2", "marks": 5},
                # Q2: 2 sub-questions (5m each)
                {"question_number": 2, "sub_letter": "A", "choice_rule": "Solve all questions (5 marks each)", "question_text": "Explain two-phase commit protocol.", "co_mapped": "CO3", "marks": 5},
                {"question_number": 2, "sub_letter": "B", "choice_rule": "Solve all questions (5 marks each)", "question_text": "Analyze 3PC non-blocking properties.", "co_mapped": "CO3", "marks": 5},
                # Q3: 2 sub-questions (10m each)
                {"question_number": 3, "sub_letter": "A", "choice_rule": "Solve any one (10 marks each)", "question_text": "Design a resilient distributed KV-store using Dynamo model.", "co_mapped": "CO4", "marks": 10},
                {"question_number": 3, "sub_letter": "B", "choice_rule": "Solve any one (10 marks each)", "question_text": "Evaluate Raft cluster failover semantics under Byzantine failures.", "co_mapped": "CO5", "marks": 10},
            ],
        }

        out_path = OUTPUT_DIR / "test_qp_structure_2_3q.docx"
        fill_question_paper_template(paper_data, out_path)
        self.assertTrue(out_path.exists())

        doc = docx.Document(str(out_path))
        t1 = doc.tables[1]
        # Q1 (1 header + 3 sub) + spacer + Q2 (1 header + 2 sub) + spacer + Q3 (1 header + 2 sub)
        # = 4 + 1 + 3 + 1 + 3 = 12 rows
        self.assertEqual(len(t1.rows), 12)

        # Check Q3 Header
        u_q3 = unique_cells(t1.rows[9])
        self.assertEqual(u_q3[0].text, "3")
        self.assertIn("Solve any one", u_q3[1].text)

        # Check Table 2 (COs): CO1, CO2, CO3, CO4, CO5 -> 5 rows
        t2 = doc.tables[2]
        self.assertEqual(len(t2.rows), 5)

    def test_03_structure_3_ese_5_questions_60_marks(self):
        """Structure 3: ESE 60 Marks with 5 Questions."""
        questions = []
        # Q1-Q4: 2 sub-questions each (Solve 1 of 2 @ 10m = 10m each)
        for q_num in range(1, 5):
            co = f"CO{q_num}"
            questions.append({"question_number": q_num, "sub_letter": "A", "choice_rule": "Solve any one (10 marks each)", "question_text": f"Question {q_num}A Comprehensive analysis on {co}.", "co_mapped": co, "marks": 10})
            questions.append({"question_number": q_num, "sub_letter": "B", "choice_rule": "Solve any one (10 marks each)", "question_text": f"Question {q_num}B System design on {co}.", "co_mapped": co, "marks": 10})

        # Q5: 3 sub-questions (Solve 2 of 3 @ 10m = 20m)
        questions.append({"question_number": 5, "sub_letter": "A", "choice_rule": "Solve any two (10 marks each)", "question_text": "Question 5A Advanced case study on CO5.", "co_mapped": "CO5", "marks": 10})
        questions.append({"question_number": 5, "sub_letter": "B", "choice_rule": "Solve any two (10 marks each)", "question_text": "Question 5B Production design on CO6.", "co_mapped": "CO6", "marks": 10})
        questions.append({"question_number": 5, "sub_letter": "C", "choice_rule": "Solve any two (10 marks each)", "question_text": "Question 5C Scalability audit on CO6.", "co_mapped": "CO6", "marks": 10})

        paper_data = {
            "course_name": "Distributed Systems",
            "course_code": "CS701",
            "department": "INFT",
            "semester": "VII",
            "exam_type": "ESE",
            "exam_date": "20/12/2026",
            "duration": "180 min",
            "total_marks": 60,
            "course_outcomes": self.course_outcomes,
            "questions": questions,
        }

        out_path = OUTPUT_DIR / "test_qp_structure_3_ese.docx"
        fill_question_paper_template(paper_data, out_path)
        self.assertTrue(out_path.exists())

        doc = docx.Document(str(out_path))
        t1 = doc.tables[1]
        # Q1-Q4: 4 * (1 header + 2 sub) = 12
        # Q5: 1 header + 3 sub = 4
        # 4 spacers between the 5 questions = 4
        # Total rows = 12 + 4 + 4 = 20 rows
        self.assertEqual(len(t1.rows), 20)

        # Check Table 2: All 6 COs used -> 6 rows
        t2 = doc.tables[2]
        self.assertEqual(len(t2.rows), 6)
        cos_in_t2 = [t2.rows[i].cells[0].text for i in range(len(t2.rows))]
        self.assertEqual(cos_in_t2, ["CO1", "CO2", "CO3", "CO4", "CO5", "CO6"])

    def test_04_live_marks_validation(self):
        """Validates structure calculations and marks mismatch warnings."""
        # Config where attempted marks (15) != total marks (20)
        invalid_cfg = {
            "total_marks": 20,
            "questions_config": [
                {
                    "question_number": 1,
                    "marks_per_subquestion": 5,
                    "num_attempt": 1,  # 1 * 5 = 5
                    "sub_questions": [{"category": "30% From Assignments"}, {"category": "40% Other than Assignments & Advanced"}],
                },
                {
                    "question_number": 2,
                    "marks_per_subquestion": 10,
                    "num_attempt": 1,  # 1 * 10 = 10 -> Total 15 != 20
                    "sub_questions": [{"category": "30% GATE / Thought Provoking"}],
                },
            ],
        }
        res = validate_paper_structure(invalid_cfg)
        self.assertFalse(res["valid"])
        self.assertIn("do not match total marks", res["errors"][0])
        self.assertEqual(res["computed_attempted_marks"], 15)


if __name__ == "__main__":
    unittest.main()
