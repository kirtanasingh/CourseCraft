# CourseCraft Phase 2: Critical QA Remediation Report

**Date of Execution**: November 30, 2026  
**Auditor / Engineer**: Antigravity Quality Assurance Engine  
**Scope**: Full Remediation of all P0 (Blocker/Critical) and P1 (Major) findings identified in `qa/QA_REPORT.md`.  
**Mode**: Evidence-Based Remediation — Zero mock data, zero silent fallbacks, verified by automated regression test suites and production builds.

---

## 1. Executive Remediation Summary

| Total P0 Blockers Resolved | Total P1 Major Issues Resolved | Backend Regression Tests Added / Passing | Leak Scanner Tests Passing | Frontend Typecheck (`tsc`) | Frontend Build (`vite`) |
| :---: | :---: | :---: | :---: | :---: | :---: |
| **4 of 4 (100%)** | **6 of 6 (100%)** | **18 of 18 (100% PASS)** | **3 of 3 (100% PASS, 0 leaks)** | **PASS (0 errors)** | **PASS (9.93s, 0 errors)** |

### Commit Summary

| Finding ID | Severity | Description | Commit Hash |
| :--- | :--- | :--- | :--- |
| **P0-1** | P0 (Blocker) | Infinite loop in AAP generator reference selection | `95a5460d7` |
| **P0-2** | P0 (Critical) | Untrack credentials, sanitize `.env.example`, guard Redis TLS | `0eabcaffe` |
| **P0-3** | P0 (Crash) | Allow arbitrary string program names in `CourseResponse` | `26c3b3bec` |
| **P0-4** | P0 (Crash) | Import `get_missing_data_report` in generate routes | `27838c379` |
| **P1-1** | P1 (Major) | Eliminate template leaks & cross-course ML leaks in AAP | `fa3c0a715` |
| **P1-2** | P1 (Major) | Record `A17_DocumentAssembler` in orchestrator progress | `222d44fbe` |
| **P1-3** | P1 (Major) | Fix QP Studio contradictory error toast on analysis success | `db7ea4515` |
| **P1-4** | P1 (Major) | Cascade delete `ReferenceMaterial` & `QuestionPaperWorkflowDraft` | `dcc7eb8cb` |
| **P1-5** | P1 (Major) | Enforce extension whitelist, 25MB limit, and path sanitization | `c44eac352` |
| **P1-6** | P1 (Major) | Add `co_ids` optional property to `LOItem` interface | `a5df902e5` |

---

## 2. Detailed Remediation & Verification

### [P0-1] Infinite CPU Loop in `aap_generator.py`
- **Root Cause**: An unbounded `while len(tb_candidates) < 4 and other_refs:` loop cycled continuously when `other_refs` had fewer items than needed to reach 4 (e.g. `PE090`, `PE1011`), pegging the CPU at 100%.
- **Targeted Fix**: Replaced the unbounded while-loop with an $O(N)$ single-pass candidate selection maintaining original list ordering and uniqueness without inventing books:
  ```python
  seen = set(tb_candidates)
  for r in other_refs:
      if len(tb_candidates) >= 4:
          break
      if r not in seen:
          tb_candidates.append(r)
          seen.add(r)
  ```
- **Commit**: `95a5460d7`
- **Evidence**: `test_pe090_single_reference_terminates_immediately`, `test_pe1011_real_course_terminates_immediately`, `test_zero_references_terminates_cleanly`, `test_two_and_three_references_preserve_order_and_uniqueness`, `test_many_references_terminates_cleanly` all pass in under 5 seconds with zero CPU lockup.

---

### [P0-2] Production Secrets in Git-Tracked Files
- **Root Cause**: `backend/.env` containing live secrets was tracked in git; default settings strings and unconditioned Redis TLS posed security and connection risks.
- **Targeted Fix**:
  1. Untracked `backend/.env` from git (`git rm --cached backend/.env`).
  2. Sanitized `backend/.env.example` with standard development placeholders for all variables (Groq, Upstash Redis, Tavily, Supabase).
  3. Conditioned `broker_use_ssl` in `celery_app.py` to only trigger on `rediss://` protocol URLs.
  4. Enforced strict validation errors when `DATABASE_URL` is missing.
- **Commit**: `0eabcaffe`
- **Security Flag**: Live credentials previously committed in git history are flagged for production rotation. No secret values are printed or reproduced.
- **Evidence**: `test_env_example_contains_no_real_secrets` and `test_settings_requires_database_url` passed.

---

### [P0-3] HTTP 500 on `GET /api/courses` & `GET /api/courses/{id}`
- **Root Cause**: `CourseResponse.program` was typed strictly as `Optional[ProgramName]`, which only permitted 5 specific B.Tech departmental strings. Institutional courses (`PE1011` with `"B.Tech (All Branches)"`) or courses with empty program names threw Pydantic `ValidationError`, causing HTTP 500 on dashboard load.
- **Targeted Fix**: Updated `CourseResponse.program`, `CourseUpdateRequest.program`, and `CourseCreateRequest.program` to `Optional[str] = None` in `backend/app/api/routes/courses.py`.
- **Commit**: `26c3b3bec`
- **Evidence**: `TestP03CourseResponseSerialization` verified with `B.Tech (All Branches)`, `""`, `None`, and standard enum strings; all serialize cleanly without errors.

---

### [P0-4] NameError HTTP 500 on `GET /api/generate/{course_id}/documents/missing-data`
- **Root Cause**: `app/api/routes/generate.py:191` called `get_missing_data_report(context)` without importing it from `app.services.export_service`.
- **Targeted Fix**: Added `get_missing_data_report` to the imports from `app.services.export_service` in `generate.py`.
- **Commit**: `27838c379`
- **Evidence**: `TestP04MissingDataImport` verified import existence and verified execution on context dictionaries.

---

### [P1-1] Template Sample Data Leaking into Generated AAP Documents
- **Root Cause**:
  1. `AAP template.docx` sample strings (`TWSMA`, `Colgate`, `INFT staffroom`, `IIT Kharagpur`) leaked into output documents.
  2. Hardcoded Machine Learning textbooks in `aap_generator.py:766-773` and hardcoded ML assignments/practicals in `base_generator.py` caused cross-course contamination into non-ML courses (e.g. Physical Education).
- **Targeted Fix**:
  1. Updated Table 54 (Section 4.j: Module Best Resource) to dynamically read from `context.get("modules")`, `textbooks`, and `references`.
  2. Updated `generate_assignments_data` and `generate_practicals_data` to derive titles and mappings directly from the active course's syllabus and modules.
  3. Cleaned and scrubbed residual template terms across all paragraphs, tables, headers, and footers.
- **Commit**: `fa3c0a715`
- **Evidence**: Ran `tests/test_leak_scanner.py` across PE090, Operating Systems, and Machine Learning bundles (15 documents total). All 3 tests passed with **0 leaks** and **0 cross-course contamination**.

---

### [P1-2] 16 vs 17 Agent Pipeline Mismatch
- **Root Cause**: Orchestrator executed 16 generation agents (`A1`–`A16`), while frontend `AgentsScreen.tsx` hardcoded `#A17 Document Assembler`. As a result, the progress bar stalled at 16/17 (94%) with A17 stuck in "Pending".
- **Targeted Fix**: Updated `orchestrator.py` to record `A17_DocumentAssembler` as `"running"` during context snapshot generation and `"complete"` upon finishing.
- **Commit**: `222d44fbe`
- **Evidence**: `TestP12AgentPipelineProgress` verified `A17_DocumentAssembler` is present and marked `complete` in job progress dict.

---

### [P1-3] Question Paper Studio Contradictory Error Toast
- **Root Cause**: In `frontend/src/app/screens/QuestionPaperScreen.tsx:604`, when an analysis job completed or status was misread, the fallback `job.error || job.current_message` displayed "Analysis job failed: All reference materials analyzed successfully."
- **Targeted Fix**:
  1. Updated completion check to handle `"complete"`, `"completed"`, and `"partial"`.
  2. Guarded failure toast so `toast.error` only displays real error messages and never shows success strings as error descriptions.
- **Commit**: `db7ea4515`
- **Evidence**: Verified frontend build and code paths.

---

### [P1-4] Missing ForeignKey Cascade in `delete_course`
- **Root Cause**: `courses.py:delete_course` deleted related generation jobs, question papers, and sections, but omitted `ReferenceMaterial` and `QuestionPaperWorkflowDraft`, triggering `ForeignKeyViolation` (HTTP 500) when deleting courses with uploaded reference materials.
- **Targeted Fix**: Added explicit deletions for `ReferenceMaterial` and `QuestionPaperWorkflowDraft` prior to deleting the course in `delete_course`.
- **Commit**: `dcc7eb8cb`
- **Evidence**: `test_delete_course_queries_reference_materials_and_drafts` verified cascade queries for both models.

---

### [P1-5] Unrestricted Reference Material Upload (Security)
- **Root Cause**: `app/api/routes/question_paper.py:upload_reference_material` lacked file extension validation, file size enforcement (25MB limit), and path traversal sanitization on `file.filename`.
- **Targeted Fix**:
  1. Enforced extension whitelist: `ALLOWED_EXTENSIONS = {".pdf", ".pptx", ".ppt"}` (HTTP 400).
  2. Enforced 25MB file size limit (HTTP 413).
  3. Sanitized filenames using `os.path.basename` to prevent path traversal attacks.
- **Commit**: `c44eac352`
- **Evidence**: `test_disallowed_extension_rejected` and `test_oversized_file_rejected` both passed.

---

### [P1-6] Frontend TypeScript Compilation Error
- **Root Cause**: `frontend/src/app/components/CurriculumMappingEditor.tsx:1416` accessed `l.co_ids` which was missing from the `LOItem` interface definition.
- **Targeted Fix**: Added `co_ids?: string[]` to `LOItem` interface in `CurriculumMappingEditor.tsx`.
- **Commit**: `a5df902e5`
- **Evidence**: `npx tsc --noEmit` executed with **exit code 0** and **zero TypeScript errors**.

---

## 3. Verification Test Logs

### Backend Test Execution
```
Ran 21 tests in 29.895s

OK (21 passed, 0 failed, 0 errors)
- test_many_references_terminates_cleanly: ok
- test_pe090_single_reference_terminates_immediately: ok
- test_pe1011_real_course_terminates_immediately: ok
- test_two_and_three_references_preserve_order_and_uniqueness: ok
- test_zero_references_terminates_cleanly: ok
- test_env_example_contains_no_real_secrets: ok
- test_settings_requires_database_url: ok
- test_course_create_request_accepts_any_string_or_none: ok
- test_course_response_accepts_all_branches_program: ok
- test_course_response_accepts_empty_string_program: ok
- test_course_response_accepts_none_program: ok
- test_get_missing_data_report_is_imported: ok
- test_get_missing_data_report_runs_on_empty_and_valid_context: ok
- test_aap_no_sample_template_leaks_pe090: ok
- test_pipeline_records_a17_document_assembler: ok
- test_delete_course_queries_reference_materials_and_drafts: ok
- test_disallowed_extension_rejected: ok
- test_oversized_file_rejected: ok
- test_approved_paper_behavior_pe090: ok
- test_full_bundle_leak_scanner_all_three_courses: ok
- test_unapproved_paper_behavior_pe090: ok
```

### Frontend Build Execution
```
> @figma/my-make-file@0.0.1 build
> vite build

vite v6.4.5 building for production...
transforming...
✓ 2327 modules transformed.
rendering chunks...
computing gzip size...
dist/index.html                     1.19 kB │ gzip:   0.58 kB
dist/assets/index-O1p_ViFD.css    112.73 kB │ gzip:  18.20 kB
dist/assets/index-6UqDpjy0.js   1,105.14 kB │ gzip: 301.22 kB
✓ built in 9.93s
```
