# Phase 2A — AAP Generation: Reference Integration & Content Fixes Report

**Date:** 2026-12-01  
**Baseline Preserved:** Phase 1 curriculum mapping logic (`mapping_engine.py`, CO-PO `/36`, CO-PSO `/27`, CO-LO 27 LOs, and AAP vs. Detailed Syllabus parity) was **NOT modified, refactored, or recalculated** in this phase.  
**Reference Sources Integrated:**
- `AAP_and_Detailed_Syllabus.zip`:
  - `Latest_AAP _Odd Sem 2026-2027.docx` (official blank AAP structure & formatting reference)
  - `CG AAP odd 26-27_Final.docx` (completed reference for populated sections, Office Hours Table 22, hyperlinks, Section 6 rubrics Tables 74–76, Section 8 MSE-1/MSE-2/Pop Quiz/Crossword Table 79, ESE Table 18, and signatures)
- `templates/AAP template.docx` (89-table official AAP template)
- `templates/audit.docx` (official 30:40:30 difficulty / question category distribution reference)
- `templates/question paper format.docx`

---

## 1. Files Changed & Added (Phase 2A)

### Backend Files Modified
1. `backend/app/api/routes/courses.py`
   - Added `OfficeHourEntry` model (`division`, `day`, `time`, `venue`) and extended `CourseCreateRequest`, `CourseUpdateRequest`, and `CourseResponse` with `faculty_name`, `office_hours`, `academic_year`, `department`, `teaching_hours`, `credits`, and `prerequisites`.
   - Persisted `faculty_name` (from request or authenticated user profile, never a fake sample name) and normalized multi-row `office_hours` in `Course.context_snapshot` + existing `Course` columns across `POST /api/courses`, `GET /api/courses`, `GET /api/courses/{id}`, and `PUT /api/courses/{id}`.
2. `backend/app/services/assembly_service.py`
   - Updated `build_context_from_db()` to accept `db=None`, resolve `faculty_name` cleanly via `get_faculty_name(course, db=db)`, preserve `office_hours` from `course.context_snapshot` / `course_details`, and avoid overwriting course-specific sections with empty verification lists (`if verified_data.get(vk):`).
   - Updated `build_bundle_inputs()` to pass `db=db` into `build_context_from_db()`.
3. `backend/app/services/document_prefill_service.py`
   - Passed `db=db` into `build_context_from_db()` and included `faculty_name` and `office_hours` in `aap.course_details` prefill.
4. `backend/app/services/external_verifier_service.py`
   - Replaced 1-sentence 220-char `_extract_one_sentence_problem()` truncation with `build_detailed_problem_statement()` and `enrich_research_paper()`, generating detailed ~150–250 word source-grounded problem statements (context, limitations, research gap, intended research direction) from actual OpenAlex/arXiv abstracts, and emitting transparent insufficient-source notices when source abstracts are missing or brief.
   - Stored full reconstructed `abstract`, `problem_statement_word_count`, and `insufficient_source` on retrieved paper records.
   - Removed hardcoded ML-only companies, guest speakers, competitions, university courses, web links, MOOCs, fallback books, ML real-life scenarios, and `TESTING=1` ML mock bundle; stopped forcing non-ML courses to `NA` while hardcoding ML content.
5. `backend/app/services/generators/base_generator.py`
   - Added reusable OOXML hyperlink helpers: `is_valid_http_url()`, `extract_first_url()`, `friendly_link_label()`, `add_hyperlink()`, `set_cell_hyperlink()`, and `preserve_links=True` on `set_cell_text()`.
   - Updated `replace_in_paragraph()` and `sanitize_document_text()` so `<w:hyperlink>` XML elements survive final residual scrubbing and sanitization intact.
   - Added `resolve_course_assessment_scheme()`, updated `generate_rubrics_data()`, added `generate_mse_ese_tables_data()`, and updated `generate_tests_data()` to implement reference-based Theory ISA (15M: 5+5+1+1+1+1+1), Practical ISA (25M: 5+10×2), MSE-1 & MSE-2 (20M each, avg=20 in VIT scheme, or course's actual uploaded scheme), ESE (100% syllabus coverage + `audit.docx` 30:40:30 difficulty distribution, never hardcoded 60M), and Overall Assessment Summary (15/20/20/40=75 for VIT theory, separate Practical-only handling, and honest scheme adherence).
   - Removed all hardcoded ML-specific blocks from `get_canonical_course_books()`, `generate_consolidated_lesson_plan_data()`, and `generate_annexure_lo_data()` (so Annexure Table 88 now renders all 27 Phase 1 ML005 LOs directly from `get_shared_mapping_data()`).
6. `backend/app/services/generators/aap_generator.py`
   - Populated real faculty name (or `NA` when unavailable — never `"Course Faculty"` or sample names) in Title Block (Table 0), Faculty Distribution (Table 20), and Sign-off (Table 86), preserving Table 87 signatures (`External Industry Mentor`, `External Academic Mentor`, `VIT Cluster Mentor`, `Program HOD`).
   - Dynamically cloned/populated multiple rows in Table 22 (`1.h Office Hours`) from persisted `office_hours`.
   - Wired clickable OOXML hyperlinks across Paragraphs 6–7 (`v-Refer` / `Teams`), 4.a/4.b Books (Tables 36 & 38), 4.c E-Books (Table 40), 4.d Research Papers (Table 42, with auto-growing row height and detailed problem statements), 4.f Companies (Table 46, also reading `industry_map`), 4.g Guest Speakers (Table 48), 4.h Competitions (Table 50), 4.i/4.k Top Universities (Tables 52 & 56), 4.o Web Links (Table 64), and 4.p MOOCs (Table 66).
   - Updated Tables 14–18 (`Teaching/Exam Scheme`, `MSE-1*`, `MSE-2*`, `ESE#`), resized Table 71 cleanly to the 8-column Theory ISA structure, resized Table 72 cleanly to the 12-column Practical ISA structure, updated Table 73 (Overall Summary), Table 78 (MSE-1, MSE-2, Pop Quiz, Crossword), and Table 80 (Practicals — `NA` for theory-only courses).
   - Left Phase 1 mapping tables (Tables 5, 7, 9, 11, 24) completely untouched.

### Frontend Files Modified
7. `frontend/src/app/lib/api.ts`
   - Added `OfficeHourEntry`, `CourseUpdateRequest`, `courseApi.update()`, and optional `faculty_name`, `office_hours`, `academic_year`, `department`, `teaching_hours`, `credits`, `prerequisites` fields on `CourseCreateRequest` and `CourseDetailResponse`.
8. `frontend/src/app/screens/UploadScreen.tsx`
   - Made Faculty Name pre-filled from authenticated user profile (editable; removed fake `"Faculty Member"` fallback).
   - Added multi-entry **Office Hours (AAP Section 1.h)** repeater (`Division`, `Day`, `Time`, `Venue`) with `+ Add Office Hour` and delete-row controls.
   - Persisted `faculty_name`, `office_hours`, and course metadata on both `courseApi.create()` and `courseApi.update()` (and restored them when resuming a draft).

### Tests & Reports Added
9. `backend/tests/test_phase2a_aap.py` — 7 comprehensive end-to-end Phase 2A tests.
10. `qa/PHASE_2A_AAP_IMPLEMENTATION_REPORT.md` — this report.

---

## 2. Features Implemented & Reference Sections Used

| Feature | Reference Used | Implementation Summary |
|---|---|---|
| **Faculty Name** | `CG AAP` T0, T20, T86/T88 | Captured in `UploadScreen.tsx` -> persisted via `courses.py` -> resolved in `assembly_service.py` via `get_faculty_name(course, db)` -> rendered in AAP T0, T20, T86 (`NA` if missing; never `"Course Faculty"` or sample names). |
| **Office Hours (Multiple Entries)** | `Latest_AAP` T22 & `CG AAP` T22 (`Division \| Day \| Time \| Venue`) | Added multi-row Office Hours UI in `UploadScreen.tsx` -> persisted via `POST/PUT /api/courses` -> dynamically clones/populates rows in AAP Table 22 (`['-', '-', '-', 'NA']` if unprovided). |
| **Clickable OOXML Hyperlinks** | `CG AAP` Sections 4B, 4C, 4D, 4F, 4I, 4K, 4O, 4P | Reusable `add_hyperlink()` / `set_cell_hyperlink()` creating valid `<w:hyperlink r:id="...">` + external `RELATIONSHIP_TYPE.HYPERLINK` targets with clean human-readable display text; preserved through `set_cell_text(..., preserve_links=True)`, `replace_in_paragraph()`, and `sanitize_document_text()`. Zero fabricated URLs. |
| **Section 4D Detailed Research Problem Statements** | `Latest_AAP` & `CG AAP` Section 4.d | Replaced 1-sentence 220-char truncation with `build_detailed_problem_statement()` organizing actual abstract sentences into Context -> Limitations -> Gap -> Direction (~150–250 words when supported by source abstract); transparent insufficient-source message when abstract is missing; auto row height on Table 42. |
| **Theory ISA (15M)** | `CG AAP` Table 74 (`5+5+1+1+1+1+1 = 15`) | Table 71 cleanly resized to 8 columns (`Class Participation 5, Assignments 5, Video Lecture Summary 1, Seminar 1, Poster 1, Pop Quiz / Crossword 1, Research Paper Summary 1, Total 15`); marked `NA` for practical-only courses. |
| **Practical ISA (25M)** | `CG AAP` Table 75 (`5 + 10x2 = 25`) | Table 72 cleanly resized to 12 columns (`Class Participation 5, Lab-1..Lab-10 2 each, Total 25`); marked `NA` for theory-only courses. |
| **MSE-1, MSE-2, Pop Quiz, Crossword** | `CG AAP` Tables 16, 17, 79 | Dynamically computed module splits & hour-weighted % distributions summing to 100%, actual Phase 1 mapped COs & Bloom's levels, separate MSE-1 & MSE-2 rows (20M each, avg=20 in VIT scheme, or course scheme marks), Pop Quiz & Crossword rows, zero hardcoded `Week 8 / Units I-III / CO1-CO3`. |
| **ESE & 30:40:30 Difficulty** | `CG AAP` Table 18 & `templates/audit.docx` Table 3 | 100% syllabus coverage across all actual course modules with hour-weighted % summing to 100%, actual COs & Bloom's levels, official 30:40:30 difficulty distribution, actual scheme ESE marks (never hardcoded 60M). |
| **Overall Summary** | `CG AAP` Table 76 (`15 / 20 / 20 / 40 = 75`) | Table 73 outputs `15 | 20 | 20 | 40 | 75 (Avg of MSE-1 & MSE-2 = 20)` for VIT theory courses, respects explicit custom schemes (e.g., ML005 100M scheme), and separates practical-only courses. |
| **Hardcoded ML Content Removal** | Project cleanliness requirement | Removed hardcoded ML companies, speakers, competitions, universities, MOOCs, web links, fallback books, ML lesson plan, and 19-row ML annexure criteria. |

---

## 3. Automated Tests & Build Results

### Backend Test Suites Run
1. `pytest tests/test_phase2a_aap.py tests/test_mapping_engine_comprehensive.py tests/test_auto_mapping_and_qp.py tests/test_p0_p1_regressions.py -v`
   - **Result:** **39 passed, 0 failed** (64.12s)
2. `pytest tests/test_phase2a_aap.py tests/test_mapping_engine_comprehensive.py tests/test_auto_mapping_and_qp.py tests/test_approve_all_and_dedupe.py tests/test_leak_scanner.py -v`
   - **Result:** **27 passed, 0 failed** (82.03s)

| Phase 2A Test | Verified Behavior | Result |
|---|---|---|
| `test_faculty_name_and_office_hours_end_to_end_persistence` | `POST/PUT /api/courses` -> DB -> `build_context_from_db` -> AAP T0/T20/T86 faculty name & 3-row Office Hours in T22 | PASSED |
| `test_missing_faculty_and_office_hours_never_invent_sample_names` | Missing faculty & office hours render `NA` / `['-', '-', '-', 'NA']`, zero `"Course Faculty"` / sample names | PASSED |
| `test_clickable_ooxml_hyperlinks_preserved_and_no_fabricated_urls` | Real `<w:hyperlink>` + external rels verified across 4B, 4C, 4D, 4F, 4I, 4K, 4O, 4P & v-Refer; clean link text; preserved on `set_cell_text(..., preserve_links=True)`; no link fabricated for book without URL | PASSED |
| `test_detailed_research_problem_statement_and_insufficient_source_handling` | 150–250 word source-grounded paragraphs unique per paper; transparent insufficient-source notice when abstract is empty | PASSED |
| `test_theory_practical_mse_ese_rubrics_and_scheme_separation` | Theory+Practical VIT 75M + 25M practical ISA, Theory-only (Practical ISA=`NA`), Practical-only (Theory ISA/MSE=`NA`), MSE-1/MSE-2/ESE/30:40:30, zero hardcoded Week 8 | PASSED |
| `test_no_hardcoded_ml_content_leaks_into_unrelated_course` | Non-ML course (`DB302`) has zero DeepMind/CS229/Mitchell/Sutton/Bias-Variance/Andrew Ng leaks | PASSED |
| `test_phase1_mappings_unchanged_after_phase2a_on_ml005` | ML005 CO-PO `/36` (sum=27), CO-PSO `/27` (sum=27), CO-LO 27 LOs, AAP vs. DS 100% identical, 27 rows in T24 & Annexure T88 | PASSED |

### Frontend Build Verification
- `cd frontend && npm run build` (`vite build`)
  - **Result:** **PASSED** (`✓ 2328 modules transformed`, `✓ built in 15.80s`, zero TypeScript/Vite errors).

---

## 4. Freshly Generated AAP Documents & Direct DOCX Inspection Results

Both documents were generated via CourseCraft's actual export pipeline (`build_bundle_inputs` -> `generate_aap_docx`) and passed `validate_docx_file()`:

1. **Machine Learning (`ML005`):** `C:\Users\Kirtana Singh\OneDrive\Desktop\CourseCraft\CourseCraft\runtime_data\exports\ML005_1_AAP.docx`
2. **Data Structures and Algorithms (`CE2021`, non-ML theory-only course):** `C:\Users\Kirtana Singh\OneDrive\Desktop\CourseCraft\CourseCraft\runtime_data\exports\CE2021_1_AAP.docx`

### Verified Inspection Findings — `ML005_1_AAP.docx`
- **Faculty Name:** `Prapti` (real owner resolved from DB `User` record) rendered in Title Block (T0), Faculty Distribution (T20), and Sign-off (T86 `Faculty 1: Prapti`); Table 87 mentor/HOD signatures preserved intact.
- **Office Hours (T22):** `['-', '-', '-', 'NA']` (truthful — no office hours have been entered yet for ML005 in the DB; multi-row rendering verified end-to-end in `test_faculty_name_and_office_hours_end_to_end_persistence`).
- **Clickable OOXML Hyperlinks:** **29** course-generated clickable `<w:hyperlink>` elements verified with external `RELATIONSHIP_TYPE.HYPERLINK` targets and meaningful display text (4 OpenLibrary reference books in T38, 2 e-books + `Open E-Book Link` in T40, 6 paper titles + 6 `View Paper (DOI)` links in T42, 2 guest speakers in T48, 2 hackathons in T50, and 5 Coursera/Udemy MOOCs in T66).
- **Section 4D Research Paper Problem Statements (T42):**
  - Paper 1 (`Machine Learning`, Zhi-Hua Zhou, 2021): OpenAlex returned no abstract -> transparently reports `Insufficient source abstract metadata is available...` (58 words) + clickable `[View Paper (DOI)]`.
  - Paper 2 (`Machine learning and deep learning`, 2021): **154 words** source-grounded problem statement + clickable `[View Paper (DOI)]`.
  - Paper 3 (`Machine learning, artificial intelligence and the prediction of dementia`): **205 words** source-grounded problem statement + clickable `[View Paper (DOI)]`.
- **Assessment Rubrics & Schemes:**
  - Exam Scheme (T15) & Overall Summary (T73): Respects ML005's actual uploaded 100-mark scheme (`25 (Per Scheme) | 15 | 15 | 60 | 100 (Per Course Scheme; Avg MSE = 15)`).
  - Theory ISA (T71, 8 cols): `5, 5, 1, 1, 1, 1, 1 -> Total 15`.
  - Practical ISA (T72, 12 cols): `5, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2 -> Total 25`.
  - MSE-1 (T16): `Module 1: 57%, Module 2: 43%` (`Q.1 7 Marks`, `Q.2 8 Marks`, `Understand, Apply`); MSE-2 (T17): `Module 3: 53%, Module 4: 47%` (`Analyze, Create`); ESE (T18): `100% Syllabus` across Modules 1–6 (`18%, 13%, 20%, 18%, 16%, 15%`) + `30:40:30` difficulty distribution.
  - Tests (T78): `MSE-1 (15 Marks)`, `MSE-2 (15 Marks)`, `Pop Quiz`, `Crossword` — schedule honestly marked `To be scheduled (not specified in syllabus)`.
- **No Hardcoded ML Lists:** Companies (T46) show ML005's own `industry_map` (`Bank of America`, `Amazon`, `GE Aviation`) instead of hardcoded Google DeepMind/Meta AI.
- **Phase 1 Mapping Invariance:** CO-PO `/36` (sum=27), CO-PSO `/27` (sum=27), CO-LO 27 LOs, Table 24 has 27 LO rows, Annexure Table 88 now has all **27** Phase 1 LOs (previously truncated to 19 hardcoded ML LOs), and AAP vs. Detailed Syllabus mappings are 100% identical.

### Verified Inspection Findings — `CE2021_1_AAP.docx` (Non-ML Theory-Only Course)
- **Faculty Name:** `Aradhya Singh` (real DB owner) in T0, T20, T86.
- **Scheme Separation:** Theory ISA (T71) = `15` (`5+5+1+1+1+1+1`), Practical ISA (T72) = `Practical (ISA = NA — Theory-Only Course)` with `"-"` cells, Overall Summary (T73) = `15 | 20 | 20 | 40 | 75 (Avg of MSE-1 & MSE-2 = 20)` matching the VIT reference scheme.
- **Zero ML Leakage:** Zero hardcoded ML books, companies, speakers, universities, or MOOCs.

---

## 5. Remaining Missing Information & Known Limitations

1. **Residual Template Hyperlink in `templates/AAP template.docx`:** The base blank template `templates/AAP template.docx` itself contains 1 pre-existing hyperlink inside an instructional/static section (`"Boeing Plane": C Programming Language – CS50` YouTube link). We intentionally did not alter `templates/AAP template.docx` in place, and report it transparently here.
2. **ML005 Office Hours Not Yet Entered in DB:** Existing DB courses (including `ML005` and `CE2021`) were created prior to Phase 2A and therefore have no office-hour entries yet, so their AAP Table 22 honestly displays `['-', '-', '-', 'NA']` until faculty enters office hours via the Upload form or `PUT /api/courses/{id}`.
3. **OpenAlex Missing Abstracts on Book Chapters/Textbooks:** Some OpenAlex results (e.g., Zhi-Hua Zhou's 2021 Springer book *Machine Learning*) do not include an `abstract_inverted_index`. Per the anti-fabrication rule, Section 4D explicitly flags insufficient source abstract metadata and links directly to the DOI rather than inventing a 150-word summary.
4. **CE2021 Stored Modules Empty in DB:** `CE2021` in the local DB had no parsed syllabus modules persisted yet, so its MSE-1/MSE-2/ESE module breakdown honestly shows `NA` rather than inventing modules.
5. **Phase 2B (Detailed Syllabus Enhancements):** Intentionally deferred until after Phase 2A review.
