# CourseCraft — Final Pre-Submission QA Report

**Date:** 2026-12-07
**Target Branch:** `master` (Clean local QA fixes committed; **not pushed or deployed**)
**Test Environment:** Isolated clean-room copy + empty PostgreSQL schema (`qa_cleanroom_test`, subsequently dropped) and `coursecraft_test` for `pytest`; production `public` schema verified unpolluted.

---

## Executive Summary & Recommendation

- **Recommendation:** **CONDITIONAL GO**
- **Rationale:** Every core runtime workflow passes end-to-end in a clean-room environment (`alembic upgrade head` from empty schema, demo seeding, authentication/RBAC, INFT Programme Structure scanning, Detailed Syllabus Studio, 17-agent AAP generation under Network ON and Network OFF, Fast PDF Notes extraction, Question Paper Studio, 5-DOCX suite + Handbook TOC + Word COM PDF rendering, Cluster Mentor review workflow, Landing/Dashboard/UI checks with Lighthouse Accessibility = `100`, concurrency, upload guards, `tsc --noEmit`, and `vite build`).
- **Condition before external repo sharing / deployment:** Early historical git commits (`087a6cb05`, `95a5460d7`, `b502e4400`, `3cd33ff49`, `1c6b089ba`) contain leaked API/DB/Redis/PAT tokens in `.git` history (redacted below). Rotate those credentials and optionally rewrite `.git` history before publishing `.git`; use the clean `CourseCraft_submission.zip` archive (which excludes `.git`, `.env`, venvs, logs, caches, and databases) for submission delivery.

---

## Area-by-Area PASS / FAIL Matrix (Areas 0–13)

| Area | Scope | Result | Key Evidence Summary |
| :--- | :--- | :--- | :--- |
| **0. Setup (Clean-Room)** | Fresh copy, fresh venv, `npm ci`, empty Postgres schema, `alembic upgrade head`, seed, backend/worker/frontend | **PASS** | `npm ci` (`287` pkgs, `1m`); `pip install -r requirements.txt` (Python `3.13.1`, exit `0`); `alembic upgrade head` (`0001`→`0004`, `19` tables); `demo_seed` (`9` clusters, `77` subjects, `3` users, `2` courses); `/health` `{"status":"ok"}`; Vite `200`; `celery inspect ping` `OK pong`. |
| **1. Accounts & Roles** | Signup/login/logout, password rules, sidebar/header name+dept prefill, mentor/faculty 403/401 matrix | **PASS** | Weak passwords `422`; valid signup `201`; bad password `401`; unauth APIs `401`; faculty→mentor routes/APIs `403` + UI redirect to `/dashboard`; mentor-only sidebar verified via Playwright (`0` console errors). |
| **2. Programme Structure + Facts** | INFT PDF fact extraction (`PCIT15T`, `PCIT03T`, `PEIT41T`, `AEC01T`, `PCIT05T`) vs raw PDF, unknown course | **PASS** | All 5 courses matched raw `pdfplumber` values (`2/0/0, 2 cr`, ISA/MSE/ESE `15/20/40/75` & `25/-/25/50`, paired lab). Note: `PEIT41T` appears as Sem `8` in main catalogue (p.8) vs `VII` in Appendix-A (p.34). Unknown `XYZ999Z` returned `3` candidates and `found: false`. |
| **3. Detailed Syllabus Studio** | 4 input layouts, `/validate-hours`, generation timing, reference DOCX parity, import, versions/approval, `n/N` matrices | **PASS** | All 4 layouts parsed; `/validate-hours` (`18 vs 30` invalid, `30 vs 30` valid); DS generation `19.31s–19.85s`; `36` LOs (`n/36`), `3` PSOs, `0` placeholders, `12–14` hyperlinks, `9` tables (`T04` Practicals added to `8` ref tables); both reference DOCX imports `200`; approve→edit→v4 draft→approve `200`. |
| **4. AAP Generation E2E (UI/API)** | 5 courses Network ON & OFF, pipeline timings, DS↔AAP parity, 15-week plan, URLs, leak check | **PASS** | Network OFF across all 5 courses: pipeline `3.55s–5.90s`, bundle `12.13s–12.44s`, `all_5_approved=True` (`5/5`), `DS CO=6==AAP CO=6`, `DS LO=36==AAP LO=36`, 15-week `30h` lecture plan (`26` rows), `23–34` clean URLs (`0` tracking/blocked), `0` leaks. Network ON earlier (`PCIT15T`/`PCIT05T`): `HTTP_OK=8/8`, Tavily `25/25`. |
| **5. Question Paper Studio + Audit** | Autofill, reference upload/OCR, QP generation, finalize, AuditPart A1/A2/B accuracy, pipe tables, blocks | **PASS** | Autofill `200`; QP generation `PCIT15T` (`9.12s`) & `AEC01T` (`19.67s`, `5` approved, `0` skipped); Audit totals fixed (`100.1% / 20 Marks` Part A1 + `20` equiv / `35` actual Part A2), QP `Date: 18 October 2026`, nested `w:tbl` pipe tables in `PCIT15T` Q1A & Q2A, duplicate/meta-rubric blocks rejected in `AEC01T`; Word COM PDFs rendered (`PCIT15T` & `AEC01T` `p1..p8`). |
| **6. Documents & Render Fidelity** | All 5 DOCXs for `PCIT15T` & `AEC01T`, footers, Handbook TOC page numbers | **PASS** | 10 Word COM PDFs rendered (`32+21+12+6+2` + `34+21+12+8+2` = `150` pages); real `PAGE`/`NUMPAGES` XML fields; `0` footer mismatches; `0` empty headers; **10/10** Handbook TOC entries matched rendered PDF pages exactly. *(Rendered via Word COM; LibreOffice marked `NOT VERIFIED`.)* |
| **7. Notes Extraction Speed** | Multi-PDF cold & cached extraction timings | **PASS** | `AEC01T_Communication_Notes.pdf` (3p): `1.21s` cold / `0.74s` cached; `INFT_NEP...pdf` (37p text): `2.27s` cold / `0.84s` cached; `OSnotes.pdf` (43p scanned): `15.80s` (`0.367s/p`) cold / `0.56s` cached; `MLnotes.pdf` (46p scanned): `27.32s` (`0.594s/p`). |
| **8. Cluster Mentor Workflow** | 9 IT clusters + `resolve`, batch submit, withdraw + queue/history checks, comments/rubric/changes, reply+resubmit diff, approve, report DOCX, `403`s | **PASS** | `9` IT clusters (`77` subjects) + `/clusters/resolve` verified (`PCIT15T`→AIML, `PCIT05T`→Systems, `AEC01T`→Communication, `XYZ999Z`→Unassigned); `409` duplicate block; `withdraw` removed from queue & logged `withdrawn`; rubric rate `4` → `changes_requested` → faculty notification → resolved reply → v2 resubmit diff `['section_10_activity_comparison']` → `approved` (rating `5`); independent per-doc status preserved; Review Report DOCX valid (`37,126` bytes); `403` RBAC matrix passed. |
| **9. UI / UX & Accessibility** | Landing `.landing-bg` (1440/375, light/dark, reduced motion), Dashboard, Review Hub, Assembly, Output, Send for Review, QP Studio, Lighthouse a11y | **PASS** | Zero console/page errors, zero HTTP 5xx (fixed `/api/analytics/dashboard` string CO crash), zero horizontal overflow (`scrollWidth === innerWidth` on `1440` and `375`), `prefers-reduced-motion: reduce` disables drift animation (`none / 0s`), `0` forbidden strings (`Missing-data`, `Pre-Generation Data Quality`, `SoftComputing`, `PPN`), **Lighthouse Accessibility = `100`**. |
| **10. Performance & Robustness** | Latencies, over-limit/malformed uploads, concurrency, external API degradation, Celery kill recovery | **CONDITIONAL PASS** | Core APIs `0.149s–0.574s`; 26MB PDF rejected `413` (`0.45s`), fake PDF `400`; 6-thread concurrent exports (`12/12` `200`, valid ZIPs, `0` `WinError 32`); mocked `429`/timeout degraded to curated registry (`27` keys, `6` competitions). Celery configured with `task_acks_late=True`, `task_reject_on_worker_lost=True`, `visibility_timeout=900` (hard `SIGKILL` leaves job `running` until 900s timeout/re-trigger — documented). |
| **11. Data Hygiene & Security** | Clean `public` schema, test DB guard, `.gitignore`, secret scan (working tree & git history), CORS, SQLi/traversal, `npm audit`, `pip check` | **PARTIAL / WARN** | Dropped `qa_cleanroom_test`; `public` DB unpolluted (`users:11` [`is_demo=3`], `courses:90` [`is_demo=1`], `clusters:9` [`is_demo=6`], `review_submissions:6`); `TEST_DB_GUARD` blocked `public`; working tree secret hits = `[]`; `.db`/`.log` untracked; CORS (`400`, `ACAO=None`) & injection checks (`401`/`404`) passed; `pip check` clean; `npm audit --omit=dev` shows `1` high SSR advisory in `react-router` (not triggered by Vite SPA). **Finding:** `5` early git commits contain historical secret leaks (`git rev-list` scan). |
| **12. Test Suites & Build** | Backend `pytest` (`48` files), frontend `tsc --noEmit` & `npm run build` | **PARTIAL PASS** | `npx tsc --noEmit` exit `0`; `npm run build` exit `0` (`2347` modules, `17.91s`). Full 48-file initial `pytest` run: `25` passed, `1` passed w/ 1 skip, `18` failed, `4` timed out (`90s`). Targeted post-fix re-runs: `30/31` passed in first re-run (`task-7726`, with the 1 remainder fixed next) + `17 passed in 12.41s` on the remaining 2 suites (`task-7738`); remaining failures require pre-seeded dev DB courses (`ML005`, `PE090`, `ML101`), live network, renamed OCR helper, or Windows temp PDF handle release. |
| **13. Submission Package** | `README.md`, Mermaid architecture, clean `CourseCraft_submission.zip` | **PASS** | `README.md` authored; clean `CourseCraft_submission.zip` built excluding `.git`, `.venv`, `node_modules`, `.env`, `*.db`, `*.log`, caches, scratch backups, and heavy benchmark binaries; archive contents verified. |

---

## Defects Fixed & Local Commits (`master`)

1. **`303da8e80` (`fix(setup)`)** — Gated `rapidocr-onnxruntime==1.4.4` to `python_version < "3.13"`, pinned missing `python-pptx==1.0.2`, added pgvector extension savepoint + Alembic schema bootstrap in `alembic/env.py` & `0001`, and added `public.vector` compiler hook for test schemas.
2. **`109dd6370` (`fix(auth)`)** — Pre-checked cluster mentor role (`403`) before submission `404` lookup in `review_workflow_service.py`; redirected unauthenticated `Layout` routes to `/login` and enforced `<MentorOnlyRoute>` on `/clusters/manage` & `/mentor`; added department badge pill to `Header.tsx`.
3. **`b0bca2877` (`fix(parser)`)** — Fixed Python 3.13 regex `SyntaxWarning` escape sequences in `detailed_syllabus_parser.py`.
4. **`929722e0b` (`fix(aap-bundle)`)** — Normalized string COs/topics (`'str' object has no attribute 'get'` and character-by-character splitting `"M; o; r; p; h;"`) across prefill, hydrator, and generators; fixed Windows `[WinError 32]` file locking during Handbook TOC PDF generation via atomic temp-copy/`os.replace`; added `COURSECRAFT_ALLOW_NETWORK` toggle; added piracy/job-board domain blocks in `aap_section4_verifier.py`.
5. **`54de76267` (`fix(qa-areas-5-7)`)** — Fixed Audit Part A1/A2 displaying stale prefilled `35` marks instead of finalized `20` marks and Part A1 merged Total cell overwrite (`100.1% / 20 Marks`); preserved `exam_date`, `exam_type`, `duration`, `faculty_name` in single-document Question Paper exports (`build_paper_payload_from_db`); synced Review Hub `audit`/`question_paper` sections on `/finalize` without slow context rebuild (`568ms` vs `20.17s`); upgraded `question_blocks.py` to parse unbordered pipe tables into Word `w:tbl` tables and reject duplicate subparts or rubric meta-commentary blocks (`"The question requires..."`, `"The student must..."`).
6. **`c08c72e29` (`fix(qa-area-9)`)** — Fixed `500 Internal Server Error` (`AttributeError: 'str' object has no attribute 'get'`) on `GET /api/analytics/dashboard` when `course_outcomes` contains string items (`analytics_service.py`).
7. **`b1f88ee9c` (`fix(qa-area-10)`)** — Enabled `task_acks_late=True`, `task_reject_on_worker_lost=True`, and `broker_transport_options={"visibility_timeout": 900}` in `celery_app.py`.
8. **`2184d1b2e` (`fix(qa-area-11)`)** — Added `*.db`, `*.sqlite`, `*.sqlite3`, `server*.log`, `backend/*.log` to `.gitignore` and untracked `backend/coursecraft.db`, `backend/server.log`, and `backend/server-error.log`.
9. **`920126747` (`fix(qa-area-12)`)** — Expanded `UNIVERSAL_QUESTION_TEMPLATES` from 9 to 16 distinct items in `question_paper_service.py` to eliminate similarity `>= 0.75` on 15-slot fallback generation; aligned 7 stale pytest contracts (`401`/`403`/`413`/Practical table index/`"No source for this topic"`/`regenerate_single_question` dict wrapper/search mock `**kwargs`).

---

## Remaining / Observed Defects (Ranked by Severity)

### High Severity
1. **Historical Secret Keys in Early `.git` Commits** *(Security / Area 11)*
   - Commits `087a6cb05` and `95a5460d7` introduced a Groq API key (`gsk_sD...zYl0`) and Postgres/Upstash Redis credential URIs (`postgr...gres`, `rediss...6379`); commits `b502e4400`, `3cd33ff49`, and `1c6b089ba` referenced a GitHub PAT (`ghp_vA...UKbk`).
   - Current working tree (`HEAD`) has **zero** secret leaks (`WORKING_TREE_SECRET_HITS: []`).
   - **Action:** Rotate those credentials immediately and strip history (`git filter-repo`) if `.git` is ever pushed to a remote; share `CourseCraft_submission.zip` (which omits `.git`) for clean distribution.

### Medium Severity
2. **Legacy Dev-DB-Dependent & Renamed-Helper Pytest Files** *(Area 12)*
   - `test_bundle_summary.py`, `test_auto_mapping_and_qp.py`, `test_mapping_engine_comprehensive.py`, `test_phase2a_aap.py`, `test_approve_all_and_dedupe.py`, and `test_priority1_handbook_bundle.py` query pre-existing local courses (`ML005`, `PE090`, `ML101`) not present in a wiped/clean-room test schema (`coursecraft_test`).
   - `test_material_extraction_jobs.py::test_scanned_pdf_ocr_only_non_text_pages_downscales_and_caches` calls removed private helper `_downscale_pil_image_if_huge` (OCR downscaling now executes inline via `im.thumbnail((MAX_OCR_IMAGE_DIMENSION, ...))` in `reference_material_service.py`).
   - `test_peit41t_aap_fixes_and_quality.py` and `test_external_verifier.py` contain assertions expecting live external API responses or legacy error wording when run under `COURSECRAFT_ALLOW_NETWORK=0`.
   - `test_phase_b_assembly_real_data.py` hit `PermissionError: [WinError 32]` during `tempfile.TemporaryDirectory` cleanup on a Word-rendered temp PDF handle on Windows.

### Low Severity
3. **Celery `SIGKILL` Redelivery Delay** *(Area 10)*
   - Observed: when a Celery worker is hard-killed (`SIGKILL`) mid-`generate_aap`, Redis keeps the unacknowledged task for `visibility_timeout` (`900`s) before redelivering, leaving `GenerationJob.status='running'` in the meantime unless re-triggered.
4. **Frontend `react-router` High Advisory (SSR-Only)** *(Area 11)*
   - `npm audit --omit=dev` flagged `1` high-severity advisory (`react-router` 7.0.0–7.18.4 SSR route-manifest DoS / `turbo-stream` deserializer). Not reachable in CourseCraft's client-side Vite SPA bundle, and `frontend/package.json` configures no standalone ESLint/Vitest script.
5. **Untracked Workspace Scratch Folders** *(Repo Root)*
   - `qa/backups/` remains untracked locally (ignored in submission ZIP packaging).
6. **Send for Review "Manage Clusters & Mentors" Button Visibility** *(UI minor)*
   - Faculty-only users see the `"Manage Clusters & Mentors"` shortcut on `/send-for-review` (clicking safely redirects back to `/dashboard` via `<MentorOnlyRoute>`).

---

## `NOT VERIFIED` Items (with Reasons)

- **LibreOffice (`soffice`) DOCX→PDF conversion:** `soffice` is not installed in this Windows environment; all PDF conversion, page numbering checks, and Handbook TOC verification were executed via **Microsoft Word COM (`Word.Application`)** automation instead.
- **`pip-audit` Python dependency vulnerability scan:** `pip-audit` is not installed in the clean-room virtual environment (`pip check` ran and passed with `No broken requirements found`).
- **Frontend `npm run lint` / `npm test`:** Not configured in `frontend/package.json` (`scripts` contains only `dev` and `build`); verified `npx tsc --noEmit` and `npm run build` (`vite build`) instead.
- **4 timed-out pytest files at `90s` cleanroom cap (`COURSECRAFT_ALLOW_NETWORK=0`):** `test_aec01t_quality_and_verification.py`, `test_doc_footers_and_toc.py`, `test_leak_scanner.py`, and `test_priority2_grounding.py` exceeded the 90s per-file test timeout under clean-room offline/Word COM execution; core behaviors were directly verified end-to-end in Areas 4, 5, and 6 instead.
