# CourseCraft – Phase 1 Reference Document Audit: AAP & Detailed Syllabus Improvements

**Audit Date:** 2026-12-01  
**Scope:** Strictly read-only audit (zero modifications to application code, DOCX templates, or database).  
**Status Legend:**  
- **PASS** — Current implementation matches the inspected reference documents.  
- **GAP** — Concrete mismatch, missing feature, hardcoded sample/ML fallback, or broken data flow confirmed by file inspection.  
- **NOT VERIFIED** — Cannot be established conclusively from the documents available in the workspace; requires user confirmation or additional official reference documents before implementation.

---

## 1. Reference Documents Found

### 1.1 Newly Supplied Reference Package (`AAP_and_Detailed_Syllabus.zip`)
Located at `AAP_and_Detailed_Syllabus.zip` (369,621 bytes) in the project root. All four requested reference files are present and readable:

| # | Filename (inside ZIP) | Document Type | Structure Summary | Hyperlinks (`w:hyperlink`) |
|---|---|---|---|---|
| 1 | `Latest_AAP _Odd Sem 2026-2027.docx` | Official blank VIT AAP Template (Odd Sem 2026-27) | 151 paragraphs, 89 tables, 1 section | 1 (Harvard CS50 Boeing example in 2.d) |
| 2 | `CG AAP odd 26-27_Final.docx` | Completed VIT AAP sample — *Computer Graphics* (`PCIT03T` / `PCIT03P`, Sem V INFT, Odd 2026-27, Dr. Santosh P. Tamboli) | 159 paragraphs, 90 tables, 12 sections | 40 clickable external hyperlinks |
| 3 | `R23_IT34T_ BDA_Data Analytics_ST.docx` | Detailed Syllabus — *Big Data Analytics* (`PEIT34T`, R23, Sem 7, Vertical PE) | 65 paragraphs, 6 tables, 1 section | 3 clickable online-resource links |
| 4 | `R24NEP_PCIT03T_Computer Graphics_ST.docx` | Detailed Syllabus — *Computer Graphics* (`PCIT03T`, R24NEP, Sem 5, Vertical `PC_PCC`) | 98 paragraphs, 8 tables, 1 section | 3 clickable online-resource links |

### 1.2 Previously Supplied / Existing Project Reference Documents Inspected
| Path | Type & Contents | Relevance |
|---|---|---|
| `templates/AAP template.docx` | Existing AAP base template (filled *Text, Web & Social Media Analytics* / `IT41T`, Sem VII INFT, Dr. Santosh Tamboli & Dr. Neha Kudu; 89 tables, 37 hyperlinks) | Currently cloned by `aap_generator.py` and regex-scrubbed; uses `/45` CO-PO/CO-PSO fractions |
| `templates/detailed syllabus.docx` | Existing Detailed Syllabus base template (filled TWSMA `IT41T & IT41P`, R-2023; 9 tables, 8 hyperlinks) | Currently cloned by `detailed_syllabus_generator.py`; uses `/45` CO-PO/CO-PSO fractions |
| `templates/audit.docx` | Official VIT Question Paper Audit template (`MSE-2`, Sem VII INFT; 8 tables) | Contains explicit 30:40:30 category criteria, Part A1/A2 module & Bloom tables, 0–4 score scale, compliance checklist |
| `templates/question paper format.docx` | Official VIT MSE Question Paper template (20 Marks / 45 min; Q1 any 2×5M, Q2 any 1×10M) | Confirms MSE question-wise structure & CO mapping footer |
| `templates/hand book.docx` | Official VIT Course Handbook template (1,040 paragraphs, 11 tables) | Secondary reference for shared LO/Assessment Criteria alignment |
| `tests/fixtures/First-Year IT R-2025.txt` & `tests/fixtures/First-Year Computer Engineering R-2025.txt` | Extracted text of official VIT R-2025 First-Year syllabi | Contains official VIT PI statements (108 PIs), official ISA/MSE/ESE narrative definitions, and 29 real CO-LO / CO-PO mapping tables using `n/N` fractions (`/26`, `/28`, `/48`, `/42`, `/35`, etc.) |
| `backend/storage/program_catalogues/*.json` (6 files) | Parsed PO1–PO12, PSO1–PSO4, and 108 PIs (`source: vit_syllabus_fixtures_r2025`) | Used by `catalogue_service.py` and `mapping_engine.py`; explicitly notes `missing_pos: [6, 7, 11]` (no PIs for PO6, PO7, PO11) |
| `data_samples/*_marking_scheme.pdf` (3 files) & `*_syllabus.pdf` (3 files) | Sample course inputs (`CE2021`, `CE3041`, `PE1011`) | Demonstrates real uploaded marking-scheme format (e.g., 40 Internal [15 MSE + 5/10 Assign + 10/15 Lab + 5 CP] + 60 External = 100) |
| `docs/paper_facts/figures/evidence_chain_worked_example.mmd` & `COURSECRAFT_PAPER_FACTS.md` | Project architecture documentation | Documents the currently implemented hours-based 1/2/3 rule (`>40%=3, 25–39%=2, 5–24%=1`) |
| `VIT_Course_Documents (1).zip` | Prior CourseCraft export bundle for `DWM301` (not a VIT policy spec) | Confirmed earlier output suffered from TWSMA template leakage (`Sem VII Division A and B (33 Students)`) and `/45` cells |
| `inspected_templates/*` | Pre-extracted XML & table breakdowns of the 5 templates | Confirms exact table indices in existing templates |

> **Missing standalone reference documents (see Section 10):** No standalone official VIT rubric PDF/DOCX for **ISA**, **MSE-1 / MSE-2**, or **ESE** (beyond what is embedded inside `Latest_AAP`, `CG AAP`, `templates/AAP template.docx`, `templates/audit.docx`, `templates/question paper format.docx`, and the R-2025 syllabus text fixtures) and no official VIT formula sheet/circular explaining the `/36` CO-PO/CO-PSO numerator derivation exist anywhere in the workspace.

---

## 2. Important Requirements Extracted from Each Reference Document

### 2.1 `Latest_AAP _Odd Sem 2026-2027.docx` (Blank Official VIT AAP Template — 89 Tables)
This is the clean Odd Sem 2026-27 template (same 89-table layout as `templates/AAP template.docx` without TWSMA sample text):
- **Header/Footer & Title Block (Table 0):** Course name + `(mention elective / core as per NBA)`, Semester, Program, `2026-27 Odd Semester`, and **two faculty roles**: `Faculty - Prof. ____ (Cluster Mentor) & Prof. ____`. Footer repeats Course, Semester, Program, Page.
- **VIT Academic Resources (Table 1):** Fixed institutional 4-column table (VMIS/ERP, V-Refer & V-Live, VIT Library, VAC & MOOC).
- **1.a Course Objectives (Table 3):** 3-domain NBA rubric — **Cognitive** (*know*), **Affective** (*think/care*), **Behavioural** (*able to do*). Followed by **Advice to Students**, **v-Refer Link**, **Creation of microsite or Teams link (Division wise)**, and **Collaboration Policy**.
- **1.b CO Statements & Module Mapping (Table 5):** `CO1–CO6 | Statements | Related Module/s`.
- **1.c CO-to-LO Mapping (Table 7):** `CO | Mapped to Learning Outcomes` (note: blank template has 5 CO rows CO1–CO5; `CG AAP` & `AAP template.docx` have 6 rows CO1–CO6).
- **1.d CO-to-PO Mapping (Table 9):** 12 columns `PO1–PO12` with short labels (`Knowledge A`, `Analysis`, ..., `Lifelong learning`), instruction explicitly reads `(As per new detailed Syllabus)`.
- **1.e CO-to-PSO Mapping (Table 11):** `PSO1–PSO4` (note: `CG AAP` & BDA/CG Detailed Syllabi use `PSO1–PSO3`), instruction explicitly reads `(As per new detailed Syllabus)`.
- **1.f Teaching & Examination Scheme (Tables 13–18):**
  - **Table 13:** Verticals checklist (`BSC/ESC`, `Program Courses`, `Multidisciplinary Courses`, `Skill Courses`, `HSSM`, `Experiential Learning`, `Liberal Learning`) with tick row.
  - **Table 14:** Teaching Scheme (`Theory/Practical/Tutorial` hrs) + Credits Assigned (`Theory/TW-Practical/Tutorial/Total`) with separate Theory & Lab rows.
  - **Table 15:** Examination Scheme (`Theory: ISA, MSE, ESE, Total` and `Practical: ISA, ESE, ORAL, Total`).
  - **Table 16 (`MSE-1*`), Table 17 (`MSE-2*`), Table 18 (`ESE#`):** Separate tables for `Subject Code | Subject Name | Q. No | Module wise % Distribution | Relevant to Bloom Taxonomy`.
  - **Mandatory Footnotes (`*` & `#`):** `* Recommended distribution: 30 Marks from Assignments, 40 marks based on assignments with slightly enhanced difficulty/complex, 30 marks from thought provoking` (ESE `#` says `assignments/MSE` for the 40%).
- **1.g Faculty-Wise L-P-T Distribution (Table 20):** Rows for Divisions `A`, `B`, `C`; columns `Lecture (Hrs.)`, `Practical (Batch 1–4)`, `Tutorial (Batch 1–4)`.
- **1.h Office Hours (Table 22):** Columns `Division | Day | Time (at least 1 Hr. / Division) | Venue (Office Room No.)` with **3 division rows (`A`, `B`, `C`)** and note: *"Office hours should be after academic hours of students."*
- **2.a Syllabus — Module-Wise Teaching Hours & % Weightage (Table 24):** `Module No. | Module Title & Brief Details | Teaching Hrs. | % Weightage (ISA | MSE | ESE) | Performance Indicator Mapping`, with nested `Learning Outcome-m.k` rows under each module (5 per module in blank template, 6 per module in `CG AAP`), plus a `Total` row and note *"As an attachment Annexure is required for assessment criteria of learning outcomes."*
- **2.b Prerequisites (Table 26), 2.c Relevance to Future Courses (Table 28), 2.d Real-Life Scenarios (Table 30).**
- **3 Past Results (Tables 32–33):** Target Dec 2026 + historical May 2025 / Dec 2024 / May 2024 passing % & topper marks; Division A/B/C teacher initials & % result (`CG AAP` adds a 3rd table: *"Topics which affect results negatively | Module Number | Recommendations"*).
- **4 Learning Resources (4.a–4.p, Tables 36–66):** Textbooks (`T`), Reference Books (`R`), E-Books (`E`), Research Papers (4.d — **at least 5 papers** with `Name of Paper | Name of Authors (Background) | Date | Journal | Problem Statement | Available in our Library`), Problem Statements Used In (4.e — Quiz/Assignment/Mini Project/Poster/Test/Any Other), Companies for Internships/Placements (4.f), Guest Speakers (4.g), Technical Competitions (4.h), Top University Faculty Collaboration (4.i), Module Best Available In (4.j — referencing `T1/R2/E1` codes), Top University Content Referred (4.k), Faculty Certifications (4.l), Cluster Mentor Refresher Training (4.m), Best Practices across 3 Universities (4.n), Web Links (4.o), MOOCs (4.p).
- **5 Consolidated Course Lesson Plan (Tables 68–69):** Semester Duration (`From | To | Total Weeks`) + 16-week lecture plan (`Week | Lecture no. | Module No. | Lecture Topics / MSE / BSA | Actual date (Handwritten) | COs Mapped | Bloom Taxonomy | LMS Lect No. | Chapter/Books/Web Site`).
- **6 Rubric for Grading & Marking of Term Work (Tables 71–73):** Credit-hours rule (*"If 2 credit, activity/assignment designed for 2 hours..."*), Theory ISA table (`Class Participation + Assignments 1–11 | Total`), Practical ISA table (`Class Participation + Practical 1–11 | Total`), Overall Summary table (`Class Participation | MSE-1 | MSE-2 | ESE | Total`).
- **7 Assignments/Tutorials (Tables 75–76):** 11–12 assignments with CO, Bloom, Given/Submit dates + Analysis Matrix (`Week | Type OT/CS/DTP | Module | Based on TB/RB/Other | Real Life / Thought Provoking`).
- **8 ISE / Class Tests / OBT / THT Details (Table 78):** `Tests | Test Dates | Module No. | CO Map | MSE Question Paper Pattern | Policy` + no-retest footnote.
- **9 Practical Activities (Table 80):** 11 experiments (`Practical No. | Module | Title | PBL | Newly Added | Topics | CO Map`).
- **10 Uncovering Syllabus Activities (Table 82):** 21 fixed activities across 4 categories (Experiential, Collaborative, Co-Curricular, Tests & Assessments) + *"Do not delete any activity; write NA for Not Planned."*
- **11 AAP & 12 Lecture Guide Upload Records (Tables 83, 85) + Sign-off Blocks (Tables 86–87):** Faculty 1–3; External Industry Mentor, External Academic Mentor, VIT Cluster Mentor, Program HOD.
- **Annexure (Table 88):** `Learning Outcomes: The Learner will | Assessment Criteria: The Learner can | Evaluated under ISA/MSE/ESE/LAB`.

### 2.2 `CG AAP odd 26-27_Final.docx` (Filled Reference AAP — Computer Graphics)
Key conventions demonstrated in a real submitted VIT AAP:
- **Faculty & Cluster Mentor:** Title block lists `Faculty – Dr. Santosh P. Tamboli (Cluster Mentor) Dr. Sushopti Gawade`; Table 20 maps Divisions A/B/C with faculty initials (`2 (ST)`, batch initials `ST`, `AVL`, `DG`); sign-off prints `Dr. Santosh Tamboli`.
- **Office Hours (Table 22):** Separate row per division (`A | Friday | 4-5pm | CC2`, `B | Tuesday | 4-5pm | CC2`, `C | Wednesday | 4-5pm | CC2`).
- **Clickable Hyperlinks (40 XML `w:hyperlink` elements):** Used throughout v-Refer link, Teams link, 4.d paper links (placed inside Col 5 `Available in our Library` AND Col 3 `Journal`), 4.h hackathon links, 4.i/4.k university links, 4.o NPTEL/YouTube playlists, 4.p Coursera/Udemy/edX links, and Section 10 video links.
- **CO-LO & PI Structure:** Table 7 lists full LO statement + PI code per CO (`LO1.1 ... 1.4.1`, 6 LOs per CO = 36 LOs). Table 9 (CO-PO) & Table 11 (CO-PSO) match `R24NEP_PCIT03T_Computer Graphics_ST.docx` **cell-for-cell** using `/36`.
- **Exam & Rubric Values (2-credit Theory + 1-credit Lab):** Theory `ISA=15, MSE=20, ESE=40, Total=75`; Lab `ISA=25, ORAL=25, Total=50`.
  - Section 6 Table 74 customizes Theory ISA columns to actual activities (`Class Participation 5 | Assignments 5 | Video Lecture summary 1 | Seminar 1 | Poster 1 | POP Quiz+Crossword 1 | Paper Summary 1 | Total 15`).
  - Table 75 splits Practical ISA=25 into `Class Participation 5 + Lab 1..10 (2 each) = 25`.
  - Table 76 summarizes `Class Participation/ISA=15 | MSE-1=20 | MSE-2=20 | ESE=40 | Total=75` (MSE average of 20+20 = 20).
  - Table 79 separates `MSE-1` (Week 5, Modules 1–2, CO1–CO2: *Solve 2 out of 3 (10M) / Solve 1 out of 2 (10M)*) and `MSE-2` (Week 10, Modules 3–4, CO3: *Solve 1 out of 2 (10M) / Solve 1 out of 2 (10M)*) plus `Pop Quiz` and `Crossword`.
- **Table 24 MSE Column:** Annotates which MSE covers each module: `30 (MSE-1)` for M1, `70 (MSE-1)` for M2, `50 (MSE-2)` for M3, `50 (MSE-2)` for M4, `-` for M5–M6.
- **Note on sample author copy-paste errors (must NOT be copied):** `CG AAP` contains human copy-paste leftovers (DBMS text in Table 3, *"Big Data Analytics"* in Tables 16–18, `?utm_source=chatgpt.com` query params in 4.d links, mismatched 4.d abstracts vs AR/VR paper titles, duplicated LO blocks across Table 24 rows, and `2+8+8+6+4+2=30` hrs matching Total=30). These illustrate real-world pitfalls CourseCraft must avoid.

### 2.3 `R23_IT34T_ BDA_Data Analytics_ST.docx` (Detailed Syllabus — Big Data Analytics, R23)
- **Header Metadata (Paragraphs 0–8):** `Course Name`, `Course Code (PEIT34T)`, `Vertical/Sub-Vertical (PE)`, `K-S-A Mapping (Knowledge & Skill)`, `Pre-requisite required`, `Pre-requisite for (NIL)`, `Recommended Semester (7)`.
- **Course Scheme (Table 0) & Assessment Guidelines (Table 1):** Theory-only (`2` hrs, `2` credits; `ISA 15, MSE 20, ESE 40, Total 75`) + standard institute assessment disclaimer paragraph.
- **Preamble, Course Objectives (6 bullets), Course Outcomes (Table 2 — 6 COs with Bloom's Level).**
- **Detailed Syllabus (Table 3 — 5 columns!):** `Module No. | Module name | Content | No. of Hours | CO's Mapped` (6 modules, Total = 30 hrs). Note: **5th column `CO's Mapped`** is absent in CourseCraft's current 4-column `templates/detailed syllabus.docx`!
- **Textbooks (4), Reference Books (5), Online Reference Material (3 titled clickable hyperlinks).**
- **CO-PO Mapping (Table 4) & CO-PSO Mapping (Table 5):** Uses `/36` fractions (`PSO1–PSO3`), with NO LO table, NO PI definitions, NO Practicals table, and NO Annexure in this R23 theory-only syllabus.

### 2.4 `R24NEP_PCIT03T_Computer Graphics_ST.docx` (Detailed Syllabus — Computer Graphics, R24NEP)
Most complete Detailed Syllabus reference — aligns directly with `CG AAP odd 26-27_Final.docx`:
- **Header Metadata + Scheme + Assessment Guidelines + Preamble + 3 Course Objectives + 6 COs with Bloom's Level (Table 2).**
- **Detailed Syllabus (Table 3 — 5 columns!):** `Module No. | Module name | Content | No. of Hours | CO's Mapped`. Inside `Content` for every module:
  1. Core syllabus topics,
  2. **`Self-Learning Topics:`** explicitly listed per module,
  3. **`Learning Outcomes:`** (`LO m.1`–`LO m.6` with inline PI code e.g. `1.4.1`, `5.2.3`).
- **Textbooks (3), Reference Books (4), Online Reference Material (3 titled clickable hyperlinks).**
- **CO-to-LO Mapping (Table 4):** Full LO text + PI codes for all 6 COs (36 LOs total).
- **CO-to-PO Mapping (Table 5) & CO-to-PSO Mapping (Table 6):** Uses `/36` fractions (`PO1–PO12`, `PSO1–PSO3`), identical to `CG AAP`.
- **Annexure — Assessment Criteria of Learning Outcomes (Table 7):** 6 module/CO-grouped rows, each listing all 6 LOs (`The Learner will:`), 6 bulleted concrete assessment criteria (`The Learner can:`), and `Evaluated under ISA/MSE/ESE/LAB` (`ISA/MSE/ESE` for theory-only M1; `ISA/MSE/ESE/LAB` for M2–M6). Matches `CG AAP` Table 89 verbatim.
- **Notable differences vs existing `templates/detailed syllabus.docx`:**
  - `R24NEP` Table 3 has **5 columns** (adds `CO's Mapped`), while `templates/detailed syllabus.docx` has **4 columns** (no `CO's Mapped`).
  - `R24NEP` places Textbooks/References/Online Material **before** CO-LO/CO-PO/CO-PSO tables; `templates/detailed syllabus.docx` places Practicals + PI definitions + CO-LO/PO/PSO **before** Textbooks/References/Online Material.
  - Neither `R24NEP` nor `R23` includes a separate **LO-to-PO table**; instead, LO-to-PO is represented inline via PI codes (`1.4.1 -> PO1`, `5.2.3 -> PO5`) inside Table 3 & Table 4.

---

## 3. Current Implementation vs Reference Comparison

### 3.1 AAP Generator (`templates/AAP template.docx` + `aap_generator.py` + `base_generator.py`)

| AAP Section / Requirement | Reference Expectation (`Latest_AAP` / `CG AAP`) | Current Implementation (`aap_generator.py` / `base_generator.py`) | Status |
|---|---|---|---|
| Base Template Hygiene | Clean blank Odd Sem 2026-27 template (`Latest_AAP`), zero foreign course strings | Clones filled TWSMA `templates/AAP template.docx` and relies on fragile regex list `scrub_template_residuals()` (`base_generator.py:170–483`) | **GAP** |
| Title Block & Faculty/Mentor (Table 0) | Course (Core/Elective), Sem, Program, AY, Faculty + Cluster Mentor | `aap_generator.py:91,130–136` defaults to `"Course Faculty"` because `build_context_from_db()` never injects `faculty_name` or `cluster_mentor`; no Core/Elective tag | **GAP** |
| 1.a Course Objectives (Table 3) | 3 domain-specific NBA dimensions: Cognitive, Affective, Behavioural | `A3_CourseObjective` (`generation_agents.py:38–56`) outputs flat list of 4–6 strings; `aap_generator.py:147–153` arbitrarily maps `objectives[0..2]` into Cognitive/Affective/Behavioural | **GAP** |
| Advice / v-Refer / Teams Links (P6–P7) | Real clickable `<w:hyperlink>` for v-Refer and Division-wise Teams/Microsite link | Plain text `"The v-Refer Link Example: NA"` and synthetic string `"General | {code} ..."` (`aap_generator.py:119–124`); no UI inputs, no hyperlinks | **GAP** |
| 1.b CO Statements & Modules (Table 5) | Real CO statements + derived module mapping | Reads `cos` + `derived["co_to_modules"]` (`aap_generator.py:173–188`) | **PASS** |
| 1.c CO-to-LO Mapping (Table 7) | Consistent CO-to-LO mapping (`LO m.k` + statements/PIs or IDs) | Outputs ID list (`1.1, 1.2...`) from `derived["co_to_los"]` (`aap_generator.py:190–202`); `CG AAP` includes full LO text + PI code | **GAP** (format mismatch vs `CG AAP`) |
| 1.d CO-PO & 1.e CO-PSO (Tables 9, 11) | `n/N` fractions (e.g. `/36` in CG/BDA, `/N` in R-2025) matching Detailed Syllabus | `derive_curriculum_mappings()` (`mapping_engine.py:1513`) calls `compute_hours_based_matrices()` outputting discrete `1/2/3/-` instead of `n/N`; `t11` loop starts at `range(2, 8)` (`aap_generator.py:222`), **skipping Row 1 (`CO 1`)** in 7-row Table 11 (rows 0=header, 1..6=CO1..CO6)! | **GAP** (critical bug in Table 11 + format mismatch) |
| 1.f Verticals (Table 13) | Tick (`✓`) in applicable vertical | Never populated by `aap_generator.py` (stays blank) | **GAP** |
| 1.f Teaching & Exam Scheme (Tables 14–15) | Dynamic hours, credits, ISA/MSE/ESE/Total from syllabus & marking scheme | `aap_generator.py:237–259` ONLY overwrites Col 0–1 (Code & Name) on Theory/Lab rows — **leaves template TWSMA numbers (`02`, `15`, `20`, `40`, `75`, `25`, `50`) hardcoded inside Tables 14 & 15!** | **GAP** |
| 1.f MSE-1, MSE-2, ESE Pattern Tables (Tables 16–18) | Q. No, Module % Distribution, Bloom Taxonomy per exam | `aap_generator.py:261–266` ONLY overwrites Code & Name; **never updates Q. No, Module %, or Bloom Taxonomy** (template TWSMA content survives!) | **GAP** |
| 1.g Faculty L-P-T Distribution (Table 20) | Divisions A/B/C with Lecture hrs + Practical/Tutorial Batch 1–4 initials | `aap_generator.py:271–273` only writes `"Division A"` & `faculty_list` to `rows[2]`; never sets lecture hrs or divisions B/C or practical batches | **GAP** |
| 1.h Office Hours (Table 22) | Structured rows per Division: `Division | Day | Time | Venue (Office Room No.)` | `aap_generator.py:275–293` writes at most 1 row (`rows[1]`), defaults to `Division A | - | - | NA`; no UI/DB input exists | **GAP** |
| 2.a Module Syllabus, Hours, % Weightage, LOs, PIs (Table 24) | Accurate hours, ISA/MSE-1/MSE-2/ESE %, LOs (with PI & CO), PIs, Total row | Populates hours/content/LOs/PIs/Total (`aap_generator.py:298–396`), **but** template has fixed 3–4 LO rows per module (drops extra LOs or shows `NA`), MSE weightage ignores MSE-1 vs MSE-2 split, and `mod_idx` in `elif "learning outcome"` can reference stale loop variable if module row wasn't parsed first | **GAP** |
| 2.b / 2.c / 2.d Prereqs, Future Courses, Real-Life (Tables 26, 28, 30) | Grounded prerequisites, future courses, domain real-life scenarios | `external_verifier_service.py:610–666` hardcodes 7 ML scenarios and falls back to generic phrasing for non-ML; `future_courses` always `[]` (`NA`) | **GAP** |
| 3 Past Results (Tables 32–33) | Blank/NA unless faculty supplies historical data | Cleared to `NA` unless provided (`aap_generator.py:459–472`) — good anti-leak behavior; missing `Topics affecting results negatively` table from `CG AAP` | **PASS** (core) / **GAP** (optional Table 34) |
| 4.a, 4.b, 4.c Books & E-Books (Tables 36, 38, 40) | Grounded syllabus books, verified refs, clickable e-book links | `aap_generator.py:490–530` has ML-specific `sutton_book` logic and hardcoded `tb_mod_mapping`/`ref_mod_mapping`; `base_generator.py:807–822` hardcodes ML books; no clickable links in 4.c | **GAP** |
| 4.d Research Papers & 4.e Problem Statements (Tables 42, 44) | >=5 real papers with detailed problem statements & clickable URLs in Col 5 | `external_verifier_service.py:122–145` caps problem statement to 1 sentence / 220 chars; `aap_generator.py:626` **hardcodes Col 5 to `"NA"`** dropping paper URLs; no `<w:hyperlink>` | **GAP** |
| 4.f–4.k, 4.o–4.p Industry, Speakers, Competitions, Top Univs, Web Links, MOOCs | Grounded, course-relevant external entries with clickable URLs | `external_verifier_service.py:324–563,975–999` **hardcodes ML-only lists** and wipes non-ML courses to `[]` (overwriting A11–A15 Tavily search results in `assembly_service.py:101–117`!); no `<w:hyperlink>` | **GAP** |
| 4.j Module Best Resource (Table 54) | Concise codes (`T1, T2`, `R1`, `E1`, `Y/N`) per module | `aap_generator.py:766–790` dumps raw full book strings cycling by `m_idx % len(textbooks)` and ignores `canonical_books` / `T1..R1` codes | **GAP** |
| 5 Consolidated Lesson Plan (Tables 68–69) | Matches actual course teaching hours & weeks (e.g. 30 hrs / 15 wks or 45 hrs / 15 wks) with real topics | `base_generator.py:831–934` **hardcodes 45 ML005 lectures** for ML courses and forces `total_lectures = 45` with filler `"Revision and Review"` rows for all other courses regardless of actual syllabus hours (e.g. 30 hrs) | **GAP** |
| 6 Rubrics (Tables 71–73) | Matches course marking scheme & VIT ISA/MSE-1/MSE-2/ESE rubric | `base_generator.py:995–1022` **hardcodes `ISA=15, Prac=25, MSE-1=15, MSE-2=NA, ESE=60, Total=80`** — ignores uploaded marking scheme and `A10_RubricBuilder` output! | **GAP** |
| 7 Assignments (Tables 75–76) | Grounded assignments + analysis matrix | `generate_assignments_data()` (`base_generator.py:1025–1081`) uses agent assignments if present, pads to 12 with generic titles, and hardcodes `T1/T2`, `R1/R2`, tick pattern `i % 2` | **GAP** |
| 8 ISE / Tests (Table 78) | Separate MSE-1 & MSE-2 + quizzes/OBT/THT per scheme | `generate_tests_data()` (`base_generator.py:1084–1097`) **hardcodes a single MSE row** (`Week 8, Units I–III, CO1–CO3`) and sets all other rows to `NA` | **GAP** |
| 9 Practical Activities (Table 80) | Course-grounded labs with PBL / Newly Added / CO mapping | `generate_practicals_data()` (`base_generator.py:1100–1138`) reads `lab_practicals`, pads to 10 with generic exercises; sets `pbl`/`newly_added` to `NA` | **GAP** |
| 10 Uncovering Syllabus Activities (Table 82) | Preserve all 21 institutional activity rows; mark planned details or `NA` | `aap_generator.py:1016–1034` overwrites fixed activity list when `pedagogical_activities` is empty, erasing all 21 institutional activity labels to `NA`/`-` | **GAP** |
| 11–12 & Signatures (Tables 83, 85, 86, 87) | Accurate upload log + Faculty 1–3 + Mentors/HOD | `t86` writes `"Faculty: Course Faculty"` when faculty name is missing; `t87` untouched (acceptable blank for signature) | **GAP** |
| Annexure Assessment Criteria (Table 88) | Concrete bulleted assessment criteria per LO + `ISA/MSE/ESE/LAB` | `base_generator.py:949–980` hardcodes 19 ML005 LOs; for non-ML courses generates mechanical 1-line rephrasing (`"The Learner can <verb>..."`) and hardcodes `m_num <= 3 -> ISA, MSE` else `ISA, ESE` (never includes `LAB` or full `ISA/MSE/ESE`) | **GAP** |

### 3.2 Detailed Syllabus Generator (`templates/detailed syllabus.docx` + `detailed_syllabus_generator.py` + `document_prefill_service.py`)

| Detailed Syllabus Section | Reference Expectation (`R24NEP` CG ST / `R23` BDA ST) | Current Implementation (`detailed_syllabus_generator.py` / `document_prefill_service.py`) | Status |
|---|---|---|---|
| Header Metadata (P0–P6) | Course Name, Code, Vertical (`PC_PCC`/`PE`), K-S-A Mapping, Prerequisites required & for, Recommended Semester | Writes Name/Code/Vertical/Prereqs/Sem (`detailed_syllabus_generator.py:56–67`), **but** `document_prefill_service.py:385` hardcodes ML prerequisites (`CE2021`, `SC2041`) as fallback; `K-S-A Mapping` never updated; `Pre-requisite for` hardcoded `"NA"` | **GAP** |
| Course Scheme & Assessment Guidelines (Tables 0–1) | Dynamic Contact Hours, Credits, ISA/MSE/ESE/Total from syllabus & marking scheme; theory-only courses omit Lab row | `detailed_syllabus_generator.py:90–98` ONLY overwrites Col 0 (`Course Code` / `Theory (code)`), **leaving TWSMA hours (`2`, `2`), credits (`2`, `1`), and marks (`15, 20, 40, 75` / `25, -, 25, 50`) untouched!** Always keeps Lab row even for theory-only courses | **GAP** |
| Preamble & Course Objectives (P11, P13–15) | Domain-grounded preamble & 3–6 objectives | `detailed_syllabus_generator.py:70–88` uses generic template preamble fallback and caps objectives strictly to 3 paragraphs (`P13–P15`), silently dropping objectives 4–6 | **GAP** |
| Course Outcomes with Bloom's Level (Table 2) | 5–6 COs with revised Bloom's level | Dynamically resizes rows & populates COs (`detailed_syllabus_generator.py:100–120`) | **PASS** |
| Detailed Module Syllabus (Table 3) | **5 columns** (`Module No. | Module name | Content | No. of Hours | CO's Mapped`), with `Self-Learning Topics:` and module `Learning Outcomes:` (with PI codes) inside `Content` (`R24NEP`) | `templates/detailed syllabus.docx` Table 3 has only **4 columns** (missing `CO's Mapped`); `detailed_syllabus_generator.py:140–151` writes plain comma-separated topics only — **no Learning Objective, no Self-Learning Topics, no inline Learning Outcomes/PIs, no COs Mapped column** | **GAP** |
| Suggested List of Practicals (Table 4) | Present for lab-bearing courses (omitted in theory-only R23/R24NEP ST) | Always present (`detailed_syllabus_generator.py:164–188`); outputs plain title without per-practical LOs/PIs/COs shown in `templates/detailed syllabus.docx` | **GAP** |
| Performance Indicators (P22–P32) | Course-relevant catalogue PIs only (if included) | `detailed_syllabus_generator.py:223–240` injects **hardcoded `default_ml_pis` (Machine Learning PIs)** whenever `<5` clean PIs exist — corrupting non-ML courses! | **GAP** |
| CO-to-LO Mapping (Table 5) | Consistent with AAP Table 7 (IDs or full LO text + PI codes) | Writes LO IDs from `derived["co_to_los"]` (`detailed_syllabus_generator.py:253–264`); matches AAP Table 7 | **PASS** (consistency) / **GAP** (missing LO text+PI vs `R24NEP`) |
| CO-to-PO & CO-to-PSO Mapping (Tables 6–7) | `n/N` fractions (e.g. `/36`) identical to AAP | Uses `get_shared_co_matrices(context)` (consistent with AAP), **but** outputs hours-based `1/2/3/-` instead of `n/N` fractions; note Table 7 in Detailed Syllabus loops `range(1, 7)` (correct), whereas AAP Table 11 loops `range(2, 8)` (off-by-one bug skipping CO1!) | **GAP** |
| Textbooks, Reference Books, Online Material (P41–P59) | Clean numbered/bulleted citations + **clickable hyperlinks** for Online Reference Material | Plain text only (`detailed_syllabus_generator.py:299–336`), no `<w:hyperlink>` XML, fixed caps of 6/3/8 paragraphs; `base_generator.py:807–822` hardcodes ML books + GeeksforGeeks interview link | **GAP** |
| Annexure Assessment Criteria (Table 8) | Detailed bulleted assessment criteria per LO/CO + `ISA/MSE/ESE/LAB` | Shared with AAP via `generate_annexure_lo_data()` — same ML005 hardcoding & thin non-ML criteria gaps | **GAP** |

---

## 4. Mapping Formula Findings & Unresolved Questions (`/36` Investigation)

### 4.1 Empirical Evidence Across All Reference Documents
Every CO-PO and CO-PSO table across the supplied references and repository fixtures was audited mathematically:

| Document | Course / Reg | Teaching Hrs | Total LOs | Denominator Used | Sum of All PO Numerators | Sum of All PSO Numerators | Exact Observations |
|---|---|---:|---:|---:|---:|---:|---|
| `R24NEP_PCIT03T_Computer Graphics_ST.docx` & `CG AAP odd 26-27_Final.docx` | Computer Graphics (`PCIT03T`, R24NEP) | 30 | **36** (6 COs × 6 LOs) | **`/36`** | **64** (CO row sums: 9, 9, 10, 11, 12, 13) | **38** (CO row sums: 7, 6, 6, 7, 6, 6) | Identical across Detailed Syllabus & AAP. Denominator `36` equals total LOs (NOT 30 hrs). **Crucial discrepancy:** Each LO in Table 4 lists 1 PI code (e.g., CO1 has five PO1 PIs + one PO2 PI; CO3 has five PO3 PIs + one PO5 PI), yet the CO-PO table gives CO1 `{PO1:5, PO2:1, PO5:1, PO6:1, PO12:1}` (sum=9) and CO3 `{PO1:1, PO2:2, PO3:4, PO5:2, PO12:1}` (PO3 dropped from 5 to 4 while 4 other POs appeared). |
| `R23_IT34T_ BDA_Data Analytics_ST.docx` | Big Data Analytics (`PEIT34T`, R23) | 30 | None listed | **`/36`** (3 cells have typo `/26`) | **57** (row sums: 8, 9, 8, 10, 11, 11) | **37** (row sums: 7, 6, 6, 6, 6, 6) | Uses `/36` even though no LOs or PIs appear in the document and teaching hours = 30. Cells CO3–CO5 PSO1 say `2/26` (apparent manual typo for `2/36`). |
| `templates/AAP template.docx` & `templates/detailed syllabus.docx` | TWSMA (`IT41T`, R23) | 30 | 22 | **`/45`** | **58** (row sums: 12, 12, 13, 2, 6, 13) | **50** (row sums: 12, 12, 13, 2, 6, 5; PSO1 col sum = 45) | Identical across AAP & Detailed Syllabus. Denominator `45` does NOT match 30 teaching hrs, 22 LOs, or 58 PO sum. |
| `tests/fixtures/First-Year IT R-2025.txt` (29 courses) | Multiple R-2025 courses | 30–45 | Varies | **Varies per course:** `/26`, `/28`, `/48`, `/16`, `/35`, `/47`, `/42`, `/25`, `/21`, `/22`, `/13`, `/17` | Course #1 (`N=26`): **26**; Course #3 (`N=42`): **42**; Course #4 (`N=35`): **52** | Not always present in FY | In Course #3 (`N=42`), CO1 has 2 LOs with 6 total PI tags (3 in PO1, 3 in PO2) -> CO1 cells are `3/42` and `3/42`, and total PI occurrences across all LOs = 42. In Course #4 (`N=35`), total numerators = 52 > 35 (multi-CO LO reuse). |

### 4.2 Answers to the Six Task 3 Questions
1. **Where the denominator `36` is used:** Used in every populated CO-PO and CO-PSO cell of `R24NEP_PCIT03T_Computer Graphics_ST.docx`, `CG AAP odd 26-27_Final.docx`, and `R23_IT34T_ BDA_Data Analytics_ST.docx` (except three apparent `2/26` typos in BDA PSO1). It is **NOT** a universal VIT constant: TWSMA uses `/45`, and VIT R-2025 First-Year syllabi use course-specific denominators (`/26`, `/28`, `/42`, `/35`, `/48`, etc.).
2. **What the numerator represents — `NOT VERIFIED` (for CG/BDA `/36`):**
   - In R-2025 Course #1 (`/26`) and Course #3 (`/42`), the numerator is demonstrably the **count of LOs (or LO–PI links) under that CO mapped to that PO**, and the denominator `N` is the **total count of LO–PI points across the course**.
   - However, in **CG (`PCIT03T`)**, the denominator is `36` (= total LOs = 6×6), while **the sum of PO numerators is 64** (and row sums are 9–13 per 6-LO CO) and **CO3's PO3 count (`4/36`) contradicts the 5 PO3 PIs listed in Table 4 (`3.4.3, 3.4.3, 3.4.6, 3.4.6, 3.4.3`)**. Similarly, BDA (`PEIT34T`) has sum=57 with denominator 36 and no LOs/PIs listed at all.
   - **Conclusion:** It cannot be mathematically established from the available documents whether `/36` represents *(a)* multi-PO LO counts divided by total LOs (`36`), *(b)* total contact/credit-norm hours (`36` for an earlier 3-credit scheme before revision to 30 hrs), or *(c)* manual faculty estimates using a fixed departmental denominator of `36` (e.g., 6 COs × 6 LOs). **CourseCraft must NOT invent a hidden formula to reproduce `64/36` or hardcode `/36`.**
3. **How mapping values are derived today in CourseCraft (`GAP`):**
   - `mapping_engine.py` contains **two conflicting implementations**:
     - `calculate_matrices()` (`mapping_engine.py:1021–1172`): computes `n/N` fractions where each `(CO, LO)` link contributes 1 point to its primary PO & primary PSO, and `N = total points` (matches R-2025 Course #1/#3 style, e.g., `5/26`). **This function is currently dead code in the main pipeline.**
     - `derive_curriculum_mappings()` (`mapping_engine.py:1425–1600`): line 1513 calls `compute_hours_based_matrices()` (`mapping_engine.py:868–1018`), which ignores `aggregation_mode="n_over_N"` and **always outputs discrete integers `1 / 2 / 3 / "-"`** (`>40%=3, 25–39%=2, 5–24%=1`).
4. **Consistency between AAP and Detailed Syllabus:**
   - **Reference expectation:** Both `CG AAP` & `CG ST` (and `AAP template` & `detailed syllabus`) contain **100% identical** CO-PO and CO-PSO matrices.
   - **Current implementation:** Both generators call `get_shared_co_matrices(context)` (`base_generator.py:656–732`), so they share the same data source — **EXCEPT** `aap_generator.py:222` has an **off-by-one bug** (`for r_idx in range(2, 8)` on 7-row Table 11, where row 0 is header and rows 1–6 are CO1–CO6), causing AAP Table 11 to **leave CO1 untouched (template/scrubbed) and shift CO1→CO2, CO2→CO3... dropping CO6!** (`detailed_syllabus_generator.py:282` correctly uses `range(1, 7)`).
5. **Hardcoded or fabricated mapping values found in current code (`GAP`):**
   - `generation_agents.py:107–119`: `COPOMapperAgent._deterministic_fallback()` fabricates cyclic `PO(i)=3, PO(i+1)=2` and `PSO(i%2+1)=2` (only `PSO_COUNT = 2`!).
   - `detailed_syllabus_generator.py:223–240`: hardcodes 11 **Machine Learning PIs (`default_ml_pis`)** if `<5` clean PIs are found.
   - `mapping_engine.py:70–97, 283–369`: hardcodes domain-keyword PI scoring anchors only for C, Java, ML, and OS.
   - `mapping_engine.py:756–763`: hardcodes PSO assignment via naive string match (`"data"/"learning" -> PSO2`, `"cloud"/"network" -> PSO3`, else `PSO1`), ignoring the actual programme PSO catalogue descriptions!
   - `backend/storage/program_catalogues/*.json`: lacks PIs for **PO6, PO7, and PO11** (`missing_pos: [6, 7, 11]`), making it impossible to map PO6 (used in both CG and BDA!) via the current PI-only rule.
6. **Consistent LO-PO and CO-PO representation:**
   - Official `R24NEP` and R-2025 references represent **LO-to-PO** via explicit **PI codes** attached to each LO (`LO m.k ... (PI x.y.z)` where `x = PO number`), and derive **CO-to-PO** by aggregating the LOs mapped to each CO. To avoid silent discrepancies like CG's CO3 (`5` PO3 PIs vs `4/36` in CO-PO), every CO-PO cell should be strictly derived from the LO-PI-PO (and multi-PI if confirmed by faculty) evidence chain, with optional faculty-editable overrides logged clearly.

---

## 5. Faculty Name & Office Hours Implementation Findings

### 5.1 End-to-End Trace of Faculty Name (`GAP`)
| Layer | File & Lines | Current Behavior | Status |
|---|---|---|---|
| **Frontend Upload Form** | `frontend/src/app/screens/UploadScreen.tsx:352–363` | Displays `Faculty Name` as a **read-only** `<Input value={user?.full_name ?? "Faculty Member"} readOnly />`. Cannot be edited per course; no Cluster Mentor or Co-Faculty input. | **GAP** |
| **Frontend API Call** | `UploadScreen.tsx:143–148`, `api.ts:62–67` | `courseApi.create()` sends **only** `{ course_name, code, semester, program }`. Even fields already on the form (`academicYear`, `teachingHours`, `credits`, `prerequisites`) and `faculty_name` / `department` are **never sent to the backend**! | **GAP** |
| **Frontend Settings Form** | `SettingsScreen.tsx:50–62,158–176,413–429` | Has `fullName` (saved to `User.full_name`), plus `officeFrom`, `officeTo`, and hardcoded `"Prof. R. Mehta"` `clusterMentor` — **but `handleSave()` never sends `office_hours` or `clusterMentor` to `PUT /api/auth/profile`!** | **GAP** |
| **Backend DB Models** | `models/course.py:11–32`, `models/user.py:10–25` | `User` has `full_name`, `department`, `division`, `office_hours` (single `String`). `Course` has **no** `faculty_name`, `cluster_mentor`, `co_faculty`, or `office_hours` columns (only `context_snapshot` JSON). | **GAP** |
| **Backend Course Routes** | `api/routes/courses.py:24–50,70–96` | `CourseCreateRequest` & `CourseUpdateRequest` only accept `course_name`, `code`, `semester`, `program`. Never persists `faculty_name`, `department`, `academic_year`, `teaching_hours`, `credits`, `prerequisites`, or `office_hours`. | **GAP** |
| **Generation Task & Schema** | `tasks/generation_tasks.py:49–54`, `schemas/aap_context.py:16–24` | `CourseMeta` has no `faculty_name`, `cluster_mentor`, or `office_hours`; `generate_aap_task` does not even pass `department`, `program`, or `credits` into `CourseMeta`. | **GAP** |
| **Context Assembly** | `services/assembly_service.py:31–48,142–195,225,364` | `get_faculty_name(course, db)` exists and correctly falls back to `User.full_name`, **but `build_context_from_db()` never accepts `db` and never calls `get_faculty_name()`**! `build_bundle_inputs()` calls it ONLY for `audit_dict`, never for AAP or Detailed Syllabus `context["course"]`. | **GAP** |
| **DOCX Generators** | `aap_generator.py:91,134,273,1061`, `detailed_syllabus_generator.py:45` | Reads `course.get("faculty_list") or course.get("faculty_name")`, which is always missing -> falls back to `"Course Faculty"` in Title Block (Table 0), Table 20 (1.g), and Table 86 (Signature block)! | **GAP** |
| **AAP Template Support** | `Latest_AAP` & `templates/AAP template.docx` Table 0, Table 20, Table 86 | **Yes — template explicitly has faculty fields** in Table 0 (`Faculty - Prof. ___ (Cluster Mentor) & Prof. ___`), Table 20 (initials per division/batch), and Table 86 (`Faculty 1 | Faculty 2 | Faculty 3`). | **PASS** (template ready) |

### 5.2 Office Hours Reference Structure & Required Changes (`GAP`)
- **Reference (`Latest_AAP` & `CG AAP` Section 1.h, Table 22):**
  - Columns: `Division | Day | Time (at least 1 Hr. / Division) | Venue (Office Room No.)`
  - Example (`CG AAP`): 3 rows (`A | Friday | 4-5pm | CC2`, `B | Tuesday | 4-5pm | CC2`, `C | Wednesday | 4-5pm | CC2`).
  - Footnote: *"Note: Office hours should be after academic hours of students."*
- **Current Implementation (`aap_generator.py:275–294`):**
  - Reads `context.get("office_hours")` (which is never populated by any route or UI!), only populates `t22.rows[1]` (1 row — cannot handle multiple divisions even if passed a list!), and defaults to `Division A | - | - | NA`.
- **Changes Required Across Stack (for Phase 2+):**
  1. **Database (`models/course.py`, `models/user.py` + Alembic/startup migration):** Add `faculty_name` (`String`), `cluster_mentor` (`String`), and `office_hours` (`JSON` list of `{division, day, time, venue}`) on `Course` (plus optional structured default on `User`).
  2. **Backend API & Schemas (`courses.py`, `auth.py`, `schemas/auth.py`, `schemas/aap_context.py`, `generation_tasks.py`):** Accept & return `faculty_name`, `cluster_mentor`, `office_hours: list[OfficeHourSlot]`, plus the already-present upload fields (`academic_year`, `department`, `teaching_hours`, `credits`, `prerequisites`).
  3. **Context Assembly (`assembly_service.py`):** Pass `db` (or resolved `faculty_name`/`office_hours`) into `build_context_from_db()` so `ctx["course"]["faculty_name"]`, `ctx["course"]["cluster_mentor"]`, and `ctx["office_hours"]` always flow to AAP, Detailed Syllabus, Handbook, and Review Hub (`course_details` section).
  4. **Frontend (`UploadScreen.tsx`, `SettingsScreen.tsx`, `ReviewScreen.tsx` / `SectionEditor.tsx`, `api.ts`):** Make Faculty Name editable (pre-filled from `user.full_name`), add Cluster Mentor field, and add a repeatable **Office Hours** table widget (`Division`, `Day` dropdown, `Time`, `Venue / Office Room No.`) with Add/Remove Division rows (and allow editing in Review Hub `course_details`).
  5. **DOCX Template & Generator (`aap_generator.py` Table 0, Table 22, Table 86):** Dynamically clone/trim rows in Table 22 (`clone_table_row` / `remove_row`) for every provided office-hour slot (showing `-`/`NA` only when empty), and render Faculty Name + Cluster Mentor cleanly in Table 0 & Table 86.

---

## 6. External Links & Research-Paper Findings (4B, 4C, 4D, 4E, 4F, 4I & Hyperlinks)

### 6.1 Current Generation Pipeline for Sections 4B, 4C, 4D, 4E, 4F, 4I (`GAP`)
| AAP Section | Agent / Verifier Source | Generator Rendering (`aap_generator.py`) | Concrete Gaps Found | Status |
|---|---|---|---|---|
| **4.b Reference Books (Table 38)** | A1 Syllabus Parser + `external_verifier_service.py:275–318,930–963` (Open Library API) | `aap_generator.py:538–575` | `verify_book_with_open_library()` appends `" (suggested)"` to every verified syllabus book title and takes `docs[0]` without verifying author match; for ML courses falls back to 4 hardcoded ML books (`945–951`); `ref_mod_mapping` (`513`) hardcodes module numbers (`R1: 2, 3`). | **GAP** |
| **4.c E-Books (Table 40)** | `external_verifier_service.py:964–972` (reuses Open Library book URLs) | `aap_generator.py:576–603` | Only produces up to 2 entries derived from Open Library work pages (not actual e-book links), concatenates raw URL as plain text into Title (`"{title} — Online Edition: {url}"`), **no clickable hyperlink**. | **GAP** |
| **4.d Research Papers (Table 42) & 4.e Problem Statements (Table 44)** | A11 (`search_agents.py:44–64`, Tavily) **OVERWRITTEN** by `external_verifier_service.py:147–268` (OpenAlex + arXiv) in `assembly_service.py:101–117` | `aap_generator.py:608–665` | 1. **`_extract_one_sentence_problem()` (`external_verifier_service.py:122–145`) truncates every problem statement to 1 sentence capped at 220 characters**, discarding the rest of the full reconstructed OpenAlex / arXiv abstract!<br>2. **`aap_generator.py:626` hardcodes Col 5 (`Available in our Library`) to `"NA"`**, completely throwing away `p["url"]` (DOI / arXiv URL) even though `CG AAP` & `AAP template.docx` place clickable paper URLs in Col 5!<br>3. Does not fetch author affiliation/background (`authorships[].institutions[].display_name` is available in OpenAlex JSON but ignored!) or full publication date (`publication_date` available in OpenAlex, ignored for `publication_year`).<br>4. 4.e (`Table 44`) copies the truncated 1-sentence string verbatim and hardcodes `"Assignment"` + alternating `"Mini Project"`. | **GAP** |
| **4.f Companies / Internships (Table 46)** | A12 (`search_agents.py:67–89`) **OVERWRITTEN** by `get_verified_companies()` (`external_verifier_service.py:324–355,975–999`) | `aap_generator.py:670–691` | `get_verified_companies()` returns **5 hardcoded ML companies only** (`Google DeepMind`, `Microsoft Research AI`, `Meta AI`, `NVIDIA`, `Amazon Science`) and forces `[]` (`NA`) for **every non-ML course**! `aap_generator.py` never writes `c["url"]` as a hyperlink. | **GAP** |
| **4.i Top University Faculty Collaboration (Table 52) & 4.k (Table 56)** | `get_verified_top_university_courses()` (`external_verifier_service.py:455–497,985–999`) | `aap_generator.py:733–751,794–809` | Hardcodes **3 ML courses only** (Stanford CS229, MIT 6.036, IIT-M NPTEL ML) and forces `[]` (`NA`) for all non-ML courses! `aap_generator.py:744` hardcodes Col 3 (`Exchange of Lecture Material`) to `"Yes"` and drops the course URL in Table 52. | **GAP** |
| **4.o Web Links (Table 64), 4.p MOOCs (Table 66) & Detailed Syllabus Online Material** | A13 (`search_agents.py:92–111`) **OVERWRITTEN** by `get_verified_web_links()` / `get_verified_moocs()` (`external_verifier_service.py:504–563`) | `aap_generator.py:834–868`, `detailed_syllabus_generator.py:326–336` | Hardcodes 3 ML links & 2 ML MOOCs, wipes non-ML courses to `[]`, and writes plain URL text with **no clickable hyperlinks**. | **GAP** |

### 6.2 How to Generate Detailed, Grounded 4.d Problem Statements (Zero Fabrication)
- **Why current 4.d statements are only 1–2 lines:** `external_verifier_service.py:122–145` (`_extract_one_sentence_problem`) takes the full abstract reconstructed from OpenAlex (`abstract_inverted_index`, line 206) or arXiv (`<summary>`, line 248) and slices it to a single sentence of `<= 220` chars.
- **Comparison with reference AAP (`templates/AAP template.docx` Table 42 rows 2–6):** Good problem statements are **4–6 sentences (~450–750 characters)** covering: *(1)* domain context & real-world motivation, *(2)* limitations of conventional/existing methods, *(3)* the specific problem tackled by the paper, and *(4)* the proposed methodology/approach and course relevance — all grounded directly in the paper's actual abstract.
- **Available real source material (zero hallucination):**
  1. **Full OpenAlex reconstructed abstract** (`_reconstruct_openalex_abstract(w["abstract_inverted_index"])`), **author institutions** (`authorships[].institutions[].display_name`), **exact publication date** (`publication_date`), **journal/venue** (`primary_location.source.display_name`), and **verified DOI / landing URL** (`doi` or `primary_location.landing_page_url`).
  2. **Full arXiv `<summary>`** + `<published>` date + verified `https://arxiv.org/abs/...` URL (and Semantic Scholar / Crossref APIs if needed for papers whose OpenAlex abstract is null).
  3. **Grounded synthesis (extractive or LLM-summarized strictly from the retrieved abstract + syllabus module topics):** Filter out papers without an abstract (or fetch via Crossref/arXiv), store `full_abstract` in verification cache, and synthesize a structured 4–6 sentence problem statement strictly from that abstract without adding unstated claims.

### 6.3 Clickable Hyperlinks in Generated DOCX Files (`GAP` — Exact OOXML Pattern Verified)
- **Current blocker:** `base_generator.py:91–94` (`set_cell_text()`) actively **deletes** `<w:hyperlink>` nodes (`if child.tag.endswith("hyperlink"): first_p._element.remove(child)`), and neither `base_generator.py`, `aap_generator.py`, nor `detailed_syllabus_generator.py` has any function to create OOXML hyperlinks.
- **Verified OOXML pattern from `CG AAP odd 26-27_Final.docx` (40 working hyperlinks inspected):**
  1. Register an external relationship on the document part:
     ```python
     r_id = paragraph.part.relate_to(url, docx.opc.constants.RELATIONSHIP_TYPE.HYPERLINK, is_external=True)
     ```
  2. Create `<w:hyperlink r:id="rId...">` containing `<w:r>` with `<w:rPr><w:rStyle w:val="Hyperlink"/>` (or explicit `<w:color w:val="0563C1"/>` + `<w:u w:val="single"/>` plus preserved font name/size from the cell's template run) and `<w:t>` holding the anchor label or URL.
  3. Append `<w:hyperlink>` to the target paragraph (supporting mixed text + clickable link in one cell, e.g. `"Title\nhttps://..."`, as done in `CG AAP` Tables 44, 53, 59, 66, 68 and `R24NEP` Online Reference Material).
  4. Validate URLs (`http://` or `https://`, stripping tracking parameters like `?utm_source=chatgpt.com`) before creating relationships, and ensure `docx_validation_service.py` verifies relationship integrity.

---

## 7. ISA, MSE (MSE-1 / MSE-2), and ESE Rubric Findings

### 7.1 Assessment & Rubric Specifications Found in Available References
No separate standalone ISA/MSE/ESE rubric policy PDF/DOCX was found in the workspace. All rubric and assessment specifications extracted from the available VIT references are consolidated below:

| Assessment Component | Extracted from `Latest_AAP` / `CG AAP` / `templates/AAP template.docx` / `templates/audit.docx` / `templates/question paper format.docx` / `First-Year R-2025.txt` | Current CourseCraft Implementation | Status |
|---|---|---|---|
| **Overall Scheme (2-Credit Theory + 1-Credit Lab, R23/R24NEP)** | Theory (75M): `ISA = 15 (~20%)`, `MSE = 20 (~30%)`, `ESE = 40 (~50%)`; Practical (50M): `ISA = 25 (50%)`, `ORAL/ESE = 25 (50%)`. Note: Uploaded `data_samples` use 4-credit scheme (`40 Internal + 60 External = 100`). | `aap_generator.py:249–259` leaves template `15/20/40/75` untouched in Table 15, while `base_generator.py:995–1022` hardcodes `ISA=15, MSE-1=15, MSE-2=NA, ESE=60, Total=80` in Section 6 (Tables 71–73), and `document_prefill_service.py:397` hardcodes `20/30/50=100` in Detailed Syllabus — **three conflicting hardcoded schemes!** | **GAP** |
| **ISA Definition & Theory Rubric (Section 6, Table 71/74)** | R-2025: Weekly activities (thought-provoking assignments, experiments, class tests, THT, OBT, quizzes, certifications). `Latest_AAP` Table 71: `Class Participation + Assignment 1–11 | Total`. `CG AAP` Table 74 (15M): `Class Participation (5) + Assignments (5) + Video Summary (1) + Seminar (1) + Poster (1) + Pop Quiz+Crossword (1) + Paper Summary (1) = 15`. Credit rule: 2-credit course -> 2-hour engaging assignments. | `generate_rubrics_data()` (`base_generator.py:995–1022`) hardcodes `Division: NA (5 Marks)` and puts `"10"` in ALL 11 assignment columns (`Assignment 1..11`) with Total `"15"` — ignores uploaded marking scheme and ignores `A10_RubricBuilder` (`generation_agents.py:247–266`), whose output isn't even persisted by `orchestrator.py`! | **GAP** |
| **Practical ISA Rubric (Section 6, Table 72/75)** | `CG AAP` Table 75 (25M): `Class Participation (5) + Lab 1..10 (2M each) = 25`. `AAP template.docx`: `Practical 1..11` (`10` or `15` each scaled to `25`). | `generate_rubrics_data()` hardcodes `"25"` in ALL 11 practical columns with Total `"25"`, even for theory-only courses with no lab! | **GAP** |
| **MSE-1 & MSE-2 Structure (Tables 16, 17, 73, 78, `question paper format.docx`, `audit.docx`)** | **Separately specified in `Latest_AAP` & `CG AAP`:**<br>- **MSE-1** (Table 16): typically Modules 1–2 (e.g. Week 5, `30% M1 / 70% M2` in CG, `20 Marks / 45 min`).<br>- **MSE-2** (Table 17): typically Modules 3–4 (e.g. Week 10, `50% M3 / 50% M4`, `20 Marks / 45 min`).<br>- **Paper Pattern (`question paper format.docx` & `CG AAP` Table 79):** Q1 (10M: Solve any 2 of 3 × 5M, or 8×2M attempt 5 in `AAP template`), Q2 (10M: Solve any 1 of 2 × 10M).<br>- **Weighting policy (`AAP template` Table 78):** Average of MSE-1 (20M) and MSE-2 (20M) counts toward `20M` MSE head; no re-test in same semester.<br>- **30:40:30 Difficulty Rule (`Latest_AAP` footnote `*` & `audit.docx` Table 3):** `30%` from Assignments, `40%` slightly enhanced/complex beyond assignments, `30%` GATE / thought-provoking. | - `aap_generator.py:261–266` leaves TWSMA content inside Tables 16 & 17.<br>- `generate_rubrics_data()` sets `MSE-1 = 15 Marks` and **`MSE-2 = NA`**.<br>- `generate_tests_data()` (`base_generator.py:1084–1097`) hardcodes a single generic `MSE` row (Week 8, Units I–III, CO1–CO3) and wipes Pop Quiz / OBT / THT to `NA`. | **GAP** |
| **ESE Structure (Table 18 & `Latest_AAP` footnote `#`)** | Covers 100% syllabus (Modules 1–6); `Q.1–Q.4` in `CG AAP` & `AAP template.docx` (e.g. `40M` total: Q1–Q2 `2×5M` each, Q3–Q4 `1×10M` each); `30:40:30` distribution (`30%` Assignments, `40%` Assignments/MSE enhanced, `30%` thought-provoking); CO mapping & Bloom's levels listed per question. | `aap_generator.py:261–266` never populates Table 18 (TWSMA rows remain); `generate_rubrics_data()` hardcodes `ESE = 60 Marks` regardless of marking scheme. | **GAP** |
| **Audit Score Scale & Evaluation Criteria (`audit.docx` & Annexure Table 88/89)** | `audit.docx` Table 3 specifies `0–4` self-score & auditor-score scale per question + Part A1 (module weightage), Part A2 (Bloom's taxonomy weightage), Part C (9 compliance checks including 30:40:30). Annexure Table 88/89 specifies per-LO `The Learner can:` criteria + `ISA/MSE/ESE/LAB`. | `audit.docx` generator handles Question Paper Audit, **but** no granular 0–4 or Excellent/Good/Satisfactory/Needs-Improvement grading rubric matrix for ISA assignments/practicals or MSE/ESE answers exists in the supplied references (`NOT VERIFIED` if VIT requires a separate criterion-level rubric table). | **GAP** / **NOT VERIFIED** |

---

## 8. Exact Files and Functions That Need Modification (Phase 2+ Scope)

| Layer | File | Exact Functions / Classes / Symbols | Required Changes |
|---|---|---|---|
| **DOCX Templates** | `templates/AAP template.docx` (replace/align with `Latest_AAP _Odd Sem 2026-2027.docx`), `templates/detailed syllabus.docx` | Base templates | Adopt clean blank `Latest_AAP` as AAP template (eliminating TWSMA leakage); update `detailed syllabus.docx` Table 3 to 5 columns (adding `CO's Mapped`) and align section structure/PSO count with `R24NEP`. |
| **DB Models & Migrations** | `backend/app/models/course.py`, `backend/app/models/user.py`, `backend/app/core/database.py` (or Alembic) | `Course`, `User` | Add `faculty_name`, `cluster_mentor`, `office_hours` (JSON list of `{division, day, time, venue}`), `vertical`, `ksa_mapping`, `vrefer_link`, `teams_link` on `Course`; support structured default `office_hours` & `cluster_mentor` on `User`. |
| **Backend Schemas** | `backend/app/schemas/aap_context.py`, `backend/app/schemas/auth.py` | `CourseMeta`, `AAPContext.section_content()`, `UserResponse`, `ProfileUpdateRequest` | Add faculty/mentor/office_hours fields to `CourseMeta` & auth schemas; include `"rubrics"`, `"guest_speakers"`, `"competitions"` in `AAPContext.section_content()`. |
| **Backend API Routes** | `backend/app/api/routes/courses.py`, `backend/app/api/routes/auth.py`, `backend/app/api/routes/sections.py` | `CourseCreateRequest`, `CourseUpdateRequest`, `CourseResponse`, `create_course()`, `update_course()`, `get_course()`, `update_profile()` | Accept, validate, store, and return `faculty_name`, `cluster_mentor`, `office_hours`, `academic_year`, `department`, `teaching_hours`, `credits`, `prerequisites`. |
| **Pipeline & Orchestration** | `backend/app/tasks/generation_tasks.py`, `backend/app/services/orchestrator.py`, `backend/app/services/assembly_service.py` | `generate_aap_task()`, `SECTION_KEYS`, `_save_sections()`, `build_context_from_db()`, `get_faculty_name()`, `build_bundle_inputs()` | Populate full `CourseMeta`; persist `rubrics`/`guest_speakers`/`competitions`; pass `db` into `build_context_from_db()` so `faculty_name`, `cluster_mentor`, and `office_hours` reach AAP & Detailed Syllabus; stop blindly overwriting non-ML Tavily results with empty verifier arrays. |
| **Agents** | `backend/app/agents/generation_agents.py`, `backend/app/agents/search_agents.py`, `backend/app/agents/parser_agents.py` | `CourseObjectiveAgent` (A3), `COGeneratorAgent` (A4), `COPOMapperAgent` (A5), `AssessmentPlannerAgent` (A8), `RubricBuilderAgent` (A10), `ResearchPaperAgent` (A11), `MarkingSchemeParserAgent` (A2) | Have A3 output `{cognitive, affective, behavioural}` + syllabus objectives list; remove A5 cyclic fallback & `PSO_COUNT=2` cap; extract structured ISA/MSE-1/MSE-2/ESE breakdown in A2/A8/A10; enrich A11–A15 with course-domain search. |
| **Mapping & Catalogue** | `backend/app/services/mapping_engine.py`, `backend/app/services/catalogue_service.py` | `draft_evidence_chain()`, `derive_curriculum_mappings()`, `calculate_matrices()`, `compute_hours_based_matrices()`, `resolve_primary_po_for_lo()`, `DEFAULT_IT_PSOS` | Switch `derive_curriculum_mappings()` to confirmed `n/N` formula once user confirms numerator/denominator rule; remove hardcoded C/Java/ML/OS & PSO keyword hacks; support PO6/PO7/PO11 PIs when official VIT PI catalogue is supplied. |
| **External Verification** | `backend/app/services/external_verifier_service.py` | `_extract_one_sentence_problem()`, `fetch_verified_research_papers()`, `verify_book_with_open_library()`, `get_verified_companies()`, `get_verified_guest_speakers()`, `get_verified_competitions()`, `get_verified_top_university_courses()`, `get_verified_web_links()`, `get_verified_moocs()`, `get_or_create_verified_context()` | Replace 220-char single-sentence extractor with full-abstract grounded 4–6 sentence problem-statement builder; capture OpenAlex author institutions & full publication dates; generalize verification to work for ANY course domain (verifying Tavily/OpenAlex/OpenLibrary/live HTTP 200 candidates) instead of ML-only hardcoded lists. |
| **Review Hub Prefill & Schemas** | `backend/app/services/document_prefill_service.py`, `backend/app/services/document_schemas.py` | `prefill_detailed_syllabus_sections()`, `_compute_prefill_data_for_doc()`, `AAP_SECTIONS`, `DETAILED_SYLLABUS_SECTIONS` | Remove hardcoded ML prerequisites (`line 385`) and hardcoded `20/30/50` scheme (`lines 391–400`); expose `faculty_name`, `cluster_mentor`, `office_hours`, `research_papers`, and `rubrics` in Review Hub `course_details` / `evaluation_scheme`. |
| **DOCX Generators** | `backend/app/services/generators/base_generator.py`, `aap_generator.py`, `detailed_syllabus_generator.py`, `docx_validation_service.py` | `set_cell_text()`, new `add_hyperlink()` / `set_cell_with_hyperlink()`, `get_canonical_course_books()`, `generate_consolidated_lesson_plan_data()`, `generate_annexure_lo_data()`, `generate_rubrics_data()`, `generate_tests_data()`, `fill_aap_template()`, `fill_detailed_syllabus_template()` | Add OOXML `<w:hyperlink>` helper; fix Table 11 off-by-one bug (`range(1, 7)`); populate Tables 13–18 dynamically from marking scheme/modules; support multi-row Office Hours (Table 22) & L-P-T (Table 20); put clickable paper URLs in Table 42 Col 5; remove all ML005 hardcodes (`base_generator.py:807,843,949`, `detailed_syllabus_generator.py:223`); render 5-column Detailed Syllabus Table 3 with Self-Learning Topics & LOs/PIs; preserve all 21 rows in AAP Table 82; wire dynamic ISA/MSE-1/MSE-2/ESE rubrics. |
| **Frontend** | `frontend/src/app/screens/UploadScreen.tsx`, `SettingsScreen.tsx`, `ReviewScreen.tsx`, `components/CurriculumMappingEditor.tsx`, `components/SectionEditor.tsx`, `lib/api.ts` | `UploadScreen`, `SettingsScreen`, `CurriculumMappingEditor`, `courseApi`, `authApi` | Make Faculty Name editable + add Cluster Mentor & structured Office Hours table (Division/Day/Time/Venue) on Upload & Settings; send all course metadata in `courseApi.create()`; persist `office_hours` & `cluster_mentor` in `SettingsScreen.handleSave()`; support `n/N` matrix display in `CurriculumMappingEditor.tsx`. |
| **Tests** | `backend/tests/test_auto_mapping_and_qp.py`, `test_external_verifier.py`, `test_p0_p1_regressions.py`, `test_priority2_grounding.py`, `test_review_hub_documents.py`, `test_leak_scanner.py` | Existing regression & grounding tests | Update assertions expecting `1/2/3` matrices or ML-only fallbacks; add unit & export tests for clickable OOXML hyperlinks, multi-division Office Hours, Faculty Name propagation, Table 11 CO1–CO6 alignment, Detailed Syllabus 5-column layout, and dynamic ISA/MSE-1/MSE-2/ESE rubrics. |

---

## 9. Recommended Implementation Order (Phase 2+)

1. **Resolve Open Reference Questions (Gate before coding Steps 4 & 6):** Confirm the exact CO-PO/CO-PSO fraction formula (`/36` vs dynamic `/N`), missing PO6/PO7/PO11 PIs, and any separate ISA/MSE-1/MSE-2/ESE rubric sheets (Section 10).
2. **Stage 1 — Clean Base Templates & Core OOXML Infrastructure:**
   - Replace `templates/AAP template.docx` with cleaned `Latest_AAP _Odd Sem 2026-2027.docx` (and verify table index map).
   - Update `templates/detailed syllabus.docx` Table 3 to 5 columns (`CO's Mapped`).
   - Add reusable OOXML `<w:hyperlink>` helper in `base_generator.py` + link relationship verification in `docx_validation_service.py`.
3. **Stage 2 — Faculty Name, Cluster Mentor & Structured Office Hours (End-to-End):**
   - DB columns (`Course`, `User`) -> API schemas & routes (`courses.py`, `auth.py`) -> `CourseMeta` & `assembly_service.py` -> `UploadScreen.tsx` & `SettingsScreen.tsx` -> AAP Tables 0, 20, 22, 86.
4. **Stage 3 — Remove All ML005 Hardcodes & Fix Structural Generator Bugs:**
   - Fix AAP Table 11 off-by-one (`CO1` skipped), populate Tables 13–18 dynamically, fix Table 24 dynamic LO rows, fix Table 54 `T1/R1/E1` codes, preserve Table 82's 21 rows, remove hardcoded ML books/lesson plan/annexure/PIs/prerequisites across `base_generator.py`, `detailed_syllabus_generator.py`, and `document_prefill_service.py`.
   - Upgrade Detailed Syllabus Table 3 to include Self-Learning Topics, module Learning Outcomes + PI codes, and `CO's Mapped`, plus clickable Online Reference hyperlinks.
5. **Stage 4 — Mapping Engine Alignment (`CO-LO-PI-PO/PSO`):**
   - Implement the confirmed VIT `n/N` formula in `mapping_engine.py`, load updated official PO/PSO/PI catalogue (including PO6/PO7/PO11 if provided), remove hardcoded domain/PSO keyword heuristics, and sync `CurriculumMappingEditor.tsx`.
6. **Stage 5 — Grounded Research Papers (4.d/4.e) & Domain-Agnostic External Verification (4.b–4.p):**
   - Upgrade `external_verifier_service.py` to produce detailed 4–6 sentence problem statements from full OpenAlex/arXiv abstracts, capture author affiliations & exact dates, render clickable paper URLs in Table 42 Col 5, and generalize external verification for non-ML courses (verifying Tavily-discovered candidates via HTTP 200 rather than wiping them to `[]`).
7. **Stage 6 — Dynamic ISA, MSE-1, MSE-2, and ESE Schemes & Rubrics:**
   - Wire `A2_MarkingSchemeParser`, `A8_AssessmentPlanner`, and `A10_RubricBuilder` into persisted sections and AAP Tables 14–18, 71–73, 78 and Detailed Syllabus Tables 0–1 (per confirmed VIT rubric policy).
8. **Stage 7 — Full Verification Suite:**
   - Run automated pytest suite + generate & inspect real DOCX exports for at least 2 distinct non-ML & ML courses (verifying zero template leaks, working clickable hyperlinks in Word, exact cell math, and matching AAP/Detailed Syllabus matrices).

---

## 10. Missing References or Information That Must Be Supplied

Before implementing the mapping formula and rubric changes in Phase 2, the following unresolved items (`NOT VERIFIED`) must be supplied or confirmed by the user/faculty:

1. **Official VIT CO-PO & CO-PSO Fraction Formula (`/36` vs `/N`):**
   - Please provide the official VIT circular/guideline (or worked calculation sheet) explaining:
     - Whether the denominator is **always `36`** (e.g., 6 COs × 6 LOs) or **dynamic `N`** (total LOs or total LO-PI points, as seen in VIT R-2025 First-Year syllabi `/26`, `/28`, `/42`, `/48` and TWSMA `/45`).
     - How the **numerator** is computed when a CO maps to multiple POs and its row sum exceeds 6 (e.g., CG `PCIT03T` CO1 = `5/36, 1/36, 1/36, 1/36, 1/36` totaling `9/36`, and total matrix sum = `64` with denominator `36`), and whether an LO may carry multiple PIs across multiple POs (each counting +1) or uses a different weighting rule.
     - Whether **3 PSOs** (`PSO1–PSO3`, as in CG & BDA) or **4 PSOs** (`PSO1–PSO4`, as in `Latest_AAP` & current catalogues) should be the default per programme.
2. **Complete Official VIT PO/PSO/PI Catalogue (specifically PO6, PO7, PO11 and R24NEP/R23 IT/CMPN PSOs):**
   - Current `backend/storage/program_catalogues/*.json` files were extracted from First-Year R-2025 syllabi and have **0 PIs for PO6, PO7, and PO11** (`missing_pos: [6, 7, 11]`), yet both CG and BDA map COs to **PO6**. Also, `DEFAULT_IT_PSOS` in `catalogue_service.py` should be verified against the official VIT department PSO statements (R23 / R24NEP).
3. **Standalone Official ISA, MSE-1, MSE-2, and ESE Rubric Documents:**
   - No standalone rubric specification files exist in the workspace (only the embedded tables in `Latest_AAP`, `CG AAP`, `templates/AAP template.docx`, `templates/audit.docx`, and `templates/question paper format.docx`).
   - Please confirm or upload any separate official VIT rubric sheets defining:
     - Exact **ISA** breakdown rules (e.g., fixed `Class Participation + Assignments` vs customizable activity columns like `CG AAP` Table 74, and criterion-level grading descriptors if required).
     - Exact **MSE-1 vs MSE-2** rules (module split e.g. M1–M2 for MSE-1 and M3–M4 for MSE-2, marks per MSE e.g. 20M each averaged to 20M vs 15M single MSE, question-paper choice structure, Bloom distribution targets).
     - Exact **ESE** structure (40M vs 60M, number of main questions `Q1–Q4` or `Q1–Q5`, module weightage rules, and Bloom's taxonomy distribution).
4. **Detailed Syllabus Template Variant (`R24NEP` vs `R23` vs `templates/detailed syllabus.docx`):**
   - Please confirm whether CourseCraft's Detailed Syllabus export should standardize on the **`R24NEP_PCIT03T_Computer Graphics_ST.docx`** structure (5-column Table 3 with `CO's Mapped`, inline `Self-Learning Topics` & `Learning Outcomes + PI`, Textbooks/References/Online Links before CO-LO/PO/PSO, followed by Annexure; optional Practicals table only when course has a lab component) and whether a separate **Performance Indicators definition list** (present in `templates/detailed syllabus.docx` & R-2025, absent in `R24NEP` CG ST) should be retained.
5. **Faculty Input Policy for Optional AAP Metadata:**
   - Please confirm whether **v-Refer Link**, **Teams/Microsite Link**, **Cluster Mentor Name**, and **Course Vertical (`PC_PCC`, `PE`, etc.)** should also be optional fields on the Upload form (or editable in Review Hub) alongside **Faculty Name** and structured **Office Hours (Division, Day, Time, Venue)**.
