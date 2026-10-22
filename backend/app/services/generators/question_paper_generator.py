from pathlib import Path
from typing import Any, Dict, List, Optional
import docx

from app.services.generators.base_generator import (
    prepare_document_from_template,
    set_cell_text,
    clone_table_row,
    remove_row,
    unique_cells,
    replace_in_paragraph,
)


def fill_question_paper_template(paper_data: Dict[str, Any], output_path: Path) -> Path:
    """Generates question paper matching question paper format.docx in exact VIT styling."""
    doc = prepare_document_from_template("question_paper", output_path)

    exam_type = paper_data.get("exam_type", "MSE-2")
    exam_name = paper_data.get("exam_name") or ("Mid Semester Assessment – 2" if "2" in exam_type else "Mid Semester Assessment – 1")
    exam_date = paper_data.get("exam_date", "05/10/2026")
    duration = paper_data.get("duration", "45 min")
    total_marks = paper_data.get("total_marks", 20)
    course_name = paper_data.get("course_name", "Text Web, Social Media Analytics")
    course_code = paper_data.get("course_code", "PE-6")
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

    # Table 1: Question layout
    t1 = doc.tables[1]
    # Questions structure from data: list of questions, each with subquestions
    # or a flat list of questions with q_num and sub_letter
    raw_questions = paper_data.get("questions", [])
    grouped_questions: Dict[int, Dict[str, Any]] = {}

    if isinstance(raw_questions, list):
        for item in raw_questions:
            q_num = item.get("question_number", 1)
            if q_num not in grouped_questions:
                grouped_questions[q_num] = {
                    "choice_rule": item.get("choice_rule", "Solve any two (5 marks each)"),
                    "sub_questions": []
                }
            grouped_questions[q_num]["sub_questions"].append(item)

    # If no questions provided, keep template sample
    if grouped_questions:
        # Clear existing rows in Table 1 except keeping header templates
        # Template structure:
        # row 0: Q1 header
        # row 1: Q1 A
        # row 2: Q1 B
        # row 3: Q1 C
        # row 4: spacer
        # row 5: Q2 header
        # row 6: Q2 A
        # row 7: Q2 B
        
        # We will reuse row templates:
        # We can populate Q1 and Q2 directly into the existing template structure
        q_keys = sorted(grouped_questions.keys())
        
        # Populate Q1
        q1_data = grouped_questions.get(q_keys[0]) if len(q_keys) > 0 else None
        if q1_data:
            choice_text = q1_data.get("choice_rule", "Solve any two (5 marks each)")
            set_cell_text(t1.rows[0].cells[0], str(q_keys[0]))
            set_cell_text(t1.rows[0].cells[1], choice_text)
            
            sub_qs = q1_data.get("sub_questions", [])
            for s_idx, sq in enumerate(sub_qs[:3]):
                r_idx = s_idx + 1
                if r_idx < len(t1.rows):
                    letter = chr(65 + s_idx)
                    set_cell_text(t1.rows[r_idx].cells[1], letter)
                    set_cell_text(t1.rows[r_idx].cells[2], sq.get("question_text") or sq.get("text", ""))
                    set_cell_text(t1.rows[r_idx].cells[3], sq.get("co_mapped") or sq.get("co", "CO1"))

        # Populate Q2
        if len(q_keys) > 1:
            q2_data = grouped_questions.get(q_keys[1])
            choice_text2 = q2_data.get("choice_rule", "Solve any one (10 marks each)")
            set_cell_text(t1.rows[5].cells[0], str(q_keys[1]))
            set_cell_text(t1.rows[5].cells[1], choice_text2)
            
            sub_qs2 = q2_data.get("sub_questions", [])
            for s_idx, sq in enumerate(sub_qs2[:2]):
                r_idx = s_idx + 6
                if r_idx < len(t1.rows):
                    letter = chr(65 + s_idx)
                    set_cell_text(t1.rows[r_idx].cells[1], letter)
                    set_cell_text(t1.rows[r_idx].cells[2], sq.get("question_text") or sq.get("text", ""))
                    set_cell_text(t1.rows[r_idx].cells[3], sq.get("co_mapped") or sq.get("co", "CO2"))

    # Table 2: CO statements table (only COs used in the paper!)
    t2 = doc.tables[2]
    all_cos = paper_data.get("course_outcomes", [])
    used_co_keys = set()
    for q in raw_questions:
        co = q.get("co_mapped") or q.get("co")
        if co:
            used_co_keys.add(str(co).strip().upper())

    filtered_cos = []
    for co_item in all_cos:
        cid = str(co_item.get("co_id") or co_item.get("no") or "").strip().upper()
        if cid in used_co_keys:
            filtered_cos.append((cid, co_item.get("statement") or co_item.get("text") or ""))

    # If no filtered COs from app data, retain or update existing rows
    if filtered_cos:
        # Populate up to table rows or clone
        for idx, (cid, stmt) in enumerate(filtered_cos):
            if idx < len(t2.rows):
                set_cell_text(t2.rows[idx].cells[0], cid)
                set_cell_text(t2.rows[idx].cells[1], stmt)
            else:
                new_r = clone_table_row(t2, len(t2.rows) - 1)
                set_cell_text(new_r.cells[0], cid)
                set_cell_text(new_r.cells[1], stmt)
        # Remove extra rows if template had more rows than used COs
        while len(t2.rows) > max(len(filtered_cos), 1):
            remove_row(t2, len(t2.rows) - 1)

    doc.save(str(output_path))
    return output_path
