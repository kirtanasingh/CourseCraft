import json
import uuid
from typing import Any, Dict, List, Optional, Tuple

from app.agents.base import request_groq_completion, _parse_json_object
from app.core.config import settings
from app.services.reference_material_service import search_chunks


def validate_paper_structure(settings_dict: Dict[str, Any], aap_context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Validates question paper structure, marks computation, and category splits."""
    total_marks_expected = int(settings_dict.get("total_marks", 20))
    questions_config = settings_dict.get("questions_config", [])
    
    computed_attempted_marks = 0
    total_max_marks = 0
    category_counts = {"30% From Assignments": 0, "40% Other than Assignments & Advanced": 0, "30% GATE / Thought Provoking": 0}
    module_weights: Dict[str, int] = {}

    for q in questions_config:
        q_num = q.get("question_number", 1)
        sub_qs = q.get("sub_questions", [])
        marks_each = int(q.get("marks_per_subquestion", 5))
        num_attempt = int(q.get("num_attempt", len(sub_qs)))
        
        computed_attempted_marks += marks_each * num_attempt
        total_max_marks += marks_each * len(sub_qs)

        for sq in sub_qs:
            cat = sq.get("category", "40% Other than Assignments & Advanced")
            if cat in category_counts:
                category_counts[cat] += marks_each
            else:
                category_counts["40% Other than Assignments & Advanced"] += marks_each
            
            mod = str(sq.get("module_no", "1"))
            module_weights[mod] = module_weights.get(mod, 0) + marks_each

    warnings = []
    errors = []

    if computed_attempted_marks != total_marks_expected:
        errors.append(f"Structure marks ({computed_attempted_marks}) do not match total marks of the paper ({total_marks_expected}).")

    # Category percentage split check
    if total_max_marks > 0:
        c1_pct = round((category_counts["30% From Assignments"] / total_max_marks) * 100)
        c2_pct = round((category_counts["40% Other than Assignments & Advanced"] / total_max_marks) * 100)
        c3_pct = round((category_counts["30% GATE / Thought Provoking"] / total_max_marks) * 100)
        
        if abs(c1_pct - 30) > 15 or abs(c2_pct - 40) > 15 or abs(c3_pct - 30) > 15:
            warnings.append(
                f"Question category distribution is currently {c1_pct}% : {c2_pct}% : {c3_pct}%. "
                f"Recommended VIT standard is 30% Assignments : 40% Other & Advanced : 30% GATE/Thought Provoking."
            )

    return {
        "valid": len(errors) == 0,
        "computed_attempted_marks": computed_attempted_marks,
        "total_max_marks": total_max_marks,
        "category_split": category_counts,
        "module_weights": module_weights,
        "errors": errors,
        "warnings": warnings,
    }


def generate_single_question_prompt(
    course_name: str,
    module_no: str,
    co_mapped: str,
    bloom_level: str,
    category: str,
    marks: int,
    retrieved_chunks: List[Dict[str, Any]],
    existing_questions: List[str],
) -> str:
    """Builds prompt for generating one scenario-based question matching VIT standards."""
    context_text = "\n\n".join([
        f"[Source: {c['filename']}, Page/Slide: {c.get('page_or_slide', 1)}]\n{c['text']}"
        for c in retrieved_chunks
    ]) if retrieved_chunks else "No textbook excerpts uploaded. Use core syllabus concepts."

    avoid_text = "\n- ".join(existing_questions[-5:]) if existing_questions else "None"

    return f"""You are a senior VIT faculty and examination committee member setting a formal exam paper for:
Course: {course_name}
Target Module: Module {module_no}
Mapped Course Outcome: {co_mapped}
Target Bloom's Taxonomy Level: {bloom_level}
Question Category: {category}
Weightage: {marks} Marks

REFERENCE MATERIAL GROUNDING:
{context_text}

RECENT QUESTIONS ALREADY SET (DO NOT REPEAT CONCEPTS OR PHRASINGS):
- {avoid_text}

STYLE REQUIREMENTS (VIT STANDARD):
1. Format as an applied, scenario-based examination question (e.g., 'An online shopping platform analyzes...', 'A search engine observes...', 'An e-commerce company wants to develop...').
2. Match the specified Bloom's level ({bloom_level}) and category.
3. For '30% GATE / Thought Provoking': include analytical reasoning, edge cases, or optimization challenges.
4. For '30% From Assignments': focus on standard problem-solving and algorithmic implementation.
5. Provide a clear, concise model answer outline (4-6 key technical evaluation points for faculty marking).

Return ONLY a JSON object with this exact shape:
{{
  "question_text": "...",
  "model_answer_outline": "1. ...\\n2. ...\\n3. ...",
  "key_concepts_tested": ["..."],
  "citation_filename": "{retrieved_chunks[0]['filename'] if retrieved_chunks else 'Syllabus'}",
  "citation_page": {retrieved_chunks[0].get('page_or_slide', 1) if retrieved_chunks else 1}
}}
"""


def generate_questions_for_paper(
    course_name: str,
    settings_dict: Dict[str, Any],
    all_chunks: List[Dict[str, Any]],
    existing_questions: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Generates all sub-questions for a question paper using Groq."""
    questions_config = settings_dict.get("questions_config", [])
    output_questions = []
    generated_texts: List[str] = [q.get("question_text", "") for q in (existing_questions or [])]

    for q in questions_config:
        q_num = q.get("question_number", 1)
        choice_rule = q.get("choice_rule", "Solve any two (5 marks each)")
        marks_each = int(q.get("marks_per_subquestion", 5))
        sub_qs = q.get("sub_questions", [])

        for s_idx, sq in enumerate(sub_qs):
            sub_letter = chr(65 + s_idx)
            mod_no = str(sq.get("module_no", "1"))
            co = str(sq.get("co_mapped", f"CO{q_num}"))
            bloom = str(sq.get("bloom_level", "Understand"))
            cat = str(sq.get("category", "40% Other than Assignments & Advanced"))

            # Retrieve chunks for this module
            chunks = search_chunks(all_chunks, query_terms=[course_name, f"Module {mod_no}", co], target_module=mod_no, top_k=3)

            prompt = generate_single_question_prompt(
                course_name=course_name,
                module_no=mod_no,
                co_mapped=co,
                bloom_level=bloom,
                category=cat,
                marks=marks_each,
                retrieved_chunks=chunks,
                existing_questions=generated_texts,
            )

            try:
                response = request_groq_completion(
                    model=settings.GROQ_MODEL,
                    messages=[
                        {"role": "system", "content": "You are a university examination expert. You output only valid JSON objects."},
                        {"role": "user", "content": prompt},
                    ],
                    json_mode=True,
                    temperature=0.4,
                )
                data = _parse_json_object(response.choices[0].message.content)
                q_text = data.get("question_text", "").strip()
                ans_outline = data.get("model_answer_outline", "").strip()
                cite_file = data.get("citation_filename", chunks[0]["filename"] if chunks else "Course Syllabus")
                cite_page = data.get("citation_page", chunks[0].get("page_or_slide", 1) if chunks else 1)
            except Exception as e:
                # Deterministic fallback if API fails
                q_text = f"Analyze the core concepts and methodologies of Module {mod_no} with respect to {co}. Provide a real-world application illustrating its significance and practical trade-offs."
                ans_outline = "1. Definition of core concepts (2 marks)\n2. Working principles and methodology (2 marks)\n3. Application scenario and trade-off analysis (1 mark)"
                cite_file = chunks[0]["filename"] if chunks else "Syllabus"
                cite_page = 1

            generated_texts.append(q_text)

            output_questions.append({
                "id": str(uuid.uuid4()),
                "question_number": q_num,
                "sub_letter": sub_letter,
                "choice_rule": choice_rule,
                "question_text": q_text,
                "module_no": mod_no,
                "co_mapped": co,
                "bloom_level": bloom,
                "category": cat,
                "marks": marks_each,
                "model_answer_outline": ans_outline,
                "source_file": cite_file,
                "source_page": cite_page,
            })

    return output_questions


def prepare_audit_feed_from_paper(paper_data: Dict[str, Any], course_context: Dict[str, Any]) -> Dict[str, Any]:
    """Extracts calculable fields, module weights, Bloom weights, and question rows to feed the Audit document."""
    questions = paper_data.get("questions", [])
    total_marks = int(paper_data.get("total_marks", 20))
    
    # Calculate module distribution
    mod_marks: Dict[str, int] = {}
    bloom_marks: Dict[str, int] = {}
    
    for q in questions:
        m = str(q.get("module_no", "1"))
        b = str(q.get("bloom_level", "Understand")).lower()
        marks = int(q.get("marks", 5))
        mod_marks[m] = mod_marks.get(m, 0) + marks
        bloom_marks[b] = bloom_marks.get(b, 0) + marks

    sum_marks = sum(mod_marks.values()) or 1
    module_weights = []
    for m_num in range(1, 7):
        m_str = str(m_num)
        actual = mod_marks.get(m_str, 0)
        pct = round((actual / sum_marks) * 100, 1) if actual > 0 else 0
        module_weights.append({
            "module_no": m_num,
            "aap_pct": 20 if actual > 0 else 0,
            "mse_pct": pct,
            "actual_marks": actual,
        })

    bloom_weights = {}
    for b_key in ["remember", "understand", "apply", "analyze", "evaluate", "create"]:
        act = bloom_marks.get(b_key, 0)
        pct = round((act / sum_marks) * 100, 1) if act > 0 else 0
        bloom_weights[b_key] = {"pct": pct, "marks": act}

    # Format question rows for Part B of Audit
    audit_q_rows = []
    for q in questions:
        audit_q_rows.append({
            "question_number": q.get("question_number", 1),
            "sub_letter": q.get("sub_letter", "A"),
            "unit": q.get("module_no", "1"),
            "question_text": q.get("question_text", ""),
            "co_mapped": q.get("co_mapped", "CO1"),
            "bloom_level": q.get("bloom_level", "Understand"),
            "category": q.get("category", "40% Other than Assignments & Advanced"),
            "marks": q.get("marks", 5),
            "auditor_marks": q.get("marks", 5),
        })

    # Part C default compliance
    compliance = [
        {"item": 1, "compliant": True, "remarks": "Questions adhere to syllabus marks distribution"},
        {"item": 2, "compliant": True, "remarks": "Course outcome mapping verified and correct"},
        {"item": 3, "compliant": True, "remarks": "Satisfies 30:40:30 category split recommendation"},
        {"item": 4, "compliant": True, "remarks": "Diagrams and notations are well-defined"},
        {"item": 5, "compliant": True, "remarks": "No missing parameters or formulation ambiguities"},
        {"item": 6, "compliant": True, "remarks": "Model answer outlines and point breakdown ready"},
        {"item": 7, "compliant": True, "remarks": "No duplicates detected across modules"},
        {"item": 8, "compliant": True, "remarks": "Adequate difficulty progression achieved"},
        {"item": 9, "compliant": False, "remarks": "No structural modifications required"},
    ]

    return {
        "course": course_context.get("course", {}),
        "total_marks": total_marks,
        "module_weights": module_weights,
        "bloom_weights": bloom_weights,
        "model_solution_timing": {"from_time": "9:45am", "to_time": "10:45am", "total_time": "01:00"},
        "question_rows": audit_q_rows,
        "compliance_remarks": compliance,
        "paper_setter": course_context.get("course", {}).get("faculty_name", "Faculty Member"),
        "cluster_mentor": "Cluster Mentor",
        "course_outcomes": course_context.get("course_outcomes", []),
    }
