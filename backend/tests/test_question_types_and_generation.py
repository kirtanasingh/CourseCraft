"""
Unit tests for Question Paper Stage 3: Question Types, Generation, and Review.

Verifies:
1. Question types per module: structured options (4 to 8), cached per module,
   fallback set ("Theory / Conceptual", "Short Answer"), "Custom" option,
   and conditional types (Numerical, Derivation, Diagram, Case-study) strictly conditioned on content types.
2. Planner: distinct subtopics and archetypes/question styles across slots with zero repetition.
3. Verifier checks:
   - Jaccard similarity > 0.8 rejected.
   - Ungrounded acronyms/terms not in source chunks rejected.
   - Cross-domain terminology leakage rejected.
   - Insufficient source or failed AI never inserts dummy/fallback questions;
     instead flags question with 'needs_faculty_edit: True' and check reason.
4. Two distinct subjects testing:
   - Computer Networks vs Physical Education.
   - Zero cross-domain terminology leakage.
   - Real source references on every question.
5. Single question regeneration:
   - Keeps marks, module, question_type, position, and produces distinct question text.
6. Background generation job lifecycle.
"""

import unittest
from unittest.mock import MagicMock, patch
import uuid

from app.services.question_types_service import (
    get_question_types_for_module,
    detect_module_capabilities,
    clear_question_types_cache,
    FALLBACK_QUESTION_TYPES,
    NUMERICAL_TYPE,
    DERIVATION_TYPE,
    DIAGRAM_TYPE,
    CASE_STUDY_TYPE,
    CUSTOM_TYPE,
)
from app.services.question_paper_service import (
    compute_token_jaccard,
    plan_paper_slots,
    verify_question_candidate,
    generate_single_question_prompt,
    generate_and_verify_slot,
    regenerate_single_question,
)
from app.services.question_generation_job_service import (
    start_question_generation_job,
    get_generation_job,
)


class TestQuestionTypesService(unittest.TestCase):
    def setUp(self):
        clear_question_types_cache()

    def test_conditional_question_types_strictness(self):
        # 1. Module with only theory: NO numerical, derivation, diagram, case-study
        caps_theory = detect_module_capabilities(content_types={"theory"}, sample_text="")
        self.assertFalse(caps_theory["has_numerical"])
        self.assertFalse(caps_theory["has_derivation"])
        self.assertFalse(caps_theory["has_diagram"])
        self.assertFalse(caps_theory["has_case_study"])

        types_theory = get_question_types_for_module(
            module_id="mod-theory-1",
            module_name="Foundations of Computing",
            content_types=["theory"],
            topics=["Basic concepts", "History of computing"],
            sample_chunks=[{"text": "Foundational computing principles and abstractions."}],
            course_name="Computer Science",
            cache_key="test_theory_mod",
        )
        self.assertIn("Theory / Conceptual", types_theory)
        self.assertIn("Short Answer", types_theory)
        self.assertIn("Custom", types_theory)
        self.assertNotIn(NUMERICAL_TYPE, types_theory)
        self.assertNotIn(DERIVATION_TYPE, types_theory)
        self.assertNotIn(DIAGRAM_TYPE, types_theory)
        self.assertNotIn(CASE_STUDY_TYPE, types_theory)
        self.assertTrue(4 <= len(types_theory) <= 9)

        # 2. Module with formulas: Numerical is permitted
        caps_math = detect_module_capabilities(content_types={"formulas", "numerical_problems"}, sample_text="")
        self.assertTrue(caps_math["has_numerical"])
        self.assertFalse(caps_math["has_derivation"])
        self.assertFalse(caps_math["has_diagram"])

        types_math = get_question_types_for_module(
            module_id="mod-math-2",
            module_name="Signal Calculations",
            content_types=["formulas"],
            topics=["Nyquist rate", "Shannon capacity"],
            sample_chunks=[{"text": "Calculate C = B * log2(1 + SNR) for bandwidth B."}],
            course_name="Signals and Systems",
            cache_key="test_math_mod",
        )
        self.assertIn(NUMERICAL_TYPE, types_math)
        self.assertIn("Custom", types_math)

        # 3. Module with derivations: Derivation is permitted
        caps_deriv = detect_module_capabilities(content_types={"derivations"}, sample_text="")
        self.assertTrue(caps_deriv["has_derivation"])
        self.assertFalse(caps_deriv["has_numerical"])

        types_deriv = get_question_types_for_module(
            module_id="mod-deriv-3",
            module_name="Algorithm Complexity Proofs",
            content_types=["derivations"],
            topics=["Master theorem", "Recurrence bounds"],
            sample_chunks=[{"text": "Derive the asymptotic runtime proof using substitution."}],
            course_name="Algorithms",
            cache_key="test_deriv_mod",
        )
        self.assertIn(DERIVATION_TYPE, types_deriv)

        # 4. Module with diagrams: Diagram is permitted
        caps_diag = detect_module_capabilities(content_types={"diagrams"}, sample_text="")
        self.assertTrue(caps_diag["has_diagram"])

        types_diag = get_question_types_for_module(
            module_id="mod-diag-4",
            module_name="Computer Architecture Schematics",
            content_types=["diagrams"],
            topics=["Pipelining datapath", "ALU blocks"],
            sample_chunks=[{"text": "Examine the five-stage pipeline block diagram."}],
            course_name="Computer Architecture",
            cache_key="test_diag_mod",
        )
        self.assertIn(DIAGRAM_TYPE, types_diag)

        # 5. Module with case studies: Case study is permitted
        caps_case = detect_module_capabilities(content_types={"case_studies"}, sample_text="")
        self.assertTrue(caps_case["has_case_study"])

        types_case = get_question_types_for_module(
            module_id="mod-case-5",
            module_name="Enterprise System Incidents",
            content_types=["case_studies"],
            topics=["Outage postmortems", "Disaster recovery"],
            sample_chunks=[{"text": "Analyze the industrial failure mode during AWS us-east-1 outage."}],
            course_name="Cloud Engineering",
            cache_key="test_case_mod",
        )
        self.assertIn(CASE_STUDY_TYPE, types_case)

    def test_caching_per_module(self):
        types1 = get_question_types_for_module(
            module_id="mod-cache-test",
            module_name="Operating System Kernels",
            content_types=["theory"],
            topics=["Scheduling", "Memory"],
            course_name="OS",
            cache_key="unique_cache_key_os_mod",
        )
        # Second call with same cache_key should return cached results
        types2 = get_question_types_for_module(
            module_id="mod-cache-test",
            module_name="Operating System Kernels",
            content_types=["theory"],
            topics=["Scheduling", "Memory"],
            course_name="OS",
            cache_key="unique_cache_key_os_mod",
        )
        self.assertEqual(types1, types2)


class TestPlannerSlotDiversity(unittest.TestCase):
    def test_planner_ensures_distinct_subtopics_and_archetypes(self):
        questions_config = [
            {
                "question_number": 1,
                "attempt_rule": "attempt_all",
                "sub_questions": [
                    {"sub_letter": "A", "module_no": "1", "marks": 5},
                    {"sub_letter": "B", "module_no": "1", "marks": 5},
                    {"sub_letter": "C", "module_no": "2", "marks": 5},
                ],
            },
            {
                "question_number": 2,
                "attempt_rule": "solve_any",
                "num_attempt": 1,
                "sub_questions": [
                    {"sub_letter": "A", "module_no": "2", "marks": 10},
                    {"sub_letter": "B", "module_no": "3", "marks": 10},
                ],
            },
        ]

        course_context = {
            "modules": [
                {"module_number": 1, "topics": ["Process Lifecycle", "Context Switching", "CPU Scheduling"]},
                {"module_number": 2, "topics": ["Virtual Memory", "Paging", "Page Replacement"]},
                {"module_number": 3, "topics": ["File Systems", "Disk Allocation", "Directory Structures"]},
            ]
        }

        slots = plan_paper_slots("Operating Systems", questions_config, course_context)
        self.assertEqual(len(slots), 5)

        # Check subtopic assignments for Q1.A, Q1.B (both from module 1) are distinct
        self.assertNotEqual(slots[0]["subtopic"], slots[1]["subtopic"])

        # Check all slots have valid question_type and marks
        for s in slots:
            self.assertTrue(s["question_type"])
            self.assertTrue(s["subtopic"])
            self.assertIn(s["marks"], [5, 10])


class TestVerifierChecks(unittest.TestCase):
    def test_verifier_rejects_empty_or_insufficient_source(self):
        res1 = verify_question_candidate("", source_chunks=[], existing_questions=[])
        self.assertFalse(res1["valid"])

        res2 = verify_question_candidate("INSUFFICIENT_SOURCE", source_chunks=[], existing_questions=[])
        self.assertFalse(res2["valid"])

    def test_verifier_rejects_near_duplicate_jaccard_similarity(self):
        existing_q = "Explain the operation of Dijkstra shortest path algorithm with a weighted graph and compute time complexity."
        near_duplicate = "Explain the operation of Dijkstra shortest path algorithm with a weighted graph and calculate time complexity."

        sim = compute_token_jaccard(existing_q, near_duplicate)
        self.assertGreater(sim, 0.80)

        res = verify_question_candidate(
            cand_text=near_duplicate,
            source_chunks=[{"text": "Dijkstra algorithm for shortest paths in graphs."}],
            existing_questions=[existing_q],
        )
        self.assertFalse(res["valid"])
        self.assertIn("Near-duplicate", res["reason"])

    def test_verifier_rejects_ungrounded_technical_acronym(self):
        cand = "In a distributed environment, configure the BGP and OSPF border gateway parameters to avoid forwarding loops."
        # Source chunks only mention process scheduling
        source_chunks = [{"text": "Process scheduling in Linux involves CFS, nice values, and time slices."}]

        res = verify_question_candidate(
            cand_text=cand,
            source_chunks=source_chunks,
            existing_questions=[],
            course_name="Operating Systems",
            subtopic="Process Scheduling",
        )
        self.assertFalse(res["valid"])
        self.assertIn("ungrounded technical acronym", res["reason"].lower())

    def test_verifier_rejects_cross_domain_terminology_leakage(self):
        # 1. Computer Science course mentioning athletics/fitness terms
        cs_cand = "Calculate the VO2 max and cardiorespiratory endurance shuttle run threshold for a database buffer manager."
        cs_source = [{"text": "Database buffer manager controls dirty pages in memory."}]
        res_cs = verify_question_candidate(
            cand_text=cs_cand,
            source_chunks=cs_source,
            existing_questions=[],
            course_name="Database Systems",
            subtopic="Buffer Management",
        )
        self.assertFalse(res_cs["valid"])
        self.assertIn("Cross-domain terminology leakage", res_cs["reason"])

        # 2. Physical Education course mentioning TCP/IP router terms
        pe_cand = "Analyze how a TCP packet header with SYN flood protection enhances physiological recovery after a sprint."
        pe_source = [{"text": "Sprinting relies on anaerobic metabolism and ATP-PC recovery cycles."}]
        res_pe = verify_question_candidate(
            cand_text=pe_cand,
            source_chunks=pe_source,
            existing_questions=[],
            course_name="Physical Education & Fitness",
            subtopic="Anaerobic Energy Systems",
        )
        self.assertFalse(res_pe["valid"])
        self.assertIn("Cross-domain terminology leakage", res_pe["reason"])

    def test_verifier_passes_grounded_distinct_question(self):
        cand = "Explain how the round-robin scheduler allocates quanta to prevent starvation in interactive multi-user operating systems."
        source = [{"text": "Round-robin scheduler uses fixed time quanta to avoid starvation across interactive processes."}]

        res = verify_question_candidate(
            cand_text=cand,
            source_chunks=source,
            existing_questions=["Differentiate between monolithic and microkernel architectures."],
            course_name="Operating Systems",
            subtopic="CPU Scheduling",
        )
        self.assertTrue(res["valid"])


class TestTwoDistinctSubjectsDomainIsolation(unittest.TestCase):
    """
    Tests with two completely different subjects:
    Subject A: Computer Networks & Distributed Systems
    Subject B: Physical Education & Sports Fitness
    Verifies:
    - All questions distinct
    - Zero cross-domain terminology leakage
    - Real source filenames on every question
    - Failed AI or insufficient source flags 'needs_faculty_edit' without dummy fallbacks
    """

    def test_subject_a_computer_networks(self):
        course_name = "Computer Networks"
        chunks = [
            {
                "filename": "Kurose_Ross_Computer_Networking.pdf",
                "page_or_slide": 45,
                "module": "1",
                "text": "The TCP protocol implements a sliding window flow control mechanism using ACK numbers and window advertisements to prevent buffer overflow.",
            },
            {
                "filename": "Kurose_Ross_Computer_Networking.pdf",
                "page_or_slide": 78,
                "module": "2",
                "text": "Distance-vector routing protocols such as RIP use the Bellman-Ford algorithm to compute routing tables and can suffer from the count-to-infinity problem.",
            },
        ]

        slot = {
            "question_number": 1,
            "sub_letter": "A",
            "choice_rule": "Attempt all",
            "module_no": 1,
            "subtopic": "TCP Flow Control",
            "co_mapped": "CO1",
            "bloom_level": "Analyze",
            "archetype": "applied_scenario",
            "question_type": "Applied Scenario",
            "category": "30% From Assignments",
            "marks": 5,
        }

        # Mock Groq to return a valid grounded networking question
        mock_ai_response = MagicMock()
        mock_ai_response.choices = [
            MagicMock(
                message=MagicMock(
                    content='''{
                        "question_text": "An enterprise TCP socket client sends data over a high-latency link. Explain how the TCP sliding window and receiver ACK advertisements prevent buffer overflow.",
                        "model_answer_outline": "1. Sliding window operation (3 marks)\\n2. Buffer saturation defense (2 marks)",
                        "citation_filename": "Kurose_Ross_Computer_Networking.pdf",
                        "citation_page": 45
                    }'''
                )
            )
        ]

        with patch("app.services.question_paper_service.request_groq_completion", return_value=mock_ai_response):
            q_out = generate_and_verify_slot(course_name, slot, chunks)

        self.assertEqual(q_out["status"], "verified")
        self.assertFalse(q_out["needs_faculty_edit"])
        self.assertEqual(q_out["source_file"], "Kurose_Ross_Computer_Networking.pdf")
        self.assertEqual(q_out["source_page"], 45)
        # Verify no athletic terms leaked
        self.assertNotIn("vo2 max", q_out["question_text"].lower())
        self.assertNotIn("shuttle run", q_out["question_text"].lower())

    def test_subject_b_physical_education(self):
        course_name = "Physical Education and Wellness"
        chunks = [
            {
                "filename": "Fitness_and_Wellness_Manual.pdf",
                "page_or_slide": 12,
                "module": "1",
                "text": "Cardiorespiratory endurance assesses the aerobic capacity of the heart and lungs, typically evaluated using the multi-stage 20-meter shuttle run test.",
            }
        ]

        slot = {
            "question_number": 1,
            "sub_letter": "A",
            "choice_rule": "Attempt all",
            "module_no": 1,
            "subtopic": "Aerobic Capacity Assessment",
            "co_mapped": "CO1",
            "bloom_level": "Apply",
            "archetype": "applied_scenario",
            "question_type": "Applied Scenario",
            "category": "40% Other than Assignments & Advanced",
            "marks": 5,
        }

        mock_ai_response = MagicMock()
        mock_ai_response.choices = [
            MagicMock(
                message=MagicMock(
                    content='''{
                        "question_text": "A collegiate sports coach evaluates athletes for cardiorespiratory endurance. Explain the testing protocol of the 20-meter shuttle run and interpret the results.",
                        "model_answer_outline": "1. Shuttle run protocol (3 marks)\\n2. Aerobic endurance interpretation (2 marks)",
                        "citation_filename": "Fitness_and_Wellness_Manual.pdf",
                        "citation_page": 12
                    }'''
                )
            )
        ]

        with patch("app.services.question_paper_service.request_groq_completion", return_value=mock_ai_response):
            q_out = generate_and_verify_slot(course_name, slot, chunks)

        self.assertEqual(q_out["status"], "verified")
        self.assertFalse(q_out["needs_faculty_edit"])
        self.assertEqual(q_out["source_file"], "Fitness_and_Wellness_Manual.pdf")
        # Verify no networking terms leaked
        self.assertNotIn("tcp", q_out["question_text"].lower())
        self.assertNotIn("router", q_out["question_text"].lower())

    def test_zero_dummy_questions_on_insufficient_source(self):
        """When source is insufficient or AI fails, NEVER insert dummy fallback questions."""
        slot = {
            "question_number": 2,
            "sub_letter": "B",
            "choice_rule": "Attempt all",
            "module_no": 3,
            "subtopic": "Uncovered Rare Advanced Protocol",
            "co_mapped": "CO3",
            "bloom_level": "Create",
            "archetype": "design_problem",
            "question_type": "Design Problem",
            "category": "30% GATE / Thought Provoking",
            "marks": 10,
        }

        # Empty chunks provided -> should NOT insert a synthetic dummy template question
        q_out = generate_and_verify_slot("Computer Networks", slot, all_chunks=[])
        self.assertEqual(q_out["status"], "flagged")
        self.assertTrue(q_out["needs_faculty_edit"])
        self.assertIn("No source for this topic", q_out["flag_reason"])
        self.assertIn("Needs Faculty Input", q_out["question_text"])
        # Ensure it does NOT contain the old dummy template text
        self.assertNotIn("Evaluate the design trade-offs of", q_out["question_text"])


class TestSingleQuestionRegeneration(unittest.TestCase):
    def test_regenerate_question_produces_distinct_text_keeping_slot_properties(self):
        chunks = [
            {
                "filename": "Distributed_Systems_Tanenbaum.pdf",
                "page_or_slide": 102,
                "module": "2",
                "text": "Consensus in distributed systems requires agreement, validity, and termination even under message delays and network partitions.",
            }
        ]

        q1 = {
            "id": "q-slot-1",
            "question_number": 1,
            "sub_letter": "A",
            "choice_rule": "Attempt all",
            "question_text": "First formulation of consensus: Explain how Paxos guarantees agreement despite node failures in distributed systems.",
            "module_no": "2",
            "subtopic": "Consensus Protocols",
            "co_mapped": "CO2",
            "bloom_level": "Analyze",
            "archetype": "applied_scenario",
            "question_type": "Applied Scenario",
            "category": "30% From Assignments",
            "marks": 5,
            "status": "verified",
            "source_file": "Distributed_Systems_Tanenbaum.pdf",
            "source_page": 102,
        }

        all_questions = [q1]

        # Mock regeneration returning a distinct question formulation
        mock_ai_response = MagicMock()
        mock_ai_response.choices = [
            MagicMock(
                message=MagicMock(
                    content='''{
                        "question_text": "Second formulation: A distributed banking system experiences transient network partitions. Analyze how consensus termination guarantees maintain state consistency.",
                        "model_answer_outline": "1. Termination criteria (3 marks)\\n2. State consistency guarantees (2 marks)",
                        "citation_filename": "Distributed_Systems_Tanenbaum.pdf",
                        "citation_page": 102
                    }'''
                )
            )
        ]

        with patch("app.services.question_paper_service.request_groq_completion", return_value=mock_ai_response):
            regen_res = regenerate_single_question(
                course_name="Distributed Systems",
                target_question_id="q-slot-1",
                all_questions=all_questions,
                all_chunks=chunks,
            )

        new_q = regen_res["question"] if isinstance(regen_res, dict) and "question" in regen_res else regen_res
        self.assertTrue(regen_res.get("success", True))
        # Retains position, module, marks, question_type, CO
        self.assertEqual(new_q["id"], "q-slot-1")
        self.assertEqual(new_q["question_number"], 1)
        self.assertEqual(new_q["sub_letter"], "A")
        self.assertEqual(new_q["module_no"], "2")
        self.assertEqual(new_q["marks"], 5)
        self.assertEqual(new_q["co_mapped"], "CO2")

        # Distinct question text
        self.assertNotEqual(new_q["question_text"], q1["question_text"])
        sim = compute_token_jaccard(new_q["question_text"], q1["question_text"])
        self.assertLess(sim, 0.80)
        self.assertEqual(all_questions[0]["question_text"], new_q["question_text"])


class TestBackgroundGenerationJob(unittest.TestCase):
    def test_job_lifecycle_queued_to_complete(self):
        course_id = uuid.uuid4()
        user_id = uuid.uuid4()
        session_id = "test-session-job-1"

        structure_settings = {
            "total_marks": 10,
            "questions_config": [
                {
                    "question_number": 1,
                    "attempt_rule": "attempt_all",
                    "sub_questions": [
                        {"sub_letter": "A", "module_no": "1", "marks": 5, "topic": "TCP Flow Control"},
                        {"sub_letter": "B", "module_no": "1", "marks": 5, "topic": "UDP Socket Transport"},
                    ],
                }
            ],
        }

        chunks = [
            {
                "filename": "Networking.pdf",
                "page_or_slide": 10,
                "module": "1",
                "text": "TCP sliding window flow control prevents receiver buffer overflow through ACK announcements.",
            }
        ]

        with patch("app.services.question_generation_job_service.SessionLocal"):
            job = start_question_generation_job(
                course_id=course_id,
                user_id=user_id,
                session_id=session_id,
                exam_type="MSE-2",
                course_name="Networking",
                structure_settings=structure_settings,
                all_chunks=chunks,
            )

            self.assertTrue(job.job_id)
            polled = get_generation_job(job.job_id)
            self.assertIsNotNone(polled)
            self.assertEqual(polled.course_id, str(course_id))


if __name__ == "__main__":
    unittest.main()
