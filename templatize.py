"""
Converts the master AAP docx into a docxtpl-ready template by:
  - Loop tables: replaces the first data row with Jinja {%tr for %}/{%tr endfor %}
    row-loop tags (one templated row -> renders N rows at fill time), preserving
    the row's original formatting (fonts/shading/borders untouched).
  - Fixed-cell tables/paragraphs: replaces specific known text with {{ field }} tags.

Run: python3 templatize.py
Produces: aap_template.docx
"""
import copy

import docx

SRC = "master.docx"
OUT = "aap_template.docx"


def unique_cells(row):
    """Dedupe cell objects that appear multiple times due to horizontal merge."""
    seen = set()
    out = []
    for c in row.cells:
        key = id(c._tc)
        if key not in seen:
            seen.add(key)
            out.append(c)
    return out


def set_cell_text(cell, text):
    """Overwrite a cell's visible text with `text`, keeping the first run's
    formatting (font/color/size/bold) and dropping any other runs/paragraphs
    so the Jinja tag ends up in one contiguous run."""
    paragraphs = cell.paragraphs
    first_p = paragraphs[0]
    # remove extra paragraphs beyond the first
    for p in paragraphs[1:]:
        p._element.getparent().remove(p._element)
    runs = first_p.runs
    if runs:
        runs[0].text = text
        for r in runs[1:]:
            r._element.getparent().remove(r._element)
    else:
        first_p.add_run(text)


def templatize_loop_table(doc, table_idx, header_rows, loop_var, item_var, fields):
    """fields: list of field names, one per unique column, in left-to-right order.
    Use None to leave a column's existing text untouched (rare)."""
    table = doc.tables[table_idx]
    data_row = table.rows[header_rows]
    cells = unique_cells(data_row)
    n = len(cells)
    assert len(fields) == n, f"table {table_idx}: expected {n} fields, got {len(fields)}"

    for i, (cell, field) in enumerate(zip(cells, fields)):
        if field is None:
            continue
        text = "{{ %s.%s }}" % (item_var, field)
        if i == 0:
            text = "{%% tr for %s in %s %%}" % (item_var, loop_var) + text
        if i == n - 1:
            text = text + "{% tr endfor %}"
        set_cell_text(cell, text)

    # remove any further pre-existing data rows (they were sample/dummy rows)
    extra_rows = table.rows[header_rows + 1:]
    for r in extra_rows:
        r._element.getparent().remove(r._element)


def templatize_fixed_row(doc, table_idx, row_idx, fields):
    """Replace one specific row's cell texts with plain {{ field }} tags (no loop)."""
    table = doc.tables[table_idx]
    row = table.rows[row_idx]
    cells = unique_cells(row)
    assert len(fields) == len(cells), f"table {table_idx} row {row_idx}: expected {len(cells)} fields, got {len(fields)}"
    for cell, field in zip(cells, fields):
        if field is None:
            continue
        set_cell_text(cell, "{{ %s }}" % field)


def replace_paragraph_text(doc, table_idx, row_idx, col_idx, jinja_expr):
    table = doc.tables[table_idx]
    cell = table.rows[row_idx].cells[col_idx]
    set_cell_text(cell, jinja_expr)


def main():
    doc = docx.Document(SRC)

    # ---- Header block (table 0): title / faculty ----
    # cell (0,1) holds the whole title paragraph; we template it as one block
    replace_paragraph_text(
        doc, 0, 0, 1,
        "Consolidated Academic Administration Plan for the Course "
        "{{ course_name }} (core as per NBA) Sem. {{ semester_roman }} - "
        "Program {{ program }}  {{ academic_year }} Odd Semester\n"
        "Faculty - {{ faculty_list }}",
    )

    # ---- 1.a Course Objectives (fixed 3 rows: cognitive/affective/behavioural) ----
    t3 = doc.tables[3]
    set_cell_text(t3.rows[0].cells[2], "{{ objectives.cognitive }}")
    set_cell_text(t3.rows[1].cells[2], "{{ objectives.affective }}")
    set_cell_text(t3.rows[2].cells[2], "{{ objectives.behavioural }}")

    # ---- 1.b CO statements + module mapping (table 5) ----
    templatize_loop_table(doc, 5, 1, "cos", "co", ["no", "statement", "related_modules"])

    # ---- 1.c CO -> LO mapping (table 7) ----
    templatize_loop_table(doc, 7, 1, "cos", "co", ["no", "mapped_los"])

    # ---- 1.d CO -> PO mapping matrix (table 9, 2 header rows, 13 cols) ----
    po_fields = ["no"] + [f"po{i}" for i in range(1, 13)]
    templatize_loop_table(doc, 9, 2, "cos", "co", po_fields)

    # ---- 1.e CO -> PSO mapping (table 11, 2 header rows, 4 cols) ----
    templatize_loop_table(doc, 11, 2, "cos", "co", ["no", "pso1", "pso2", "pso3"])

    # ---- 1.f Teaching scheme (table 14, 2 header rows, per-subject rows) ----
    templatize_loop_table(
        doc, 14, 2, "teaching_scheme_rows", "row",
        ["subject_code", "subject_name", "theory_hrs", "practical_hrs", "tutorial_hrs",
         "credits_theory", "credits_tw", "credits_tutorial", "credits_total"],
    )

    # ---- 1.f Examination scheme (table 15, 3 header rows) ----
    exam_fields = ["subject_code", "subject_name", "isa", "mse", "mse2", "ese", "ese2",
                   "total_theory", "p_isa", "p_ese", "p_oral", "total_practical"]
    templatize_loop_table(doc, 15, 3, "exam_scheme_rows", "row", exam_fields)

    # ---- MSE-1 / MSE-2 / ESE question distribution (tables 16,17,18) ----
    templatize_loop_table(doc, 16, 2, "mse1_rows", "row",
                           ["subject_code", "subject_name", "q_no", "module_pct", "bloom_level"])
    templatize_loop_table(doc, 17, 2, "mse2_rows", "row",
                           ["subject_code", "subject_name", "q_no", "module_pct", "bloom_level"])
    templatize_loop_table(doc, 18, 2, "ese_rows", "row",
                           ["subject_code", "subject_name", "q_no", "module_pct", "bloom_level"])

    # ---- 1.g Faculty-wise distribution (table 20, fixed divisions A/B/C -> loop anyway) ----
    templatize_loop_table(doc, 20, 2, "division_load_rows", "row",
                           ["division", "lecture_faculty", "batch1", "batch2", "batch3", "batch4",
                            "tut_batch1", "tut_batch2", "tut_batch3", "tut_batch4"])

    # ---- 1.h Office hours (table 22) ----
    templatize_loop_table(doc, 22, 1, "office_hours", "oh",
                           ["division", "day", "time", "venue"])

    # ---- 2.a Syllabus module-wise hours & weightage (table 24, 2 header rows) ----
    templatize_loop_table(doc, 24, 2, "modules", "m",
                           ["no", "title_and_details", "teaching_hrs", "isa_pct", "mse_pct",
                            "ese_pct", "performance_indicator"])

    # ---- 2.b Prerequisite courses (table 26) ----
    templatize_loop_table(doc, 26, 1, "prerequisites", "pr",
                           ["no", "semester", "course_name", "topics"])

    # ---- 2.c Relevance to future courses (table 28) ----
    templatize_loop_table(doc, 28, 1, "future_courses", "fc",
                           ["no", "semester", "course_name"])

    # ---- 2.d Real life scenarios (table 30) ----
    templatize_loop_table(doc, 30, 1, "real_life_scenarios", "sc",
                           ["scenario", "concept_used"])

    # ---- 4.a Textbooks (table 36) ----
    templatize_loop_table(doc, 36, 1, "textbooks", "b",
                           ["sr_no", "title", "authors", "publisher", "edition", "module_nos", "in_library"])

    # ---- 4.b Reference books (table 38) ----
    templatize_loop_table(doc, 38, 1, "reference_books", "b",
                           ["sr_no", "title", "authors", "publisher", "edition", "module_nos", "in_library"])

    # ---- 4.c E-books (table 40) ----
    templatize_loop_table(doc, 40, 1, "ebooks", "b",
                           ["sr_no", "title", "authors", "publisher", "edition", "module_nos", "in_library"])

    # ---- 4.d Research papers (table 42, 2 header rows) ----
    templatize_loop_table(doc, 42, 2, "research_papers", "p",
                           ["paper_name", "authors", "date", "journal", "problem_statement", "in_library"])

    # ---- 4.e Problem statement usage (table 44, 2 header rows) ----
    templatize_loop_table(doc, 44, 2, "problem_statements", "p",
                           ["statement", "quiz", "assignment", "mini_project", "poster", "test", "other"])

    # ---- 4.f Companies/industries (table 46, 2 header rows) ----
    templatize_loop_table(doc, 46, 2, "companies", "c",
                           ["name", "student_internship", "student_placement", "faculty_internship"])

    # ---- 4.g Guest speakers (table 48) ----
    templatize_loop_table(doc, 48, 1, "guest_speakers", "g",
                           ["name", "designation", "company"])

    # ---- 4.h Technical competitions (table 50) ----
    templatize_loop_table(doc, 50, 1, "competitions", "cp",
                           ["name", "organized_by", "event_date"])

    # ---- 4.i Faculty in top universities (table 52, 2 header rows) ----
    templatize_loop_table(doc, 52, 2, "top_faculty", "f",
                           ["university", "course_name", "faculty_name", "exchange_material",
                            "joint_research", "other_collab"])

    # ---- 4.j Module best resource (table 54, 2 header rows) ----
    templatize_loop_table(doc, 54, 2, "module_best_resources", "m",
                           ["module_no", "module_title", "textbook", "reference_book", "ebook",
                            "journal", "ejournal", "in_library", "vrefer"])

    # ---- 4.k Top university courses referred (table 56) ----
    templatize_loop_table(doc, 56, 1, "referred_courses", "r",
                           ["university", "course_name", "faculty_name", "delivery_date", "remarks"])

    # ---- 4.l Faculty certifications (table 58, 2 header rows) ----
    templatize_loop_table(doc, 58, 2, "faculty_certifications", "c",
                           ["course", "certifying_agency", "hours", "introductory", "advanced",
                            "done_on", "proposed_on", "remarks"])

    # ---- 4.m Completed subject certifications (table 60, 2 header rows) ----
    templatize_loop_table(doc, 60, 2, "subject_certifications", "c",
                           ["course", "certifying_agency", "done_on", "proposed_on", "remarks"])

    # ---- 4.n Best practices (table 62, 2 header rows) ----
    templatize_loop_table(doc, 62, 2, "best_practices", "bp",
                           ["no", "item", "iitb", "stanford", "cmu"])

    # ---- 4.o Web links (table 64) ----
    templatize_loop_table(doc, 64, 1, "web_links", "w",
                           ["no", "link", "module_nos"])

    # ---- 4.p MOOC courses (table 66) ----
    templatize_loop_table(doc, 66, 1, "mooc_courses", "mc",
                           ["sr_no", "link", "conducted_by", "duration", "certificate"])

    # ---- Section 5 Lesson plan header info (table 68) ----
    templatize_fixed_row(doc, 68, 1, [None, "sem_from", "sem_to", "total_weeks"])

    # ---- Section 5 Lesson plan detail (table 69, 2 header rows, 9 cols) ----
    templatize_loop_table(doc, 69, 2, "lesson_plan", "lp",
                           ["week", "lecture_no", "module_no", "topic", "completion_date",
                            "co_mapped", "bloom_level", "lecture_no_lms", "chapter_ref"])

    doc.save(OUT)
    print("Saved", OUT)


if __name__ == "__main__":
    main()