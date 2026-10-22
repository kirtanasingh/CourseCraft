import copy
from pathlib import Path
from typing import Any, Dict, List, Optional
import docx

from app.services.generators.base_generator import (
    prepare_document_from_template,
    set_cell_text,
    unique_cells,
    scrub_template_residuals,
)


def fill_question_paper_template(paper_data: Dict[str, Any], output_path: Path) -> Path:
    """Generates question paper matching question paper format.docx in exact VIT styling.
    Supports arbitrary N questions, dynamic sub-questions, and custom choice rules.
    """
    doc = prepare_document_from_template("question_paper", output_path)

    exam_type = paper_data.get("exam_type", "MSE-2")
    exam_name = paper_data.get("exam_name") or (
        "End Semester Examination" if "ESE" in exam_type.upper()
        else ("Mid Semester Assessment – 2" if "2" in exam_type else "Mid Semester Assessment – 1")
    )
    exam_date = paper_data.get("exam_date", "05/10/2026")
    duration = paper_data.get("duration", "45 min")
    total_marks = paper_data.get("total_marks", 20)
    course_name = paper_data.get("course_name") or "Course Name"
    course_code = paper_data.get("course_code") or "CS101"
    faculty_name = paper_data.get("faculty_name") or paper_data.get("faculty_list") or "Course Faculty"
    department = paper_data.get("department", "INFT")
    semester = paper_data.get("semester", "VII")
    roman_map = {"1": "I", "2": "II", "3": "III", "4": "IV", "5": "V", "6": "VI", "7": "VII", "8": "VIII"}
    sem_roman = roman_map.get(str(semester).strip(), str(semester))

    # Paragraph 1: Semester VII – INFT - Mid Semester Assessment – 2
    if len(doc.paragraphs) > 1:
        doc.paragraphs[1].text = f"Semester {sem_roman} – {department} - {exam_name}"

    # Table 0: Metadata row
    t0 = doc.tables[0]
    set_cell_text(t0.rows[0].cells[0], f"Date: {exam_date}")
    set_cell_text(t0.rows[0].cells[1], course_name)
    set_cell_text(t0.rows[0].cells[2], course_code)
    set_cell_text(t0.rows[0].cells[3], f"{total_marks} Marks/ {duration}")

    # Table 1: Question layout (Dynamic N Questions)
    t1 = doc.tables[1]
    raw_questions = paper_data.get("questions", [])
    
    # Check if grouped questions or questions_config is provided
    grouped_questions: Dict[int, Dict[str, Any]] = {}
    if isinstance(raw_questions, list) and raw_questions:
        for item in raw_questions:
            q_num = item.get("question_number", 1)
            if q_num not in grouped_questions:
                grouped_questions[q_num] = {
                    "choice_rule": item.get("choice_rule", "Solve any two (5 marks each)"),
                    "sub_questions": []
                }
            grouped_questions[q_num]["sub_questions"].append(item)
    elif "structure_settings" in paper_data and "questions_config" in paper_data["structure_settings"]:
        for q_cfg in paper_data["structure_settings"]["questions_config"]:
            q_num = q_cfg.get("question_number", 1)
            grouped_questions[q_num] = {
                "choice_rule": q_cfg.get("choice_rule", f"Answer questions ({q_cfg.get('marks_per_subquestion', 5)} marks each)"),
                "sub_questions": q_cfg.get("sub_questions", []),
            }

    if not grouped_questions:
        grouped_questions = {
            1: {
                "choice_rule": "Solve any two (5 marks each)",
                "sub_questions": [
                    {"sub_letter": "A", "question_text": f"Explain the core architectural components and operational lifecycle of {course_name}.", "co_mapped": "CO1"},
                    {"sub_letter": "B", "question_text": f"Analyze the data processing pipelines and algorithmic models employed in {course_name}.", "co_mapped": "CO2"},
                    {"sub_letter": "C", "question_text": f"Evaluate optimization mechanisms, latency bottlenecks, and trade-offs in {course_name}.", "co_mapped": "CO3"},
                ]
            },
            2: {
                "choice_rule": "Solve any one (10 marks each)",
                "sub_questions": [
                    {"sub_letter": "A", "question_text": f"Design an end-to-end applied solution leveraging {course_name} paradigms to address enterprise performance constraints.", "co_mapped": "CO4"},
                    {"sub_letter": "B", "question_text": f"Formulate rigorous verification and fault-tolerance strategies for mission-critical {course_name} deployments.", "co_mapped": "CO5"},
                ]
            }
        }

    # Extract archetype rows before clearing Table 1
    tr_header = copy.deepcopy(t1.rows[0]._tr)
    tr_subq = copy.deepcopy(t1.rows[1]._tr)
    tr_spacer = copy.deepcopy(t1.rows[4]._tr)

    # Clear all existing rows from t1._tbl
    for r in list(t1.rows):
        r._tr.getparent().remove(r._tr)

    q_keys = sorted(grouped_questions.keys())
    used_co_keys = set()

    for q_idx, q_num in enumerate(q_keys):
        q_data = grouped_questions[q_num]
        choice_rule = q_data.get("choice_rule", "")
        sub_qs = q_data.get("sub_questions", [])

        # Add spacer between questions
        if q_idx > 0:
            t1._tbl.append(copy.deepcopy(tr_spacer))

        # Add question header row
        new_h_tr = copy.deepcopy(tr_header)
        t1._tbl.append(new_h_tr)
        h_row = t1.rows[-1]
        u_h = unique_cells(h_row)
        set_cell_text(u_h[0], str(q_num))
        set_cell_text(u_h[1], choice_rule)
        set_cell_text(u_h[2], "COs" if q_idx == 0 else "", default="")

        # Add sub-question rows
        for s_idx, sq in enumerate(sub_qs):
            sub_letter = sq.get("sub_letter") or chr(65 + s_idx)
            q_text = sq.get("question_text") or sq.get("text") or ""
            co = str(sq.get("co_mapped") or sq.get("co") or "CO1").strip().upper()
            used_co_keys.add(co)

            new_s_tr = copy.deepcopy(tr_subq)
            t1._tbl.append(new_s_tr)
            s_row = t1.rows[-1]
            u_s = unique_cells(s_row)
            set_cell_text(u_s[0], "", default="")
            set_cell_text(u_s[1], sub_letter)
            set_cell_text(u_s[2], q_text)
            set_cell_text(u_s[3], co)

    # Table 2: CO statements table (strictly for COs used in this question paper)
    t2 = doc.tables[2]
    all_cos = paper_data.get("course_outcomes", [])
    co_stmt_map = {}
    for co_item in all_cos:
        cid = str(co_item.get("co_id") or co_item.get("no") or "").strip().upper()
        stmt = str(co_item.get("statement") or co_item.get("text") or "").strip()
        if cid:
            co_stmt_map[cid] = stmt

    if not used_co_keys:
        used_co_keys = {f"CO{i}" for i in range(1, 6)}

    target_cos = sorted(list(used_co_keys))
    tr_co = copy.deepcopy(t2.rows[0]._tr)

    # Clear Table 2 rows
    for r in list(t2.rows):
        r._tr.getparent().remove(r._tr)

    for cid in target_cos:
        stmt = co_stmt_map.get(cid) or f"Demonstrate proficiency and applied problem solving corresponding to {cid}."
        new_tr = copy.deepcopy(tr_co)
        t2._tbl.append(new_tr)
        co_row = t2.rows[-1]
        u_co = unique_cells(co_row)
        set_cell_text(u_co[0], cid)
        set_cell_text(u_co[1], stmt)

    # Scrub residual template strings
    scrub_template_residuals(doc, course_name, course_code, faculty_name)

    doc.save(str(output_path))
    return output_path
