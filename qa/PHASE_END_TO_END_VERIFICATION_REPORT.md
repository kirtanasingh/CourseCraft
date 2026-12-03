# CourseCraft Full-Flow Verification Report (Structure → Detailed Syllabus Studio → AAP / Handbook / Audit)

**Date:** 2026-12-03  
**Repository:** `CourseCraft` (local `master`, **not pushed or deployed**)  
**Real Programme Structure Input:** `INFT_NEP_R2023_Programme-Structure_1-June-2026.pdf` (34 pages, 156 courses, 0 parse failures)  
**Official VIT References:** `R24NEP_PCIT03T_Computer Graphics_ST.docx`, `CG AAP odd 26-27_Final.docx` (from `AAP_and_Detailed_Syllabus.zip`)

---

## 1. Commits per Prompt (Local `master`)

| Prompt / Phase | Commit SHA | Summary |
|---|---|---|
| Reliability & Perf baseline | `a7a79ed39` | Eliminate Failed to fetch errors, speed up AAP generation 7x, optimize Review Hub & QP Studio |
| Phase A — Mapping Engine | `4b2ec85de` | Single-source `compute_mappings()`, N = total LOs, 3 PSOs, blank cells, sanitized official PIs |
| Phase B — Detailed Syllabus R24NEP | `36306b88b` | Vertical, CODE prereqs, verb-based Bloom's, CO's Mapped column, module annexure, no interview links |
| Phase C — AAP Sections 1–3 | `6f8c46e7c` | Cluster Mentor, 1.f Bloom % split summing 100%, `Faculty to enter` defaults, 2.d module scenarios |
| Phase D — AAP Section 4 | `2317866d7` | `Faculty to confirm` library, >=5 papers / `Faculty to add`, 1-line problem statements + ticks, dated competitions |
| Phase E — AAP Sections 5–12 | `24a5f305a` | 15-week lesson plan with MSE/Lab rows, marking-scheme rubrics, synced weekly assignments, topic-matched practicals |
| Phase F — VIT Parity Audit | `ac92a779e` | VIT reference parity verification report and audit metrics for ML005 & OS003 |
| Phase 1 — Programme Structure Scanner | `c85d53911` | Per-run Programme Structure PDF scanner, validator, `/api/structure/*` API & `ExtractedFactsCard` |
| Phase 2 — Detailed Syllabus Studio | `b2155677b` | Separate "Detailed Syllabus" tab, async `start->poll->download` jobs, versioned freeze-on-approve storage, DOCX import & CG-aligned export |
| Phase 3 — AAP, Handbook & Audit Integration | `d19e14657` | AAP/Handbook/Audit consume confirmed structure facts & Approved Detailed Syllabus; removed Credits input; legacy upload behind OFF flag |
| Phase 4 — Full Verification & Bug Fixes | *(this commit)* | Fixed `main.py` 500 on Pydantic `ValueError`, moved `ocr_cache` to `runtime_data/`, fixed `CO5` LO starvation on multi-CO modules, fixed quoted-title VIT book parser, wired `UploadScreen.tsx` `past_results` into AAP Section 3, fixed `document_prefill_service` `"NA"` & hardcoded prereqs |

---

## 2. Full Backend Regression (All 29 Test Files) & Frontend Build

Every `backend/tests/test_*.py` file was executed individually with a **90 s per-file timeout**.

### 2.1 Backend Test Matrix (29 Files)

| Test File | Initial Run | Duration | After Verification Fixes | Notes / Root Cause for Non-Passing Legacy Tests |
|---|---:|---:|---:|---|
| `test_analytics.py` | PASS (4 passed) | 12.44s | **PASS** | — |
| `test_approve_all_and_dedupe.py` | PASS (4 passed) | 13.46s | **PASS** | — |
| `test_auth_password.py` | FAIL (2 failed, 7 passed) | 16.41s | **FIXED → PASS (9/9, 15.99s)** | **Real bug fixed in `backend/main.py`**: `validation_exception_handler` passed raw `exc.errors()` (containing `ValueError`) to `JSONResponse` without `jsonable_encoder`, turning HTTP 422 into HTTP 500. |
| `test_auto_mapping_and_qp.py` | PASS (6 passed) | 10.20s | **PASS** | — |
| `test_bundle_summary.py` | ERROR (4 setup errors) | 11.22s | Legacy DB-fixture test | `setUpClass` asserts pre-seeded DB rows `PE090` and `ML101` must already exist in the connected Supabase DB. |
| `test_external_verifier.py` | FAIL (1 failed, 10 passed) | 3.23s | Superseded assertion | Legacy pre-Phase-C test expects 7 hardcoded ML scenarios (`"Email Spam"`, `"Naive Bayes"`, `"Q-Learning"`) even when no course/modules are provided; Phase C intentionally removed hardcoded ML scenarios to stop cross-course leakage. |
| `test_handbook_leak.py` | PASS (2 passed) | 11.98s | **PASS** | — |
| `test_json_parsing_and_recovery.py` | PASS (5 passed) | 3.68s | **PASS** | — |
| `test_leak_scanner.py` | PASS (3 passed) | 35.68s | **PASS** | — |
| `test_mapping_engine_comprehensive.py` | PASS (7 passed) | 18.54s | **PASS** | — |
| `test_p0_p1_regressions.py` | PASS (19 passed) | 20.49s | **PASS** | — |
| `test_phase_a_mappings.py` | PASS (5 passed) | 5.43s | **PASS** | Re-verified in combined run (`29/29 passed`). |
| `test_phase_b_detailed_syllabus.py` | PASS (2 passed) | 5.36s | **PASS** | Re-verified in combined run. |
| `test_phase_c_aap_sec1_3.py` | PASS (1 passed) | 5.42s | **PASS** | Re-verified in combined run. |
| `test_phase_d_aap_sec4.py` | PASS (1 passed) | 5.01s | **PASS** | Re-verified in combined run. |
| `test_phase_e_aap_sec5_12.py` | PASS (1 passed) | 5.79s | **PASS** | Re-verified in combined run. |
| `test_phase1_programme_structure.py` | PASS (11 passed) | 5.87s | **PASS** | Re-verified in combined run. |
| `test_phase2_detailed_syllabus_studio.py` | PASS (4 passed) | 9.65s | **PASS** | Re-verified in combined run. |
| `test_phase2a_aap.py` | PASS (7 passed) | 24.18s | **PASS** | — |
| `test_phase3_aap_integration.py` | PASS (4 passed) | 24.01s | **PASS** | Re-verified in combined run. |
| `test_priority1_handbook_bundle.py` | FAIL (4 failed) | 55.96s | Superseded assertions | Pre-Phase-2/3 test asserts: (1) downloading unapproved handbook returns 200 (now intentionally blocked with 422), (2) QP filename is `*_5_Question_Paper.docx` (now `*_MidSemesterExamination.docx`), (3) 4 files / `complete` on forced failure (now `partial`). |
| `test_priority2_grounding.py` | TIMEOUT (>90s) | 90.01s | Heavy 15-DOCX + RAG suite | Runs full 3-course 15-DOCX + RAG embedding + PDF parsing pipeline against remote DB; exceeds 90s per-file budget. |
| `test_question_paper_configuration.py` | FAIL (1 failed, 9 passed) | 4.86s | Untouched QP Studio | Expects single-line `"Semester VII – INFT - Mid Semester Assessment – 2"` in paragraph 1 (QP header split across lines; QP Studio untouched per scope). |
| `test_question_paper_diversity.py` | FAIL (1 failed) | 4.76s | Untouched QP Studio | Pairwise token similarity between Q2 & Q11 in deterministic fallback was `0.7778` vs threshold `< 0.75` (QP Studio untouched per scope). |
| `test_question_paper_dynamic.py` | PASS (4 passed) | 4.96s | **PASS** | — |
| `test_question_paper_pipeline.py` | ERROR (DB drop) → re-run: 6 passed, 1 failed | 106.46s | Untouched QP Studio | Re-run passed 6/7; only `test_03_oversized_file_rejected` asserted HTTP `400` while commit `c44eac352` intentionally returns HTTP `413 Payload Too Large`. |
| `test_question_types_and_generation.py` | FAIL (2 failed, 11 passed) | 16.92s | Untouched QP Studio | (1) Expects `"Insufficient source"` wording whereas QP generator emits `"No source for this topic"`; (2) `regenerate_single_question` omits `"id"` key (QP Studio untouched per scope). |
| `test_resilience_and_performance.py` | PASS (4 passed) | 11.85s | **PASS** | — |
| `test_review_hub_documents.py` | FAIL (1 failed, 4 passed, 1 skipped) | 46.94s | **FIXED → PASS (5 passed, 1 skipped, 55.97s)** | **Real bug fixed in `document_prefill_service.py`**: `course_info.prerequisites_for` defaulted to `"NA"` (blocking `approve-all` with HTTP 400) and `prerequisites` had a hardcoded `"CE2021, SC2041"` fallback. Replaced both with `"Faculty to enter: ..."` and wired `confirmed_structure_facts`. |

**Combined Core Phase 1–3 & Phase A–E Verification After All Fixes:** `29 passed, 3 warnings in 37.89s`.

### 2.2 Frontend Production Build
```
> vite build
✓ 2330 modules transformed.
dist/index.html                     1.19 kB │ gzip:   0.58 kB
dist/assets/index-BN46_8eh.css    113.87 kB │ gzip:  18.38 kB
dist/assets/index-BPpQutLU.js   1,201.75 kB │ gzip: 323.51 kB
✓ built in 20.48s (0 TypeScript / bundler errors)
```

---

## 3. End-to-End Real-PDF Verification (`PCIT15T` & `PCIT03T`)

Executed via `qa/verify_full_e2e_and_references.py` against the **real** `INFT_NEP_R2023_Programme-Structure_1-June-2026.pdf` (**no mocks** for `scan_structure`).

| Metric | `PCIT15T` (Machine Learning) | `PCIT03T` (Computer Graphics) |
|---|---|---|
| Structure Match | `exact_code`, pages `[6, 7, 10, 16, 20, 24]` | `exact_code`, pages `[6, 10, 16, 24]` |
| NEP Vertical / Semester | `PC_PCC` / Sem `5` (`TE Sem. V`) | `PC_PCC` / Sem `5` (`TE Sem. V`) |
| Theory Hours / Credits | `2 hrs/wk` (`30 hrs` total == DS `30 hrs`) / `2 credits` | `2 hrs/wk` (`30 hrs` total == DS `30 hrs`) / `2 credits` |
| Paired Practical Course | `PCIT15P` (`2 hrs/wk`, `1 credit`) | `PCIT03P` (`2 hrs/wk`, `1 credit`) |
| Weekly Lecture Rows | **15 rows** (total `30 hrs`) | **15 rows** (total `30 hrs`) |
| Lab Rows | **3 topic-matched rows** | **3 topic-matched rows** |
| Theory ISA / MSE / ESE / Total | `15 / 20 / 40 / 75` | `15 / 20 / 40 / 75` |
| Practical ISA / MSE / ESE / Total | `25 / -- / 25 / 50` | `25 / -- / 25 / 50` |
| Matrix Parity (`AAP == Detailed Syllabus`) | **CO-PO: EXACT (6 COs) \| CO-PSO: EXACT (6 COs)** | **CO-PO: EXACT (6 COs) \| CO-PSO: EXACT (6 COs)** |
| Leak Scanner (AAP / DS / Handbook / Audit) | `0 / 0 / 0 / 0` leaks | `0 / 0 / 0 / 0` leaks (incl. 0 ML leaks) |
| Generated Artifacts | `qa/e2e_outputs/PCIT15T_{1_AAP,2_Lecturer_Handbook,3_Detailed_Syllabus,4_Question_Paper_Audit}.docx` | `qa/e2e_outputs/PCIT03T_{1_AAP,2_Lecturer_Handbook,3_Detailed_Syllabus,4_Question_Paper_Audit}.docx` |

### 3.1 AAP Placeholder Counts per Section

| AAP Section | `PCIT15T` (`NA` / `FTE` / `FTC` / `FTA`) | `PCIT03T` (`NA` / `FTE` / `FTC` / `FTA`) |
|---|---:|---:|
| Header / Title (T0) | `0 / 0 / 0 / 0` | `0 / 0 / 0 / 0` |
| 1.a–1.e Objectives, COs, CO-LO, CO-PO, CO-PSO | `0 / 0 / 0 / 0` | `0 / 0 / 0 / 0` |
| 1.f–1.h Scheme, Exam, Faculty, Office Hours | `0 / 0 / 0 / 0` | `0 / 0 / 0 / 0` |
| 2.a–2.d Syllabus, Prereqs, Future, Scenarios | `0 / 1 / 0 / 0` | `0 / 1 / 1 / 0` |
| 3 Past Results (T32–T34) | `3 / 2 / 0 / 0` | `3 / 2 / 0 / 0` |
| 4.a–4.i Resources, Books, Papers, MOOCs | `0 / 2 / 2 / 0` | `0 / 3 / 3 / 2` |
| 5 Lesson Plan (T68–T69) | `0 / 0 / 0 / 0` | `0 / 0 / 0 / 0` |
| 6–10 Rubrics, ISE, Activities (T71–T82) | `0 / 0 / 0 / 0` | `0 / 0 / 0 / 0` |
| Annexure (T88) | `0 / 0 / 0 / 0` | `0 / 0 / 0 / 0` |
| **TOTAL** | **`3 NA / 5 FTE / 2 FTC / 0 FTA`** | **`3 NA / 6 FTE / 4 FTC / 2 FTA`** |

*(Note: The 3 `NA` cells in Section 3 T32 header are pre-existing template year-column headers where prior-year data was not provided; `FTE` = `Faculty to enter`, `FTC` = `Faculty to confirm`, `FTA` = `Faculty to add`.)*

---

## 4. Section-by-Section Reference Comparison (`PCIT03T` Computer Graphics)

### 4.1 CG Detailed Syllabus vs `R24NEP_PCIT03T_Computer Graphics_ST.docx`

| Section | Generated Studio DOCX | Official VIT Reference | Status / Action |
|---|---|---|---|
| Metadata Header | `PCIT03T`, `Computer Graphics`, `PC_PCC`, `Knowledge & Skill`, `VSEC01T (Structured Programming, Sem 1)`, `IT68T`, `Sem 5` | Same fields | **Exact match** (plus resolved Sem 1 title from real INFT PDF) |
| Table 0 (Contact Hours & Credits) | `PCIT03T` (`2 / -- / 2 / --`) + `PCIT03P` (`-- / 2 / -- / 1`) | `PCIT03T` only (`2 / -- / 2 / --`) | **Intentional improvement**: includes paired lab `PCIT03P` from real INFT PDF |
| Table 1 (Assessment Guidelines) | Theory `15/20/40/75` + Practical `25/--/25/50` | Theory `15/20/40/75` | **Exact match** + paired lab row |
| Course Outcomes (T2) | 6 COs with verb-based Bloom's (`Understanding`..`Creating`) | 6 COs (`Remembering`..`Evaluating`) | Aligned structure; deterministic offline phrasing when `allow_llm=False` |
| Syllabus Modules (T3) | 6 modules, `2+8+8+6+4+2 = 30 hrs`, `CO's Mapped` col | 6 modules, `30 hrs`, `CO's Mapped` col | **Exact match** (`8x5` table) |
| Suggested Practicals (T4) | 3 practicals table (`4x2`) | Not included in theory-only ref | Optional Studio block when practicals supplied |
| CO-LO-PI (T5), CO-PO (T6), CO-PSO (T7) | All 6 COs populated, `/36` fractions, 3 PSO cols, blank empty cells | All 6 COs populated, `/36` fractions, 3 PSO cols | **FIXED CODE BUG**: Initially `CO5` was completely blank because Modules 3 & 4 both had `mapped_cos=['CO3','CO5']` and `generate_learning_outcomes` assigned all LOs to `mapped_cos[0]`. Fixed to distribute LOs across multi-CO modules (`CO5` now has 6 LOs and non-empty CO-PO/CO-PSO rows!). |
| Annexure (T8) | `7x3` module-wise LO + Assessment Criteria + `ISA/MSE/ESE/LAB` | `7x3` identical schema | **Exact structural match** |

### 4.2 CG AAP vs `CG AAP odd 26-27_Final.docx`

| Section | Generated AAP | Official CG Reference AAP | Status / Action |
|---|---|---|---|
| 0 Header (T0) | `PCIT03T`, `Computer Graphics`, `TE Sem. V`, Faculty & Cluster Mentor | Same structure | **Exact match** |
| 1.a Objectives (T3) | Grounded in CG modules | Had copy-paste leftovers from Database Management | **Generated is cleaner** (0 domain leaks) |
| 1.b–1.e COs & Matrices (T5–T11) | Verbatim copy of Approved Detailed Syllabus; `CO1..CO6` all populated | Same structure (`7x3`, `7x2`, `8x13`, `7x4`) | **Exact parity** with Detailed Syllabus |
| 1.f Scheme & Exam (T14–T18) | `PCIT03T` (`2 cr`, `15/20/40/75`) + `PCIT03P` (`1 cr`, `25/-/25/50`), ESE Bloom % sums to 100% | Same values (Ref T18 had `"Big Data Analytics"` leak) | **Generated is cleaner & exact** |
| 2.a Syllabus Weightage (T24) | 6 modules totaling `30 hrs`, ISA/MSE/ESE % weightages + all 36 LOs | Same 7-column structure | **Exact hours match** |
| 2.b–2.c Prereqs & Future (T26, T28) | `VSEC01T (Structured Programming)` resolved to `Sem 1`; unresolved `IT68T` marked `Faculty to confirm title/semester` | Manual entries | Matches Phase 3 rule (no invented titles/semesters) |
| 3 Past Results (T32–T33) | Populates `2025-26 | AN | 94.2%` from Faculty Details form | `NA` placeholders | **FIXED CODE BUG**: `aap_generator.py` previously ignored `UploadScreen.tsx`'s `{previous_year, pass_percentage, remarks}` shape and printed `"Faculty to enter"` even when filled! |
| 4.a Textbooks & 4.b Reference Books (T36, T38) | Clean `Title | Author | Publisher | Edition | 1 to 6 | Faculty to confirm` | Same columns | **FIXED CODE BUG**: `parse_textbook_citation()` previously put `"Hearn & Baker"` / `"D. Rogers"` in the Title column and `"Faculty to confirm"` in Author for quoted VIT citations (`Author, “Title”, Edition, Publisher`). Fixed cleanly! |
| 4.c–4.i E-Books, Papers, MOOCs | Offline (`allow_network=False`) shows clean `Faculty to add` / `Faculty to enter` slots (zero hallucinated DOIs/URLs) | Populated manually | Expected when offline; live verification populates when network is enabled |
| 5 Lesson Plan (T68–T69) | Semester dates `2026-07-13` to `2026-11-14` (`15` weeks), **15 weekly lecture rows (`30 hrs`)**, MSE-1/MSE-2 rows, **3 topic-matched Lab rows** | 6 rows in draft reference | **Meets full 15-week VIT schedule** |
| 6–10 Rubrics, ISE, Practicals | `ISA=15M` split matches `15/20/40/75` scheme; 3 CG labs mapped to Modules 2/3/4 & CO2/CO3 | Same rubric structure | **Exact scheme alignment** |
| Annexure (T88) | Verbatim copy of Approved Detailed Syllabus Annexure (`7x3`) | `7x3` table | **Exact parity** |

---

## 5. DOCX Rendering (PDF & PNG Visual Verification)

- **Toolchain Used:** `python-docx` → structured HTML (preserving `gridSpan`/`vMerge` merged cells, table borders, shading, bold/italic styles) → **Microsoft Edge Headless** (`msedge.exe --headless=new --print-to-pdf`) → **PyMuPDF (`pymupdf`)** at `130 DPI` PNG (`qa/render_docx_to_pdf_png.py`).
- **Why not Word COM?** Microsoft Word 16.0 (`WINWORD.EXE`) is installed, but launching `Word.Application` COM in a non-interactive background session hung indefinitely waiting on an interactive Office/OneDrive dialog. Edge Headless + PyMuPDF converted all DOCX files cleanly in ~8 seconds.
- **Rendered Pages Inspected Visually:**
  - **CG AAP (`PCIT03T_1_AAP.pdf`, 14 pages):**
    - Header & 1.a–1.b: `qa/e2e_outputs/rendered_pages/PCIT03T_1_AAP_p01_header.png`
    - 1.c–1.e CO-LO-PI, CO-PO, CO-PSO Matrices: `qa/e2e_outputs/rendered_pages/PCIT03T_1_AAP_p02_matrices.png`
    - Section 3 Past Results & Section 4.a–4.e Books/Papers: `qa/e2e_outputs/rendered_pages/PCIT03T_1_AAP_p07_sec4_books.png`
    - Section 5 Consolidated Lesson Plan (Weeks 1–6 + Labs + MSE-1): `qa/e2e_outputs/rendered_pages/PCIT03T_1_AAP_p09_lesson_plan.png`
    - Section 9–12 Practicals, Signatures & Annexure Header/Rows: `qa/e2e_outputs/rendered_pages/PCIT03T_1_AAP_p12_annexure.png` and `PCIT03T_1_AAP_p13_annexure_rows.png`
  - **CG Detailed Syllabus (`PCIT03T_3_Detailed_Syllabus.pdf`, 7 pages):**
    - Header, Contact Hours, Assessment Scheme, Preamble, COs: `qa/e2e_outputs/rendered_pages/PCIT03T_3_Detailed_Syllabus_p01_header.png`
    - Suggested Practicals, CO-LO-PI & CO-PO Matrix: `qa/e2e_outputs/rendered_pages/PCIT03T_3_Detailed_Syllabus_p04_matrices.png`
    - Annexure: `qa/e2e_outputs/rendered_pages/PCIT03T_3_Detailed_Syllabus_p05_annexure.png`
  - **ML AAP (`PCIT15T_1_AAP.pdf`, 12 pages):**
    - `PCIT15T_1_AAP_p01_header.png`, `p02_matrices.png`, `p06_sec4_books.png`, `p08_lesson_plan.png`, `p11_annexure.png`

---

## 6. Performance, Async Polling & `uvicorn --reload` Safety

Executed via `qa/verify_async_timings.py` against the real FastAPI `app` and PostgreSQL database:

### 6.1 Start → Poll → Download HTTP Timings (Limit: `< 30.00 s` per request)

| Step / Endpoint | Pattern | HTTP Status | Measured Duration | `< 30 s` Check |
|---|---|---:|---:|:---:|
| Cold `scan_structure()` (34-page real INFT PDF, uncached) | PDF parse | — | **7.81 s** | PASS |
| `POST /api/structure/scan` (real INFT PDF, warm cache) | Upload + scan | `200` | **0.58 s** | PASS |
| `POST /api/detailed-syllabus/generate-job` | Studio **START** | `200` | **0.10 s** | PASS |
| `GET /api/detailed-syllabus/jobs/{job_id}` (×2 polls, max) | Studio **POLL** | `200` | **0.32 s** | PASS |
| `POST /api/detailed-syllabus/{id}/approve` | Studio Approve | `200` | **0.54 s** | PASS |
| `GET /api/detailed-syllabus/{id}/download-docx` | Studio **DOWNLOAD** | `200` | **2.33 s** | PASS |
| `POST /api/courses` (links `approved_detailed_syllabus_id`) | Create course | `201` | **0.23 s** | PASS |
| `POST /api/structure/confirm/{course_id}` | Confirm facts | `200` | **0.25 s** | PASS |
| `POST /api/generate/{course_id}` | AAP **START** | `200` | **0.23 s** | PASS |
| `GET /api/generate/status/{job_id}` | AAP **POLL** | `200` | **0.12 s** | PASS |
| `POST /api/generate/{course_id}/documents/job` | Bundle **START** | `200` | **0.09 s** | PASS |
| **Max Single HTTP Request** | — | — | **2.33 s** | **PASS (< 30 s)** |

### 6.2 `uvicorn --reload` File-Watcher Safety
- Verified all **11** runtime write paths (`DATA_ROOT`, `UPLOADS_DIR`, `EXPORTS_DIR`, `EXTRACTION_CACHE_DIR`, `VERIFICATION_CACHE_DIR`, `REFERENCE_MATERIALS_DIR`, `PROGRAM_CATALOGUES_DIR`, `STRUCTURE_CACHE_DIR`, `JOB_STATE_DIR`, `LOGS_DIR`, and `OCR_CACHE_DIR`) resolve under `CourseCraft/runtime_data/...`, **strictly OUTSIDE `CourseCraft/backend/`**.
- **Gap Closed:** `backend/app/services/reference_material_service.py::get_ocr_cache_dir()` previously wrote to `backend/storage/ocr_cache` inside `backend/`. Moved to `runtime_data/ocr_cache` so OCR runs never trigger `uvicorn --reload` mid-request (`Failed to fetch`).

---

## 7. Remaining `"Faculty to enter"` / `"Faculty to confirm"` / `"Faculty to add"` Fields & UI Locations

| Placeholder in Generated DOCX | AAP / DS Section | Where the Faculty Enters / Confirms It in the UI |
|---|---|---|
| `Faculty to enter: v-Refer link` / `Teams / microsite link` | AAP Section 1 (Advice to Students) | **Review Hub → AAP → Course Info / Resources** (or inline editor before Approve) |
| `Faculty to enter: Prerequisite topics` | AAP Section 2.b (Prerequisites) | **Detailed Syllabus Studio → Course Info (Prerequisites)** or **Review Hub → AAP → Syllabus & Prerequisites (`2.b`)** |
| `Faculty to confirm title/semester` | AAP Section 2.b / 2.c (codes not present in the uploaded Structure PDF, e.g., `IT68T`) | **Review Hub → AAP → Prerequisites / Future Courses (`2.b` / `2.c`)** or **Detailed Syllabus Studio → Course Info** |
| `Faculty to enter: past pass %` / `topper marks` (prior year 2 & 3 columns) | AAP Section 3 (Past Results T32 & Division C in T33) | **New Course / AAP Setup (`UploadScreen`) → Faculty Details → Past Results** (fills Year 1 + Div A/B); additional historical years & Division C in **Review Hub → AAP → Past Results (`sec_3`)** |
| `Faculty to confirm` (Library availability & missing edition) | AAP Section 4.a & 4.b (Textbooks / Reference Books) | **Detailed Syllabus Studio → Resources (Textbooks / Reference Books)** or **Review Hub → AAP → Learning Resources (`sec_4`)** |
| `Faculty to enter: E-book Title & URL` | AAP Section 4.c (E-Books) | **Review Hub → AAP → Learning Resources (`sec_4`)** |
| `Faculty to add: Verified recent research paper` / `Problem statements` | AAP Section 4.d & 4.e (when offline / unverified) | **Review Hub → AAP → Learning Resources (`sec_4`)** (auto-populated when live Crossref/OpenAlex verification runs with network enabled) |
| `Faculty to enter: Organization / Company` / `Verified event date` | AAP Section 4.f–4.h (Industries / Guest Speakers / Competitions) | **Review Hub → AAP → Learning Resources (`sec_4`)** |
| `Faculty to enter: Refresher / training course`, `Best practice`, `NPTEL / YouTube link`, `Verified MOOC course` | AAP Section 4.m–4.p | **Review Hub → AAP → Learning Resources (`sec_4`)** |
| `Faculty to confirm` / `Faculty to enter` (V-refer upload status & date) | AAP Sections 11 & 12 (Course Material / Lecture Guide) | **Review Hub → AAP → Sections 10–12 (`sec_10_12`)** |

---

## 8. Manual Browser Verification Checklist (For Faculty)

Start backend & frontend locally (e.g., backend on `http://127.0.0.1:8000` with `uvicorn main:app --reload`, frontend on `http://localhost:5173` with `npm run dev`), then follow each step:

1. **Login**
   - **Click:** Open `http://localhost:5173`, enter faculty email & password, click **Sign In**.
   - **Expected:** Redirects to Dashboard; sidebar shows **Detailed Syllabus** tab alongside **New Course (AAP)** and **Question Paper Studio**.
2. **Open Detailed Syllabus Studio & Upload Programme Structure PDF**
   - **Click:** In the left sidebar, click **Detailed Syllabus**.
   - **Click:** Under **1. Programme Structure PDF**, drop or select `INFT_NEP_R2023_Programme-Structure_1-June-2026.pdf`.
   - **Expected:** Scanner completes in `< 10 s` (cold) or `< 1 s` (cached), showing the **Extracted Facts Card** with catalogue count (`156 courses`) and a search bar.
3. **Search Course, Edit & Confirm the Extracted Facts Card**
   - **Click:** Type `PCIT03T` (or `Computer Graphics`, or `PCIT15T` / `Machine Learning`) in the search box and select the course.
   - **Verify:** Card displays `Vertical: PC_PCC`, `Semester: 5`, `Theory: 2 hrs / 2 credits`, `Paired Lab: PCIT03P (2 hrs / 1 credit)`, `Theory ISA/MSE/ESE = 15/20/40/75`, `Practical = 25/--/25/50`, and source page numbers.
   - **Click:** Optional: edit a field to verify inline editing works; then click **Confirm Extracted Facts**.
   - **Expected:** Badge turns green (`Confirmed`); the **Generate Detailed Syllabus** button unlocks once syllabus hours validate.
4. **Input Syllabus Modules & Validate Hours**
   - **Click:** Under **2. Syllabus Content**, upload `R24NEP_PCIT03T_Computer Graphics_ST.docx` (or paste modules for `PCIT15T`), OR click **Import Existing .docx**.
   - **Verify:** Module hours sum to `30 hrs` (`2 × 15`). If you temporarily change a module's hours so the sum is != 30, verify an error banner appears with a **Apply Proportional Fix** button and generation is blocked until confirmed.
5. **Generate, Review & Approve Detailed Syllabus**
   - **Click:** Click **Generate Detailed Syllabus** (starts async job).
   - **Expected:** Progress bar polls `/api/detailed-syllabus/jobs/{job_id}` without freezing or `Failed to fetch`, then opens the 8-section workspace (Preamble, Objectives, COs, Modules, LOs, Matrices, Annexure, Resources).
   - **Click:** Review any section (test editing one line and clicking **Save**), then click **Approve & Freeze Version** and **Download .docx**.
   - **Expected:** Status changes to **Approved (Frozen)** v1; `.docx` downloads cleanly; any subsequent edit forks **Draft v2** while keeping Approved v1 immutable.
6. **Generate AAP (Confirm No Credits Field & Blocking Gate)**
   - **Click:** In the left sidebar, click **New Course / Upload (AAP)**.
   - **Verify:** There is **NO** `Credits` input field and **NO** separate Syllabus / Marking Scheme PDF dropzones.
   - **Click:** Select your **Approved Detailed Syllabus** (`PCIT03T` v1) from the dropdown.
   - **Expected:** Confirmed Structure Facts auto-load into the `ExtractedFactsCard` (green `Confirmed` badge). (Test gate: if you pick a Draft or leave facts unconfirmed, **Generate** stays blocked with a clear message.)
   - **Fill:** Enter Faculty Name(s), Divisions (`A, B`), Batches (`A1, A2, B1, B2`), Office Hours, Semester Start/End Dates, Cluster Mentor, and Past Results (`2025-26`, `94.2%`).
   - **Click:** Click **Generate AAP & Course Package**.
   - **Expected:** Starts background job (`POST /api/generate/{course_id}` returns immediately), transitions to **Agent Pipeline** screen polling live progress without `Failed to fetch` or server reloads.
7. **Review Hub & Bulk Download**
   - **Click:** When generation completes, open **Review Hub**.
   - **Verify:**
     - **Detailed Syllabus** tab shows pre-approved (matches Studio Approved v1).
     - **Curriculum Mapping** tab is pre-approved and never blocks export.
     - **AAP**, **Lecturer Handbook**, and **Question Paper Audit** show domain-accurate sections (zero ML/template leaks for `PCIT03T`; Past Results `94.2%` appears in Section 3; Textbooks show Title & Author cleanly in Section 4.a/4.b).
   - **Click:** Edit any `"Faculty to enter"` cell (e.g., Prerequisite topics in `2.b`), click **Approve All** on each document, then open **Output / Download**.
   - **Click:** Click **Download All (.zip)** (and individual `.docx` downloads).
   - **Expected:** ZIP downloads cleanly containing `1_AAP.docx`, `2_Lecturer_Handbook.docx`, `3_Detailed_Syllabus.docx`, `4_Question_Paper_Audit.docx`, and `MidSemesterExamination.docx`. Open `1_AAP.docx` and `3_Detailed_Syllabus.docx` in Microsoft Word and confirm identical CO-PO (`/36`) and CO-PSO matrices and 15 weekly lecture rows (`30 hrs`).

---

## 9. What Could NOT Be Verified

1. **Interactive Live Browser Click-Through:** Did not drive a live browser session against running Uvicorn + Vite + Supabase servers (provided the exact Faculty Manual Browser Checklist in Section 8 above).
2. **Live External Groq LLM Calls & Live Network Resource Verification:** The automated E2E and timing scripts ran with `allow_llm=False` / `allow_network=False` (and mocked `run_pipeline` in the HTTP timing script) so tests remain deterministic and do not consume external API quota. Live Groq wording quality (e.g., `1.a` objectives, `2.d` real-life scenarios) and live Crossref/Open Library HTTP-200 paper verification were not exercised against external APIs during this run.
3. **Native Microsoft Word Visual Pagination:** Microsoft Word 16.0 COM hung in non-interactive Session 0 when opening DOCX files; visual PDF/PNG verification was performed via `python-docx` → HTML → Microsoft Edge Headless PDF → PyMuPDF PNG instead. Exact Word line-wraps, page breaks, and header/footer margins should be visually spot-checked by opening `qa/e2e_outputs/PCIT03T_1_AAP.docx` and `PCIT03T_3_Detailed_Syllabus.docx` directly in Microsoft Word.
4. **Legacy / Out-of-Scope Test Files:**
   - `test_priority2_grounding.py` exceeded the 90 s per-file timeout (15-DOCX + RAG embedding suite).
   - `test_bundle_summary.py` requires pre-seeded `PE090` & `ML101` rows in the connected DB.
   - `test_question_paper_configuration.py`, `test_question_paper_diversity.py`, `test_question_paper_pipeline.py` (1/7), and `test_question_types_and_generation.py` (2/13) have pre-existing failures inside Question Paper Studio, which was explicitly left untouched per instructions.
   - `test_external_verifier.py` (1/11) and `test_priority1_handbook_bundle.py` (4/4) assert superseded pre-Phase-2/3 behavior (hardcoded ML scenarios, unapproved export allowed, old QP filename).
