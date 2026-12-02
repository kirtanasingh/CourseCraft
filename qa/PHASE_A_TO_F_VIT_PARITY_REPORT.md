# CourseCraft — Phases A–F VIT Reference Parity Report

**Date:** 2026-12-02  
**Reference Documents:** `CG AAP odd 26-27_Final.docx`, `R24NEP_PCIT03T_Computer Graphics_ST.docx`, `R23_IT34T_ BDA_Data Analytics_ST.docx`, `Latest_AAP _Odd Sem 2026-2027.docx`  
**Verified Real Courses:**
1. **ML005 — Machine Learning** (`d3e8ae3a-7f50-42fa-bb29-e7206a8f0ab7`, 6 Modules, 45 hrs, 6 COs, 27 LOs, custom 100M marking scheme)
2. **OS003 — Operating Systems** (`dccc2081-6861-4cb1-bbd3-ef3dcadcb658`, 6 Modules, 36 hrs, 6 COs, 24 LOs, VIT 75M+25M scheme)

---

## 1. Local Git Commits (Per Phase — Not Pushed or Deployed)

| Phase | Scope | Commit |
|---|---|---|
| **Phase A** | Single-source `compute_mappings(course)`, `N = total LOs`, 3 PSO columns, blank empty cells, clean official PIs | `4b2ec85de` |
| **Phase B** | Detailed Syllabus (`R24NEP_PCIT03T` structure: Vertical/Sub-Vertical, `CODE (Course Name)` prereqs, verb-based Blooms, `CO's Mapped` 5th col, module Annexure, interview-page exclusion) | `36306b88b` |
| **Phase C** | AAP Sections 1–3 (Cluster Mentor, 1.f Bloom % split summing to 100%, 1.g/1.h/2.b/2.c/Sec 3 `Faculty to enter`, 2.d module-specific scenarios) | `6f8c46e7c` |
| **Phase D** | AAP Section 4 Resources (`Faculty to confirm` library, ≥5 papers / `Faculty to add`, 1-line problem statements + `✔`, dated competitions, live URLs only, clean 4.j) | `2317866d7` |
| **Phase E** | AAP Sections 5–12 (15-week Lesson Plan with MSE & Lab rows, exact marking-scheme rubrics, synced weekly assignments, topic-matched practicals, Sec 10–12) | `24a5f305a` |
| **Phase F** | Final verification, rendered inspection PDF/PNGs, audit metrics & faculty input map | *(this commit)* |

---

## 2. Automated Verification & Regression Suite

All **30 / 30** tests pass (`backend/venv/Scripts/python.exe -m pytest`):
- `tests/test_phase_a_mappings.py` (5 passed — includes exact `R24NEP_PCIT03T` CG reproduction, dynamic `N = len(LOs)`, LO-to-CO ownership fix, AAP==DS parity, PI leak scanner)
- `tests/test_phase_b_detailed_syllabus.py` (2 passed)
- `tests/test_phase_c_aap_sec1_3.py` (1 passed)
- `tests/test_phase_d_aap_sec4.py` (1 passed)
- `tests/test_phase_e_aap_sec5_12.py` (1 passed)
- `tests/test_mapping_engine_comprehensive.py` (7 passed)
- `tests/test_auto_mapping_and_qp.py` (6 passed)
- `tests/test_phase2a_aap.py` (7 passed)

---

## 3. Audit Metrics on Regenerated Real Courses

| Metric | ML005 (Machine Learning) | OS003 (Operating Systems) |
|---|---|---|
| **Total LOs (`N`)** | 27 (`CO-PO` & `CO-PSO` denominator `/27`) | 24 (`CO-PO` & `CO-PSO` denominator `/24`) |
| **Hours Totals (`AAP 2.a == DS T3`)** | `45 == 45` (`True`) | `36 == 36` (`True`) |
| **CO-LO Parity (`AAP T7 == DS T5`)** | `True` | `True` |
| **CO-PO Parity (`AAP T9 == DS T6`)** | `True` (blank empty cells) | `True` (blank empty cells) |
| **CO-PSO Parity (`AAP T11 == DS T7`)** | `True` (3 PSOs: `PSO 1..3`, 4 cols) | `True` (3 PSOs: `PSO 1..3`, 4 cols) |
| **Annexure Parity (`AAP T88 == DS T8`)** | `True` (6 module rows, 27 LOs) | `True` (6 module rows, 24 LOs) |
| **`NA` Count — Detailed Syllabus** | `0` | `0` |
| **`NA` Count — AAP** | `19` (15 from VIT-mandated `NA` rows for unplanned Open Book / Take Home / Other tests in Sec 8 T78) | `19` (same VIT-mandated Sec 8 unplanned tests) |
| **Leak Scanner Result** | `0` leaks in AAP, `0` real leaks in DS (only official VIT boilerplate `"each course faculty shall have..."`) | `0` leaks in AAP, `0` real leaks in DS |
| **Clickable OOXML Hyperlinks (AAP)** | `51` | `45` |
| **Total `Faculty to enter/add/confirm` (AAP / DS)** | `97` / `2` | `95` / `2` |

### `Faculty to enter / add / confirm` Breakdown by AAP Section

| AAP Section | ML005 | OS003 |
|---|---|---|
| Body Paragraphs (v-Refer & Teams links) | 2 | 2 |
| Header (Cluster Mentor) | 1 | 1 |
| 1.g Faculty Hours (Division / Lab batches) | 4 | 4 |
| 1.h Office Hours (Division / Day / Time / Venue) | 4 | 4 |
| 2.b Prerequisites (Semesters / missing courses) | 2 | 3 |
| 2.c Future Courses | 2 | 2 |
| 3. Past Results (Summary + Division-wise) | 15 | 15 |
| 4.a Textbooks & 4.b References (Library confirm) | 5 | 4 |
| 4.f Companies / 4.g Speakers / 4.h Competitions / 4.i & 4.k Top Uni Courses | 21 | 21 |
| 4.j Module Best Resource (Library confirm + V-refer) | 12 | 12 |
| 4.l Certifications / 4.m Training / 4.n Best Practices | 17 | 17 |
| 4.o NPTEL/YouTube Links & 4.p MOOCs | 6 | 4 |
| 5. Semester Duration (Start & End dates) | 2 | 2 |
| 11 & 12 V-refer Upload Records | 4 | 4 |

---

## 4. PSO Definitions Used & Source

Source: `VIT B.Tech IT/CE 3-PSO Programme Specification` (`backend/app/services/catalogue_service.py` -> `DEFAULT_IT_PSOS`, synced to `runtime_data/program_catalogues/*.json`):
1. **PSO1 — Core Software and Algorithmic Systems:** Analyze, design, and develop secure and efficient software applications, algorithmic solutions, and database architectures using modern programming paradigms.
2. **PSO2 — Data Intelligence and Applied Analytics:** Apply machine learning, data engineering, statistical modeling, and analytical frameworks to solve complex, multidisciplinary domain problems.
3. **PSO3 — Cloud, Systems and Network Infrastructure:** Design, deploy, and manage enterprise systems, operating platforms, cloud infrastructure, and network protocols ensuring high reliability and scalability.

*(4th PSO column `PSO 4` removed from catalogue, matrices, AAP Table 11, and Detailed Syllabus Table 7.)*

---

## 5. Fields Still Needing Faculty Input & Exact UI Location

| Missing / Confirmable Field | Document & Section | Where Faculty Enters It in CourseCraft UI |
|---|---|---|
| **Theory Faculty Name** | AAP Header (T0), 1.g (T20), Signatures (T86) | **Upload Screen (`UploadScreen.tsx`) -> Course Details form (`Faculty Name`)**, or **Review Hub -> AAP -> Course Details** |
| **Office Hours (Division, Day, Time, Venue)** | AAP 1.g (T20) & 1.h (T22) | **Upload Screen (`UploadScreen.tsx`) -> Office Hours multi-row table** (`Add Slot`), or **Review Hub -> AAP -> Course Details** |
| **Cluster Mentor Name** | AAP Header (T0) | **Review Hub -> AAP -> Course Details** *(not yet an input on UploadScreen)* |
| **v-Refer Link & Teams/Microsite Link** | AAP P6, P7 | **Review Hub -> AAP -> Course Details** *(not yet an input on UploadScreen)* |
| **Prerequisites (`CODE (Course Name)`) & Semesters** | DS Header (P4), AAP 2.b (T26) | Uploaded syllabus PDF OR **Review Hub -> Detailed Syllabus -> Course Info** / **AAP -> Course Details** |
| **Pre-requisite For / Future Courses** | DS Header (P5), AAP 2.c (T28) | **Review Hub -> Detailed Syllabus -> Course Info** *(not yet an input on UploadScreen)* |
| **Past Results (Target %, Past Pass %, Topper Marks, Division History)** | AAP Section 3 (T32, T33) | **Review Hub -> AAP -> Course Details / Past Results** *(no dedicated UploadScreen form yet)* |
| **Library Availability (`Faculty to confirm`)** | AAP 4.a (T36), 4.b (T38), 4.j (T54) | **Review Hub -> AAP -> Resources / Textbooks** |
| **Target Companies, Guest Speakers, Dated Competitions, Top-University Courses** | AAP 4.f–4.i, 4.k (T46–T52, T56) | **Review Hub -> AAP -> Resources** (verified URLs/dates only) |
| **Faculty Certifications, Training, Best Practices** | AAP 4.l, 4.m, 4.n (T58, T60, T62) | **Review Hub -> AAP -> Resources** (faculty-only institutional records) |
| **Verified NPTEL/YouTube Links & MOOCs (when offline/unfound)** | DS Online Refs, AAP 4.o (T64), 4.p (T66) | **Review Hub -> AAP -> Resources** (or enable live external verification during pipeline generation) |
| **Semester Start & End Dates** | AAP 5. Lesson Plan (T68), Sec 7 & 8 calendar dates | **Review Hub -> AAP -> Lesson Plan** *(not yet an input on UploadScreen)* |
| **V-refer Upload Status & Dates** | AAP 11 (T83), 12 (T85) | **Review Hub -> AAP -> Final Approval / V-refer** (filled after uploading to V-refer) |

---

## 6. What Could NOT Be Verified (Transparent Disclosure)

1. **Native LibreOffice / Microsoft Word DOCX-to-PDF rendering:** LibreOffice (`soffice`) is not installed in this environment, and headless Microsoft Word 16.0 COM hung on an interactive dialog prompt (cleanly terminated after timeout). To visually inspect the generated tables and layout, inspection PDFs and PNG page renders were generated from the exact regenerated DOCX tables/paragraphs via headless Microsoft Edge (`--print-to-pdf`) + `PyMuPDF` (`qa/test_exports/phase_f/rendered_pages/*.png`) and visually inspected. Final Word-native pagination/margins should be opened once in desktop Microsoft Word or LibreOffice Writer.
2. **Live HTTP 200 checks on external links during Phase F regeneration:** Phase F regeneration ran with `allow_external_network=False` (using the cached verifier data from `external_verifier_service.py`) so offline verification stayed deterministic and fast; live OpenAlex/Crossref/arXiv/MOOC HTTP 200 probing runs when `allow_external_network=True` during full pipeline execution.
