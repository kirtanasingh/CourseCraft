import os
import sys
import unittest
from pathlib import Path

# Ensure backend is on sys.path
BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from app.services.question_paper_service import (
    generate_questions_for_paper,
    compute_token_jaccard,
    plan_paper_slots,
)


class TestQuestionPaperDiversity(unittest.TestCase):
    def setUp(self):
        self.context_dwm = {
            "course": {
                "course_name": "Data Warehousing and Mining",
                "course_code": "DWM301",
                "semester": "V",
                "faculty_name": "Prof. Data Expert",
            },
            "course_outcomes": [
                {"co_id": "CO1", "statement": "Explain the architectural components and multidimensional models of a data warehouse."},
                {"co_id": "CO2", "statement": "Apply data cleaning, integration, transformation, and reduction techniques on noisy data."},
                {"co_id": "CO3", "statement": "Extract frequent itemsets and generate strong association rules using Apriori and FP-Growth."},
                {"co_id": "CO4", "statement": "Construct classification models using decision trees, Bayesian classifiers, and support vector machines."},
                {"co_id": "CO5", "statement": "Evaluate clustering partitions using k-means, hierarchical clustering, and DBSCAN algorithms."},
                {"co_id": "CO6", "statement": "Formulate advanced mining workflows for text, graph, and web data streams."},
            ],
            "modules": [
                {"title": "Introduction to Data Warehousing & Architecture", "hours": 6, "content": "Data warehouse definition, operational database systems vs data warehouses, multi-tier architecture, ETL process, enterprise warehouse, data mart, metadata repository."},
                {"title": "Multidimensional Data Models and OLAP", "hours": 6, "content": "Multidimensional data model, star schema, snowflake schema, fact constellation, measures, OLAP operations (roll-up, drill-down, slice, dice, pivot), ROLAP, MOLAP, HOLAP."},
                {"title": "Data Preprocessing and Reduction", "hours": 6, "content": "Data quality, data cleaning, data integration, data reduction (PCA, attribute subset selection), data transformation and discretization."},
                {"title": "Mining Frequent Patterns and Associations", "hours": 6, "content": "Market basket analysis, support and confidence metrics, Apriori algorithm, FP-Growth algorithm, rule generation, correlation analysis."},
                {"title": "Classification and Prediction", "hours": 6, "content": "Classification process, decision tree induction, Bayesian classification, Naive Bayes, rule-based classification, model evaluation metrics."},
                {"title": "Cluster Analysis and Advanced Mining", "hours": 6, "content": "Clustering requirements, distance measures, partitioning methods (k-means, k-medoids), hierarchical methods, density-based methods (DBSCAN), outlier detection."},
            ],
        }

        # Structure for 5 questions x 3 sub-questions = 15 total
        self.structure_15 = {
            "total_marks": 50,
            "questions_config": [
                {
                    "question_number": i + 1,
                    "choice_rule": "Solve any two (5 marks each)",
                    "marks_per_subquestion": 5,
                    "num_attempt": 2,
                    "sub_questions": [
                        {"sub_letter": "A", "module_no": str(i + 1)},
                        {"sub_letter": "B", "module_no": str((i + 1) % 6 + 1)},
                        {"sub_letter": "C", "module_no": str(i + 1)},
                    ],
                }
                for i in range(5)
            ],
        }

    def test_question_paper_diversity(self):
        questions = generate_questions_for_paper(
            course_name=self.context_dwm["course"]["course_name"],
            settings_dict=self.structure_15,
            all_chunks=[],
            course_context=self.context_dwm,
        )

        # 1. Total questions count
        self.assertEqual(len(questions), 15, "Must generate exactly 15 sub-questions for 5x3 configuration")

        # 2. All 15 question texts are distinct
        question_texts = [q["question_text"] for q in questions]
        self.assertEqual(len(set(question_texts)), 15, "All 15 question texts must be strictly distinct")

        # 3. Pairwise token similarity between any two questions is < 0.75
        max_similarity = 0.0
        worst_pair = None
        for i in range(len(question_texts)):
            for j in range(i + 1, len(question_texts)):
                sim = compute_token_jaccard(question_texts[i], question_texts[j])
                if sim > max_similarity:
                    max_similarity = sim
                    worst_pair = (i, j, sim)
                self.assertLess(
                    sim,
                    0.75,
                    f"Pairwise token similarity between Q{i+1} and Q{j+1} was {sim:.4f} >= 0.75\nQ{i+1}: {question_texts[i]}\nQ{j+1}: {question_texts[j]}"
                )

        print(f"Max pairwise token similarity across 105 pairs: {max_similarity:.4f} (well under 0.75 threshold)")

        # 4. At least 3 distinct Bloom levels are represented
        blooms = set(q.get("bloom_level") for q in questions)
        self.assertGreaterEqual(len(blooms), 3, f"At least 3 distinct Bloom levels required, found {blooms}")

        # 5. At least 3 distinct archetypes are represented
        archetypes = set(q.get("archetype") for q in questions)
        self.assertGreaterEqual(len(archetypes), 3, f"At least 3 distinct archetypes required, found {archetypes}")

        # 6. Subtopics span at least 4 different modules
        modules_covered = set(str(q.get("module_no")) for q in questions)
        self.assertGreaterEqual(len(modules_covered), 4, f"Subtopics must span at least 4 modules, found {modules_covered}")


if __name__ == "__main__":
    unittest.main()
