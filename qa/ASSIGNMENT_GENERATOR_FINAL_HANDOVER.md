# Assignment Generator Reliability Fix — Final Handover Report

**Date:** 2026-12-11  
**Branch:** `master`  
**Commit Status:** Uncommitted (all source changes and test artifacts safely preserved in the working tree; no push or deploy performed)

---

## 1. Completed Implementation & Changed Files

### Modified Files (11)
- `backend/app/services/assignment_allocator.py` — Bounded forward-checked `_exact_balanced_fill_fallback` (`max_nodes=25_000`), `K=20` multi-restart SHA256 seed derivation with stricter `0.8 * tolerance` internal target, `O(1)` incremental `_maximize_neighbor_distances` run once on the winning solution, non-varying dimension zero-delta unblocking, exact `analyze_tier_feasibility` (including per-value and DP pigeonhole bounds) + `TierFeasibilityError`, and central `classify_assignment_error`.
- `backend/app/services/assignment_allocation_service.py` — One-query `IN` preload of `AssignmentItemVersion` rows (eliminating N+1 queries), `rebalance_design_dimension_tiers` fallback when restarts fail feasibility/tolerance, persisted `used_seed` on `batch.allocator_seed` and `allocator_stats`, and separate `error_code` / `user_message` / `technical_detail` persistence.
- `backend/app/services/assignment_design_service.py` — `rebalance_design_dimension_tiers` (LLM re-tagging of `easy`/`medium`/`hard` labels only), explicit mandatory bank-column checklist in `_build_design_prompt`, strict `Parameter Set` gating to numerical questions only, `"sections"`/`"items"` requirement aliases, and `_repair_missing_columns_targeted`.
- `backend/app/services/assignment_batch_service.py` — Replaced N+1 division/item/version flushes in `create_assignment_batch` with Python UUID pre-generation and SQLAlchemy bulk `insert` statements.
- `backend/app/services/assignment_job_service.py` — Auto-retry once with a fresh seed on `allocation_failed`, plain-language `user_message` separation, `[ASSIGNMENT_JOB_FAILED]` `ERROR`/`WARNING` structured logging on job and watchdog failures, and `allocate_to_export` mode support.
- `backend/app/models/assignment.py` — Added `error_code`, `user_message`, and `technical_detail` columns on `AssignmentBatch`.
- `backend/app/schemas/assignment.py` — Added `error_code`, `user_message`, `technical_detail` to batch/job response schemas and added `RetryBatchRequest`.
- `backend/app/api/routes/assignments.py` — Updated batch/job serializers and added `POST /api/assignments/batches/{batch_id}/retry` (reuses stored `design_json`, skips design LLM, rotates `allocator_seed`).
- `backend/main.py` — Startup `ALTER TABLE assignment_batches ADD COLUMN IF NOT EXISTS` for `error_code`, `user_message`, `technical_detail`.
- `frontend/src/app/lib/api.ts` — Added `error_code`, `user_message`, `technical_detail` types and `assignmentsApi.retryBatch(...)`.
- `frontend/src/app/screens/AssignmentGeneratorScreen.tsx` — Plain-language failure banner with **Try again** (`data-testid="try-again-btn"`), **Try again** action in **Previous assignments** (`data-testid="retry-batch-*"`), `allocation_ready` status pill (`Balanced versions ready`), and `technical_detail` confined inside **Details and checks** (`data-testid="technical-detail-box"`).

### Added / QA Files
- `backend/tests/test_assignments_reliability.py` — Allocator regression/property tests, impossible-config proofs, bulk SQL query count test, auto-retry & `[ASSIGNMENT_JOB_FAILED]` logging test, fast `/retry` endpoint test, and tier rebalance + targeted parity repair test.
- `qa/verify_reliability_ui.py` — Playwright UI proof script for injected `allocation_failed` -> **Try again** -> fast recovery.
- `qa/reliability/01_failure_banner.png`, `qa/reliability/02_previous_list_retry.png`, `qa/reliability/03_retry_success.png` — UI verification screenshots.

---

## 2. Verified Test Results & Exact Counts

### Assignment Backend Suite (`COURSECRAFT_TESTING=1`)
- **Earlier interrupted run (`task-14126` checkpoint before pause):** `23/41` passed (`Phase 1: 5/5`, `Phase 2: 6/6`, `Phase 3: 8/8`, `Phase 4: 4/5`).
- **Completed run (`task-14142`, finished `2026-12-11T14:07:53Z`):** **`41 passed, 6 warnings in 1841.72s (0:30:41)`**:
  - `tests/test_assignments_phase1.py`: **5/5 passed**
  - `tests/test_assignments_phase2.py`: **6/6 passed**
  - `tests/test_assignments_phase3.py`: **8/8 passed**
  - `tests/test_assignments_phase4.py`: **5/5 passed**
  - `tests/test_assignments_phase4b.py`: **5/5 passed**
  - `tests/test_assignments_phase4c.py`: **4/4 passed**
  - `tests/test_assignments_reliability.py`: **8/8 passed**
- **Non-assignment backend tests** (`backend/tests/` outside `test_assignments_*.py`): **NOT VERIFIED** (not run).

### Allocator 300-Config Stress Test (`task-13839`)
- Completed in **43.22s**:
  - **287/300 passed**
  - **13/300 proven mathematically impossible** (`11` Per-value pigeonhole bound, `2` Single varying dimension)
  - **0 unexplained failures**
  - `N=160` timings (10 runs): avg **26.7ms**, max **119.8ms**
  - `N=1000` timings (9 runs): avg **184.4ms**, max **546.9ms**

### Stored Batch `a441f887` Reproduction (`task-14007`, `coursecraft_test`)
- **Before:** `feasible=False`, `worst_dev=1.25/1.2` (`Single varying dimension 'Application Domain'`).
- **After (`run_batch_allocation` + live Groq `rebalance_design_dimension_tiers`):** `status=allocation_ready`, `restarts=1`, `tier_rebalanced=True`, **`worst_dev=1.75/2.4`** in **6.19s**.

### Batch Creation Speed & SQL Queries (`task-14007`, `coursecraft_test`)
- `N=160`: `3.760s` (`330` SQL queries) -> **`0.32s–1.131s`** (**13 SQL queries**)
- `N=1000`: `21.192s` (`2,009` SQL queries) -> **`0.654s`** (**13 SQL queries**)

### 10-Trial Live Design Benchmark (`task-14040`)
- **Before:** Attempt-1 pass `0/10 (0%)`, `avg_tok=4,898`, `avg_sec=8.26s`.
- **After:** Attempt-1 pass **`3/10 (30%)`**, `Unused bank column` attempt-1 errors reduced from `5/10` to `1/10`, missing `'llm'` dim reduced from `3/10` to `0/10`, final pass **`9/10`**, `avg_tok=5,019`, `avg_sec=12.54s` (`RUN 2 AEC01T Case study` failed style conformity judge).

### 5 Consecutive Live `N=160` (`60/55/45`) Batches (`task-14056`, `coursecraft_test`)
Zero design or allocation failures (`restarts=1` on all 5; `sheet_rows=160` on all 5; `public` dev DB batch count preserved at `8`):

| # | Course | Type | Job | Batch Status | Restarts | Worst Dev / Tol | Ready / Zip Docs | Duration |
|---|---|---|---|---|---:|---:|---:|---:|
| 1 | `PEIT41T` | Written assignment | `complete` | `assignments_partial` | 1 | `1.0 / 2.4` | `157 / 160` | `448.19s` |
| 2 | `PCIT05T` | Case study | `complete` | `assignments_ready` | 1 | `1.0 / 1.6` | `160 / 160` | `378.67s` |
| 3 | `AEC01T` | Presentation | `complete` | `assignments_partial` | 1 | `1.0 / 1.6` | `158 / 160` | `336.51s` |
| 4 | `PEIT41T` | Case study | `complete` | `assignments_partial` | 1 | `0.0 / 1.2` | `152 / 160` | `380.95s` |
| 5 | `PCIT05T` | Written assignment | `complete` | `assignments_partial` | 1 | `1.0 / 2.4` | `159 / 160` | `765.97s` |

### Frontend Verification (`task-13992`, color audit, `task-14102`)
- `npx tsc --noEmit` & `npm run build`: **PASSED** (0 errors).
- `node scripts/check-hardcoded-colors.mjs`: **189 in 16 files** (**0** in `AssignmentGeneratorScreen.tsx`; pre-existing baseline was 198).
- `qa/verify_reliability_ui.py`: **PASSED** — verified plain-language failure banner, **Try again** in banner & **Previous assignments** popover, and fast recovery (`Balanced versions ready (10 students)` in `4.53s`), with `public` dev DB count unchanged (`8`).

---

## 3. Not Run / Unverified Scope
- **Full non-assignment backend test suite** (`backend/tests/` excluding `test_assignments_*.py`) — **NOT VERIFIED** (stopped before running).
- All background reliability test/stress tasks (`task-13718`, `task-14142`) are no longer active.

---

## 4. Known Issues & Unresolved Questions
1. **Partial student completions in Phase 3 (`152–159 / 160`):** In 4 of the 5 live `N=160` batches, 1–8 students remained `needs_attention` after automated Phase 3 coherence/fidelity remediation (`assignments_partial`). Allocation and sheet export (`160/160` rows) succeeded on all 5.
2. **Design Attempt-1 Parity / Style Conformity:** Attempt-1 pass improved from `0/10` to `3/10`, with occasional remaining issues (`Case study` style conformity in `RUN 2`, inline numerical percentages, or `requirements` vs `sections` formatting).
3. **Untracked Pre-existing Directories:** `qa/backups/` and `qa/screenshots/final_qa/` are untracked in the repo from prior sessions and should be excluded from any reliability commit.

---

## 5. Git Integrity & Safety Check
- **Branch:** `master`
- **Modified (11):** `backend/app/api/routes/assignments.py`, `backend/app/models/assignment.py`, `backend/app/schemas/assignment.py`, `backend/app/services/assignment_allocation_service.py`, `backend/app/services/assignment_allocator.py`, `backend/app/services/assignment_batch_service.py`, `backend/app/services/assignment_design_service.py`, `backend/app/services/assignment_job_service.py`, `backend/main.py`, `frontend/src/app/lib/api.ts`, `frontend/src/app/screens/AssignmentGeneratorScreen.tsx` (`1789 insertions(+), 226 deletions(-)`).
- **Untracked:** `backend/tests/test_assignments_reliability.py`, `qa/verify_reliability_ui.py`, `qa/reliability/`, `qa/ASSIGNMENT_GENERATOR_FINAL_HANDOVER.md`, plus pre-existing `qa/backups/` and `qa/screenshots/final_qa/`.
- **Secrets / Hygiene:** Zero `.env` files, API keys, DB dumps, or generated exports in the modified/added file list. Dev DB `public.assignment_batches` count confirmed unchanged at `8`. All changes remain safely uncommitted on `master`.

---

## 6. Exact Commands to Resume Verification Later

```powershell
# 1. Run non-assignment backend test suite (inside isolated coursecraft_test DB)
$env:COURSECRAFT_TESTING="1"
cd CourseCraft\backend
.\venv\Scripts\python.exe -m pytest --ignore=tests/test_assignments_phase1.py --ignore=tests/test_assignments_phase2.py --ignore=tests/test_assignments_phase3.py --ignore=tests/test_assignments_phase4.py --ignore=tests/test_assignments_phase4b.py --ignore=tests/test_assignments_phase4c.py --ignore=tests/test_assignments_reliability.py -q

# 2. Re-run fast reliability unit tests if desired (no live LLM calls)
.\venv\Scripts\python.exe -m pytest tests/test_assignments_reliability.py -v

# 3. Review staged diff before committing locally
cd ..
git status --short
git diff --stat
```

---

## 7. Next Three Recommended Actions (In Order)
1. **Run the non-assignment backend test suite** using command #1 above and compare against any pre-existing baseline failures.
2. **Stage and commit only the Assignment Generator Reliability files** (`backend/app/...`, `backend/main.py`, `backend/tests/test_assignments_reliability.py`, `frontend/src/app/...`, `qa/verify_reliability_ui.py`, `qa/reliability/`, `qa/ASSIGNMENT_GENERATOR_FINAL_HANDOVER.md`), excluding `qa/backups/` and `qa/screenshots/final_qa/`.
3. **Optional follow-up (next milestone):** Investigate why 1–8 students per `N=160` batch remained `needs_attention` after Phase 3 coherence/fidelity auto-remediation so 5/5 reach `assignments_ready` without needing "Fix now".
