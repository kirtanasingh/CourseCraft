import copy
import json
import os
import re
import sys
import unittest
from pathlib import Path
from typing import Any, Dict, List, Set

# Insert backend directory
BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ["TESTING"] = "1"
os.environ["SKIP_LLM_HANDBOOK"] = "1"
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

import docx
from app.services.generators.aap_generator import fill_aap_template
from app.services.generators.handbook_generator import fill_handbook_template
from app.services.generators.detailed_syllabus_generator import fill_detailed_syllabus_template
from app.services.generators.audit_generator import fill_audit_template
from app.services.generators.question_paper_generator import fill_question_paper_template


INVENTORY_PATH = Path(__file__).resolve().parent / "template_sample_inventory.json"


def extract_all_docx_text(docx_path: Path) -> List[str]:
    """Extracts all text from paragraphs, tables, headers, and footers in a docx file."""
    doc = docx.Document(str(docx_path))
    texts = []
    for p in doc.paragraphs:
        if p.text:
            texts.append(p.text)
    for t in doc.tables:
        for r in t.rows:
            for c in r.cells:
                if c.text:
                    texts.append(c.text)
    for sec in doc.sections:
        for p in sec.header.paragraphs:
            if p.text:
                texts.append(p.text)
        for t in sec.header.tables:
            for r in t.rows:
                for c in r.cells:
                    if c.text:
                        texts.append(c.text)
        for p in sec.footer.paragraphs:
            if p.text:
                texts.append(p.text)
        for t in sec.footer.tables:
            for r in t.rows:
                for c in r.cells:
                    if c.text:
                        texts.append(c.text)
    return texts


class TestTemplateLeakScanner(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        assert INVENTORY_PATH.exists(), f"Inventory missing at {INVENTORY_PATH}"
        with open(INVENTORY_PATH, "r", encoding="utf-8") as f:
            cls.inventory = json.load(f)
        cls.banned_strings = [s.strip().lower() for s in cls.inventory.get("banned_sample_strings", []) if s.strip()]

        cls.out_base = Path(__file__).resolve().parent / "test_scanner_output"
        cls.out_base.mkdir(exist_ok=True)

        # 3 distinct test courses
        cls.course_configs = [
            {
                "id": "course_ml",
                "course_code": "ML005",
                "course_name": "Machine Learning",
                "semester": "5",
                "department": "Information Technology",
                "vertical": "Artificial Intelligence",
                "modules": [
                    {"module_no": 1, "title": "Introduction to Machine Learning", "hours": 6, "content": "Supervised, Unsupervised learning, Bias-Variance tradeoff."},
                    {"module_no": 2, "title": "Linear Regression and Classification", "hours": 6, "content": "Gradient descent, Logistic regression, Cost functions."},
                    {"module_no": 3, "title": "Tree Models and Ensemble Methods", "hours": 6, "content": "Decision trees, Random forests, Boosting algorithms."},
                    {"module_no": 4, "title": "Neural Networks and Deep Learning", "hours": 6, "content": "Perceptrons, Backpropagation, Activation functions."},
                    {"module_no": 5, "title": "Dimensionality Reduction and Clustering", "hours": 6, "content": "PCA, K-Means, Hierarchical clustering."},
                ],
                "course_outcomes": [
                    {"co_id": "CO1", "statement": "Explain the core concepts and workflows of machine learning models."},
                    {"co_id": "CO2", "statement": "Apply regression and classification algorithms to real-world datasets."},
                    {"co_id": "CO3", "statement": "Analyze ensemble methods and evaluate model performance metrics."},
                    {"co_id": "CO4", "statement": "Design and train deep neural network architectures."},
                    {"co_id": "CO5", "statement": "Implement unsupervised clustering and dimensionality reduction methods."},
                ],
                "other_course_tokens": ["Operating Systems", "OS003", "Physical Education", "PE1011"],
            },
            {
                "id": "course_os",
                "course_code": "OS003",
                "course_name": "Operating Systems",
                "semester": "VI",
                "department": "INFT",
                "vertical": "Systems Engineering",
                "modules": [
                    {"module_no": 1, "title": "Operating System Architecture", "hours": 6, "content": "Kernel structures, System calls, OS services."},
                    {"module_no": 2, "title": "Process Management and Scheduling", "hours": 6, "content": "PCB, CPU scheduling algorithms, Context switching."},
                    {"module_no": 3, "title": "Inter-Process Communication and Synchronization", "hours": 6, "content": "Semaphores, Mutex, Critical section problem, Deadlocks."},
                    {"module_no": 4, "title": "Memory Management", "hours": 6, "content": "Paging, Segmentation, Virtual memory, Page replacement."},
                    {"module_no": 5, "title": "Storage and File Systems", "hours": 6, "content": "File organization, Directory structures, Disk scheduling."},
                    {"module_no": 6, "title": "Security and Protection", "hours": 6, "content": "Access matrix, Protection domains, Authentication, Buffer overflow defenses."},
                ],
                "course_outcomes": [
                    {"co_id": "CO1", "statement": "Explain core operating system architectures and system call interfaces."},
                    {"co_id": "CO2", "statement": "Evaluate process scheduling algorithms and concurrency controls."},
                    {"co_id": "CO3", "statement": "Analyze deadlock handling mechanisms and IPC protocols."},
                    {"co_id": "CO4", "statement": "Design virtual memory management and page replacement schemes."},
                    {"co_id": "CO5", "statement": "Implement file system structures and disk allocation algorithms."},
                    {"co_id": "CO6", "statement": "Assess security mechanisms and protection domain enforcement."},
                ],
                "other_course_tokens": ["Machine Learning", "ML005", "Physical Education", "PE1011"],
            },
            {
                "id": "course_pe",
                "course_code": "PE1011",
                "course_name": "Physical Education and Sports",
                "semester": "I",
                "department": "Engineering",
                "vertical": "Life Skills and Wellness",
                "modules": [
                    {"module_no": 1, "title": "Foundations of Physical Fitness", "hours": 6, "content": "Components of physical fitness, Aerobic capacity, Body composition."},
                    {"module_no": 2, "title": "Nutrition and Sports Physiology", "hours": 6, "content": "Macro and micro nutrients, Hydration, Energy systems in exercise."},
                    {"module_no": 3, "title": "Athletic Training and Team Sports", "hours": 6, "content": "Skill drills, Tactical strategies, Rules of major sports."},
                    {"module_no": 4, "title": "Yoga and Stress Management", "hours": 6, "content": "Asanas, Pranayama, Postural alignment, Mindfulness techniques."},
                ],
                "course_outcomes": [
                    {"co_id": "CO1", "statement": "Demonstrate understanding of personal fitness and health metrics."},
                    {"co_id": "CO2", "statement": "Apply nutritional guidelines and exercise regimes for physical conditioning."},
                    {"co_id": "CO3", "statement": "Analyze tactical gameplay and team coordination in competitive sports."},
                    {"co_id": "CO4", "statement": "Practice yoga techniques for posture correction and mental wellness."},
                ],
                "other_course_tokens": ["Machine Learning", "ML005", "Operating Systems", "OS003"],
            },
        ]

    def _generate_all_for_course(self, cfg: Dict[str, Any], course_dir: Path) -> Dict[str, Path]:
        """Generates all 5 documents for a course config."""
        c_name = cfg["course_name"]
        c_code = cfg["course_code"]
        c_sem = cfg["semester"]
        c_dept = cfg["department"]
        modules = cfg["modules"]
        cos = cfg["course_outcomes"]

        context = {
            "course": {
                "course_name": c_name,
                "course_code": c_code,
                "semester": c_sem,
                "department": c_dept,
                "program": c_dept,
                "vertical": cfg.get("vertical", "Program Core"),
                "prerequisites": "None",
            },
            "course_name": c_name,
            "course_code": c_code,
            "semester": c_sem,
            "department": c_dept,
            "modules": modules,
            "course_outcomes": cos,
            "parsed_syllabus": {"modules": modules, "course_outcomes": cos},
            "learning_outcomes": [
                {"lo_id": f"{i}.1", "statement": f"Master {m['title']}"} for i, m in enumerate(modules, start=1)
            ],
            "co_po_mapping": [
                {"co_id": co["co_id"], "mappings": {"PO1": "3", "PO2": "2"}} for co in cos
            ],
            "co_pso_mapping": [
                {"co_id": co["co_id"], "mappings": {"PSO1": "3"}} for co in cos
            ],
        }

        # 1. AAP
        p_aap = fill_aap_template(context, course_dir / "aap.docx")

        # 2. Handbook
        p_hb = fill_handbook_template(context, course_dir / "handbook.docx")

        # 3. Detailed Syllabus
        p_ds = fill_detailed_syllabus_template(context, course_dir / "detailed_syllabus.docx")

        # 4. Question Paper
        questions = [
            {
                "question_number": 1,
                "sub_letter": "A",
                "question_text": f"Explain foundational theory of {c_name} Module 1.",
                "marks": 10,
                "co_mapped": "CO1",
                "bloom_level": "Understand",
                "category": "30% From Assignments",
                "unit": "1",
            },
            {
                "question_number": 1,
                "sub_letter": "B",
                "question_text": f"Apply computational techniques of {c_name} Module 2.",
                "marks": 10,
                "co_mapped": "CO2",
                "bloom_level": "Apply",
                "category": "40% Other",
                "unit": "2",
            },
        ]
        paper_dict = {
            "course_name": c_name,
            "course_code": c_code,
            "semester": c_sem,
            "department": c_dept,
            "total_marks": 20,
            "questions": questions,
            "course_outcomes": cos,
            "is_approved": True,
        }
        p_qp = fill_question_paper_template(paper_dict, course_dir / "question_paper.docx")

        # 5. Audit (with approved paper)
        audit_dict = {
            "has_approved_paper": True,
            "is_approved": True,
            "course": context["course"],
            "course_name": c_name,
            "course_code": c_code,
            "semester": c_sem,
            "department": c_dept,
            "total_marks": 20,
            "question_rows": questions,
            "course_outcomes": cos,
            "paper_setter": "Course Faculty",
            "cluster_mentor": "Cluster Mentor",
            "audit_sections": {
                "signatures": {
                    "paper_setter_name": "Course Faculty",
                    "dated_signature_setter": "15/10/2026",
                    "cluster_mentor_name": "Cluster Mentor",
                    "dated_signature_mentor": "16/10/2026",
                },
                "final_remarks": {
                    "general_remarks": f"The question paper for {c_name} meets all curricular specifications.",
                },
            },
        }
        p_aud = fill_audit_template(audit_dict, course_dir / "audit.docx")

        # 6. Audit without approved paper (to verify blank-by-default behavior)
        audit_dict_bare = {
            "has_approved_paper": False,
            "is_approved": False,
            "course": context["course"],
            "course_name": c_name,
            "course_code": c_code,
            "semester": c_sem,
            "department": c_dept,
            "total_marks": "",
            "question_rows": [],
            "course_outcomes": [],
            "paper_setter": "",
            "cluster_mentor": "",
        }
        p_aud_bare = fill_audit_template(audit_dict_bare, course_dir / "audit_bare.docx")

        return {
            "aap": p_aap,
            "handbook": p_hb,
            "detailed_syllabus": p_ds,
            "question_paper": p_qp,
            "audit": p_aud,
            "audit_bare": p_aud_bare,
        }

    def test_scanner_across_three_courses(self):
        """Scans all 5 generated documents for Machine Learning, Operating Systems, and Physical Education.
        Fails on any template sample leakage, banned keywords, semester mismatches, and cross-course leaks.
        """
        banned_literal_keywords = [
            "twsma",
            "text, web",
            "social media",
            "prasad shetty",
            "santosh tamboli",
            "neha kudu",
            "it41t",
            "it41p",
            "nkr",
            "e 105",
            "kharagpur",
            "homophily",
            "sentiment",
            "prapti",
            "satisfies all academic rigor",
        ]

        total_files_tested = 0
        all_violations = []

        for cfg in self.course_configs:
            c_name = cfg["course_name"]
            c_sem = str(cfg["semester"]).strip()
            c_code = cfg["course_code"]
            other_tokens = cfg.get("other_course_tokens", [])

            c_dir = self.out_base / cfg["id"]
            c_dir.mkdir(exist_ok=True)

            docs = self._generate_all_for_course(cfg, c_dir)

            for doc_type, doc_path in docs.items():
                total_files_tested += 1
                texts = extract_all_docx_text(doc_path)
                combined = " \n ".join(texts)
                combined_lower = combined.lower()

                # 1. Fail on any banned sample string from template_sample_inventory.json
                for b_str in self.banned_strings:
                    if len(b_str) < 3:
                        continue  # Skip trivially short strings
                    # Exclude course-specific legit strings if any
                    if b_str in combined_lower:
                        all_violations.append(
                            f"[{cfg['id']} -> {doc_type}] Leak of inventory sample string: '{b_str}' in {doc_path.name}"
                        )

                # 2. Fail on banned literal keywords
                for kw in banned_literal_keywords:
                    # 'sentiment' is forbidden unless in the course's own title/content
                    if kw == "sentiment" and "sentiment" in c_name.lower():
                        continue
                    if kw in combined_lower:
                        all_violations.append(
                            f"[{cfg['id']} -> {doc_type}] Leak of banned keyword: '{kw}' in {doc_path.name}"
                        )

                # 3. Fail on 'Sem VII' / 'Semester VII' when course semester differs from 7 / VII
                if c_sem not in ("7", "VII"):
                    if "sem vii" in combined_lower or "semester vii" in combined_lower:
                        all_violations.append(
                            f"[{cfg['id']} -> {doc_type}] Leaked 'Sem VII' when course semester is '{c_sem}' in {doc_path.name}"
                        )

                # 4. Fail on text from another course (cross-course leaks)
                for other_tok in other_tokens:
                    if other_tok.lower() in combined_lower:
                        all_violations.append(
                            f"[{cfg['id']} -> {doc_type}] Cross-course contamination: '{other_tok}' found in {doc_path.name}"
                        )

                # 5. Document-specific structural validation
                if doc_type == "handbook":
                    # Check that Topic blocks in handbook match module count
                    num_mods = len(cfg["modules"])
                    doc_obj = docx.Document(str(doc_path))
                    # Check TOC Table 0
                    t0 = doc_obj.tables[0]
                    # Count how many Topic rows exist in TOC
                    toc_topic_nums = set()
                    for r in t0.rows:
                        txt = r.cells[0].text.strip()
                        m = re.match(r"^Topic\s+(\d+)$", txt)
                        if m:
                            toc_topic_nums.add(int(m.group(1)))
                    self.assertEqual(
                        len(toc_topic_nums),
                        num_mods,
                        f"Handbook TOC has {len(toc_topic_nums)} topics, expected {num_mods} for {c_name}",
                    )
                    # Check cover shows course code once
                    cover_text = " \n ".join(p.text for p in doc_obj.paragraphs[:10])
                    self.assertIn(c_code, cover_text)
                    self.assertNotIn("and " + c_code + "P", cover_text)

                if doc_type == "audit_bare":
                    # For unapproved paper audit, verify signatures, dates, final remarks are blank
                    doc_obj = docx.Document(str(doc_path))
                    # Table 6 is signatures
                    t6 = doc_obj.tables[6]
                    self.assertEqual(t6.rows[0].cells[1].text.strip(), "")
                    self.assertEqual(t6.rows[0].cells[3].text.strip(), "")
                    self.assertEqual(t6.rows[1].cells[1].text.strip(), "")
                    self.assertEqual(t6.rows[1].cells[3].text.strip(), "")
                    # Final remarks paragraph
                    found_fr = False
                    for p in doc_obj.paragraphs:
                        if p.text.strip().startswith("Final Remarks"):
                            self.assertEqual(p.text.strip(), "Final Remarks:")
                            found_fr = True
                    self.assertTrue(found_fr, "Final Remarks paragraph must exist in audit")

        print(f"\n[Scanner Test Completed] Tested {total_files_tested} documents across 3 courses.")
        if all_violations:
            print(f"[FAIL] Found {len(all_violations)} violations:")
            for v in all_violations:
                print(f"  - {v}")
        self.assertEqual(len(all_violations), 0, f"Found {len(all_violations)} leakage violations: {all_violations}")


if __name__ == "__main__":
    unittest.main()
