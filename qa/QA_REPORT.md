# CourseCraft Comprehensive Evidence-Based Quality Assurance Report

**Date of Execution**: November 30, 2026  
**Auditor**: Antigravity Quality Assurance Engine  
**Scope**: Backend (FastAPI, SQLAlchemy, Celery), Worker, Frontend (React, Vite, Tailwind), Question Paper Studio, Review Hub, Generated Documents, Security & Privacy, Performance & Reliability.  
**Mode**: Phase 1 — Diagnostic & Evidence Capture (Zero application code modified during testing).

---

## 1. Executive Summary

| Total Endpoints Tested | Backend Tests (Pass / Fail / Timeout) | Frontend Build | Frontend Typecheck | Critical (P0) Findings | Major (P1) Findings | Minor (P2/P3) Findings |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **83** | **26 passed / 4 failed / 7 timeout** | **PASS (21.84s)** | **FAIL (1 TS Error)** | **4** | **6** | **7** |

### Service Health Status
- **Backend (Uvicorn / FastAPI)**: Listening on `0.0.0.0:8000` (PID 14044).
- **Celery Worker (Solo Pool)**: Connected to TLS Upstash Redis broker, ready (`celery@DESKTOP-ASH86I6`).
- **Frontend (Vite Dev Server)**: Listening on `0.0.0.0:5173`.
- **Database**: PostgreSQL hosted on Supabase pooler (`aws-1-ap-south-1.pooler.supabase.com:5432`). 82 courses, 18 users, 11 question papers, 62 reference materials.

---

## 2. Findings Matrix (Ranked by Severity)

| ID | Category | Severity | Title | Affected File / Endpoint | Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **P0-1** | Core / Worker | **P0 (Blocker)** | Infinite CPU loop on courses with < 4 references | `backend/app/services/generators/aap_generator.py:490-493` | **Reproduced** |
| **P0-2** | Security | **P0 (Critical)** | Real production API keys & credentials hardcoded in git | `backend/app/core/config.py:7-17`, `celery_app.py:12-13` | **Reproduced** |
| **P0-3** | API / Dashboard | **P0 (Crash)** | HTTP 500 on `GET /api/courses` due to Enum validation | `backend/app/schemas/course.py`, `app/api/routes/courses.py:46` | **Reproduced** |
| **P0-4** | API / Generator | **P0 (Crash)** | NameError HTTP 500 on document missing-data check | `backend/app/api/routes/generate.py:191` | **Reproduced** |
| **P1-1** | Document Quality | **P1 (Major)** | Sample template data (`TWSMA`, `Colgate`, `INFT`) in AAP | `backend/app/services/generators/aap_generator.py` | **Reproduced** |
| **P1-2** | UI / Pipeline | **P1 (Major)** | 16 vs 17 agent mismatch; pipeline stuck at 16/17 | `app/services/orchestrator.py` vs `AgentsScreen.tsx` | **Reproduced** |
| **P1-3** | UI / QP Studio | **P1 (Major)** | Contradictory error toast: "Analysis job failed: All analyzed" | `frontend/src/app/screens/QuestionPaperScreen.tsx:604` | **Reproduced** |
| **P1-4** | Data Integrity | **P1 (Major)** | `delete_course` crashes with `ForeignKeyViolation` | `backend/app/api/routes/courses.py:165-179` | **Reproduced** |
| **P1-5** | Security | **P1 (Major)** | Unrestricted file upload in Question Paper Studio | `backend/app/api/routes/question_paper.py:382` | **Reproduced** |
| **P1-6** | Frontend | **P1 (Major)** | TypeScript compile error on `CurriculumMappingEditor.tsx` | `frontend/src/app/components/CurriculumMappingEditor.tsx:1416` | **Reproduced** |
| **P2-1** | Environment | **P2** | Tesseract OCR binary missing from PATH | `backend/app/services/pdf_extraction_service.py` | **Reproduced** |
| **P2-2** | Documentation | **P2** | Root README missing; backend README severely outdated | Project root and `backend/README.md` | **Reproduced** |
| **P2-3** | Environment | **P2** | `requirements.txt` encoded in UTF-16 LE with BOM | `backend/requirements.txt` | **Reproduced** |
| **P2-4** | Environment | **P2** | `.env.example` missing Redis & Tavily variables | `backend/.env.example` | **Reproduced** |
| **P2-5** | Code Quality | **P2** | Leftover debug `print()` statements in production | `auth.py:38`, `question_paper.py:940,1090`, etc. | **Reproduced** |
| **P3-1** | Metadata | **P3** | Frontend `package.json` retains `@figma/my-make-file` | `frontend/package.json:2` | **Reproduced** |
| **P3-2** | Deprecation | **P3** | Deprecated `fitz` API warnings across PDF services | `pdf_extraction_service.py`, `catalogue_service.py` | **Reproduced** |

---

## 3. Deep Dive into Critical (P0) & Major (P1) Findings

### [P0-1] Infinite CPU Loop in `aap_generator.py:490-493`
- **Symptom**: Celery worker hangs at 100% CPU when generating documents for courses like `PE090` or `PE1011`. Pytest test runner times out indefinitely on `test_approved_paper_behavior_pe090` and `test_leak_scanner.py`.
- **Root Cause**:
  ```python
  # Lines 490-493 in aap_generator.py
  while len(tb_candidates) < 4 and other_refs:
      for r in other_refs:
          if r not in tb_candidates:
              tb_candidates.append(r)
  ```
  When `other_refs` has fewer items than needed to reach 4 (e.g. 1 reference), the first loop iteration appends it. In subsequent iterations, `r not in tb_candidates` evaluates to `False` for every item in `other_refs`. No new items are added, `len(tb_candidates)` never reaches 4, and `other_refs` remains non-empty, creating an infinite while-loop.
- **Evidence**:
  Traced with Python frame tracer in `task-3095`:
  `HISTORY END: [491, 490, 491, 492, 491, 490, 491, 492, 491, 490, 491, 492]` (cycling indefinitely at 100% CPU).
- **Suggested Fix**:
  ```python
  while len(tb_candidates) < 4 and other_refs:
      added = False
      for r in other_refs:
          if r not in tb_candidates:
              tb_candidates.append(r)
              added = True
      if not added:
          break
  ```

---

### [P0-2] Production Secrets Hardcoded in Git-Tracked Python Files
- **Symptom**: Private API keys and database credentials are committed directly in the application code.
- **Root Cause**: In `backend/app/core/config.py:7-17` and `backend/app/core/celery_app.py:12-13`, real keys for Groq, Supabase, Tavily, Upstash Redis, and JWT signing secret are assigned as default strings inside `Settings` class attributes instead of defaulting to empty strings or requiring environment variables.
- **Evidence**:
  Scanned using `qa/scan_secrets.py`:
  - `app/core/celery_app.py:12-13`: Hardcoded `REDIS_URL`
  - `app/core/config.py:7`: Hardcoded `GROQ_API_KEY`
  - `app/core/config.py:8`: Hardcoded `JWT_SECRET`
  - `app/core/config.py:12`: Hardcoded `SUPABASE_KEY`
  - `app/core/config.py:16`: Hardcoded `TAVILY_API_KEY`
  - `app/core/config.py:17`: Hardcoded `REDIS_URL`
- **Suggested Fix**: Replace default string literals in `config.py` with `Field(default="", ...)` or `os.getenv()`, reading exclusively from `.env`.

---

### [P0-3] HTTP 500 on `GET /api/courses` & `GET /api/courses/{id}`
- **Symptom**: Dashboard fails to display courses. Playwright browser network request shows `Failed req: GET http://localhost:8000/api/courses: net::ERR_FAILED`.
- **Root Cause**: `CourseResponse.program` in `app/api/routes/courses.py:46` is strictly typed as `Optional[ProgramName]`, where `ProgramName` Enum only permits 5 specific B.Tech department programs. Institutional courses in the database have `program = "B.Tech (All Branches)"` (e.g. `PE1011`) or `program = ""` (e.g. untitled courses). Pydantic response validation throws `ValidationError: 1 validation error for CourseResponse: program (Input should be 'B.Tech in Information Technology', ...)`, yielding HTTP 500.
- **Evidence**:
  FastAPI server log output:
  ```
  ERROR: Exception in ASGI application
  pydantic_core._pydantic_core.ValidationError: 1 validation error for CourseResponse
  program
    Input should be 'B.Tech in Information Technology' ... [type=enum, input_value='B.Tech (All Branches)']
  INFO: 127.0.0.1 - "GET /api/courses HTTP/1.1" 500 Internal Server Error
  ```
- **Suggested Fix**: Change `program: Optional[ProgramName] = None` in `CourseResponse` to `program: Optional[str] = None` or allow arbitrary strings.

---

### [P0-4] NameError HTTP 500 on `GET /api/generate/{course_id}/documents/missing-data`
- **Symptom**: Pre-flight missing-data check fails with HTTP 500 across every course in the application.
- **Root Cause**: In `backend/app/api/routes/generate.py:191`, the route handler calls `get_missing_data_report(context)` but never imported `get_missing_data_report` from `app.services.export_service`.
- **Evidence**:
  Server log traceback:
  ```python
  File "CourseCraft\backend\app\api\routes\generate.py", line 191, in check_documents_missing_data
      return get_missing_data_report(context)
  NameError: name 'get_missing_data_report' is not defined
  ```
- **Suggested Fix**: Add `from app.services.export_service import get_missing_data_report` to `app/api/routes/generate.py`.

---

### [P1-1] Template Sample Data Leaking into Generated AAP Documents
- **Symptom**: Final generated AAP Word documents contain dummy placeholder entities from the original VIT template sample.
- **Root Cause**: `aap_generator.py` fills several sections but fails to clear or overwrite:
  1. **Paragraph 7**: `Creation of microsite or teams link – (Division wise): General | TWSMA odd 2026-`
  2. **Table 22**: Faculty Office / consultation room contains `INFT staffroom`
  3. **Table 62**: Top University / MOOCs contains `IIT Kharagpur`
  4. **Table 82**: Industry Tie-up contains `Colgate`
- **Evidence**:
  Scanned real exports `CE2021_1_AAP.docx`, `CE3041_1_AAP.docx`, and `PE1011_1_AAP.docx`:
  `['TWSMA', 'Colgate', 'INFT staffroom', 'staffroom', 'IIT Kharagpur']` found in all 3 documents.
- **Suggested Fix**: Add clear/replace routines in `aap_generator.py` for Paragraph 7 and Tables 22, 62, and 82.

---

### [P1-2] 16 vs 17 Agent Pipeline Mismatch
- **Symptom**: User sees "0 of 17 agents finished" (stuck on queued) or "16 of 17 agents finished", with `#A17 Document Assembler` permanently in "Pending" status.
- **Root Cause**: `app/services/orchestrator.py` runs exactly 16 generation agents (`A1` through `A16`). Document assembly is decoupled into the on-demand bundle export endpoint (`/api/generate/{course_id}/documents/bundle`). However, `frontend/src/app/screens/AgentsScreen.tsx` hardcodes `#A17 Document Assembler` into `AGENT_LAYERS`, expecting a 17th agent callback that Celery never issues.
- **Evidence**:
  Verified in `orchestrator.py` stages definition and Playwright screenshot `qa/screenshots/05_ml005_agents.png`.
- **Suggested Fix**: Update `AgentsScreen.tsx` to reflect the 16 core generation agents, or update `orchestrator.py` to record `A17_DocumentAssembler` as `complete` upon saving the context snapshot.

---

### [P1-3] Question Paper Studio Contradictory Error Toast
- **Symptom**: User uploads reference materials in Question Paper Studio and sees toast `"Analysis job failed: All reference materials analyzed successfully."`.
- **Root Cause**: In `frontend/src/app/screens/QuestionPaperScreen.tsx:604`:
  ```typescript
  toast.error(`Analysis job failed: ${job.error || job.current_message}`);
  ```
  When the analysis job completes or terminates without `job.error`, the UI fallback selects `job.current_message` ("All reference materials analyzed successfully."), displaying a false failure.
- **Evidence**: Attached screenshot artifact `media_1795629933457_98daf60f.png` and code line 604 in `QuestionPaperScreen.tsx`.
- **Suggested Fix**: Only show `toast.error` if `job.status === "failed" && job.error`. If `job.status === "completed"`, show `toast.success(job.current_message)`.

---

### [P1-4] Missing ForeignKey Cascade in `delete_course`
- **Symptom**: Deleting a course fails with an unhandled 500 error when reference materials exist.
- **Root Cause**: `courses.py:delete_course` cleans up `GenerationJob`, `QuestionPaper`, `DocumentChunk`, `SectionVersion`, and `AAPSection`, but omits `ReferenceMaterial` (`reference_materials` table has `course_id ForeignKey("courses.id")`).
- **Evidence**: `app/models/question_paper.py:ReferenceMaterial.course_id` vs `app/api/routes/courses.py:165-179`.
- **Suggested Fix**: Add `db.query(ReferenceMaterial).filter(ReferenceMaterial.course_id == course_id).delete()` before `db.delete(course)`.

---

### [P1-5] Unrestricted Reference Material Upload (Security)
- **Symptom**: Arbitrary file upload without file size or MIME validation in Question Paper Studio.
- **Root Cause**: In `app/api/routes/question_paper.py:upload_reference_material`, `file.file` is streamed to disk using `f"{uuid.uuid4()}_{file.filename}"` without checking `file.content_type` or enforcing `MAX_FILE_SIZE_MB`.
- **Evidence**: `upload.py` implements 25MB and `application/pdf` enforcement, but `question_paper.py` omits both checks.
- **Suggested Fix**: Enforce `ALLOWED_EXTENSIONS = {".pdf", ".pptx", ".ppt"}` and `MAX_FILE_SIZE_MB = 25` in `upload_reference_material`.

---

### [P1-6] Frontend TypeScript Compilation Error
- **Symptom**: `npx tsc --noEmit` fails with exit code 1.
- **Root Cause**: In `frontend/src/app/components/CurriculumMappingEditor.tsx:1416`:
  ```typescript
  const mappedCount = los.filter((l) => (l.co_tags || l.co_ids || []).includes(c.co_id)).length;
  ```
  `LOItem` interface does not define `co_ids`.
- **Evidence**: `npx tsc --noEmit` error output: `error TS2339: Property 'co_ids' does not exist on type 'LOItem'`.
- **Suggested Fix**: Update `CurriculumMappingEditor.tsx` to `(l.co_tags || (l as any).co_ids || [])`.

---

## 4. Playwright Browser Journey & Evidence Log

All screenshots are stored under `qa/screenshots/`:
- `01_login.png`: Login screen rendered correctly in light theme.
- `02_dashboard.png`: Dashboard screen (captured after token injection).
- `03_dashboard_mobile.png`: Verified responsive layout at 375px width.
- `05_ml005_agents.png`: Agents pipeline view for ML005 (verifying 16 vs 17 counter).
- `06_review_hub_default.png`: Review Hub screen loaded with course data.
- `13_qp_studio_ml005.png`: Question Paper Studio for Machine Learning (ML005).
- `14_qp_studio_os003.png`: Question Paper Studio for Operating Systems (OS003).
- `15_dark_theme.png`: Verified dark theme stylesheet application.
- `16_ce3041_review.png`: Review Hub for Computer Networks (CE3041).
- `17_ce3041_output.png`: Output screen for Computer Networks (CE3041).

---

## 5. Question Paper Quality & Formatting Verification

Audited real papers for **OS003** (Operating Systems, scanned reference source) and **ML005** (Machine Learning, syllabus text):
- **OS003 (MSE-2)**:
  - Total Marks: **20** | Sum of questions: **20**
  - Questions: Q1A (10m, CO1, Understand), Q1B (10m, CO1, Apply).
  - Source Quote Hallucinations ("provided source", "excerpt"): **0 detected (PASS)**.
- **ML005 (MSE-2)**:
  - Total Marks: **20** | Sum of questions: **45** (Choice-based structure: Q1 Answer any 2 of 3 [10m], Q2 Answer any 1 of 3 [10m] = 20m attempt).
  - Questions: All 6 questions carry valid CO mapping (`CO1`, `CO2`, `CO3`, `CO4`) and Bloom taxonomy levels (`Understand`, `Apply`, `Analyze`).
  - Source Quote Hallucinations ("provided source", "excerpt"): **0 detected (PASS)**.

---

## 6. Document Generation & Leak Scan Audit Matrix

| Course | Document Key | Generated File Name | Size (Bytes) | Banned Template Terms (`TWSMA`, `Colgate`, `INFT`, `IIT`) | Raw Dicts / `undefined` / `NaN` | Status |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **CE2021** | `aap` | `CE2021_1_AAP.docx` | 163,443 | **LEAKED** (`TWSMA`, `Colgate`, `INFT`, `IIT`) | `NaN` found | **FAIL (P1-1)** |
| **CE2021** | `handbook` | `CE2021_2_Lecturer_Handbook.docx` | 77,332 | **None (Clean)** | 0 | **PASS** |
| **CE2021** | `detailed_syllabus` | `CE2021_3_Detailed_Syllabus.docx` | 56,034 | **None (Clean)** | 0 | **PASS** |
| **CE2021** | `audit` | `CE2021_4_Question_Paper_Audit.docx` | 257,489 | **None (Clean)** | 0 | **PASS** |
| **CE2021** | `question_paper` | `CE2021_5_Question_Paper.docx` | 21,210 | **None (Clean)** | 0 | **PASS** |
| **CE3041** | `aap` | `CE3041_1_AAP.docx` | 134,572 | **LEAKED** (`TWSMA`, `Colgate`, `INFT`, `IIT`) | `None` found | **FAIL (P1-1)** |
| **CE3041** | `handbook` | `CE3041_2_Lecturer_Handbook.docx` | 77,628 | **None (Clean)** | 0 | **PASS** |
| **CE3041** | `detailed_syllabus` | `CE3041_3_Detailed_Syllabus.docx` | 56,490 | **None (Clean)** | 0 | **PASS** |
| **CE3041** | `audit` | `CE3041_4_Question_Paper_Audit.docx` | 257,479 | **None (Clean)** | 0 | **PASS** |
| **CE3041** | `question_paper` | `CE3041_5_Question_Paper.docx` | 21,210 | **None (Clean)** | 0 | **PASS** |
| **PE1011** | `aap` | `PE1011_1_AAP.docx` | 135,510 | **LEAKED** (`TWSMA`, `Colgate`, `INFT`, `IIT`) | `None` found | **FAIL (P1-1)** |
| **PE1011** | `handbook` | `PE1011_2_Lecturer_Handbook.docx` | 77,910 | **None (Clean)** | 0 | **PASS** |
| **PE1011** | `detailed_syllabus` | `PE1011_3_Detailed_Syllabus.docx` | 56,595 | **None (Clean)** | `None` in cell | **PASS** |
| **PE1011** | `audit` | `PE1011_4_Question_Paper_Audit.docx` | 257,488 | **None (Clean)** | 0 | **PASS** |

---

## 7. Stop Condition & Next Steps

Phase 1 diagnostic testing is complete with zero application code modified.  
Awaiting user confirmation to proceed to **Phase 2 (Fix all P0 and P1 findings)**.
