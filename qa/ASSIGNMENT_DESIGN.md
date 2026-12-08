# Assignment Generator Architecture & Design Specification

Status: **Phase 1 Implemented / Phase 2+ Designed**
Target System: CourseCraft (FastAPI + PostgreSQL + Celery/Thread Job Queue + React/Vite)

---

## 0. Step 0 Reuse & Environment Evidence

### Existing Platform Primitives Reused
- **Auth & RBAC**: `app.core.dependencies.get_current_user` (JWT + `token_version`), `app.services.review_workflow_service.get_user_roles` (`"faculty"` vs `"cluster_mentor"`), and frontend `FacultyOnlyRoute` in `frontend/src/app/routes.tsx`.
- **Course, Syllabus & Structure Grounding**:
  - `app.models.course.Course` + `course.context_snapshot` (`confirmed_structure_facts`, `faculty_details`, `course_outcomes`)
  - `app.models.detailed_syllabus.DetailedSyllabus` (versioned `"Approved"` / `"Draft"` COs, LOs, modules, verified `textbooks`, `reference_books`, `online_references`)
  - `app.api.routes.structure.load_saved_structure_facts_for_course` (ISA / MSE / ESE marks, theory hours, credits)
- **LLM Gateway & Rate Limiting**: `app.agents.base.request_groq_completion` (`_throttle_groq_call` rolling RPM/TPM limiter, `_is_retryable_groq_error`, `_retry_after_seconds`, `_parse_json_object`).
- **Background Jobs & Watchdog**: Pattern from `app.services.detailed_syllabus_job_service` (`JOB_STATE_DIR` atomic JSON snapshots, cancel event, startup/poll recovery marking stale `queued`/`generating` jobs on backend restart) and `app.tasks.generation_tasks` (`_has_live_celery_worker` with thread fallback).
- **DOCX, ZIP & PDF Utilities**:
  - `python-docx` builders (`app.services.generators.base_generator` and `app.services.detailed_syllabus_studio_docx`)
  - `zipfile.ZipFile` bundling (`app.services.export_service`)
  - `app.services.generators.base_generator.render_docx_to_pdf(src, out_pdf, timeout_s=45)`

### PDF Converter Capability Probe (Observed on Host)
- `soffice` / `libreoffice`: **Not installed** (not in `PATH`, not in `Program Files`)
- `win32com` / `docx2pdf` / `reportlab`: **Not installed** (`pywin32` absent)
- `fitz` (PyMuPDF): **Installed** (`True`)
- `C:\Program Files\Microsoft Office\root\Office16\WINWORD.EXE`: **Installed** (`True`), invoked by `render_docx_to_pdf` via headless PowerShell COM automation (`Word.Application` -> `ExportAsFixedFormat(..., 17)`).
- **Architectural Consequence**: `.docx` is always the primary artifact. PDF export is **strictly on-demand per single assignment** (`GET /api/assignments/items/{item_id}/pdf` in Phase 2+) using `render_docx_to_pdf` (LibreOffice headless on Linux/Docker, MS Word COM on Windows). If neither binary is available at runtime, the endpoint returns HTTP `503` with clear installation guidance — never silently fails and never eagerly batch-converts `N` PDFs.

### Reference Baseline Analysis (`Assignment_10_DAV.docx`)
Programmatically parsed via `python-docx`:
- `40` paragraphs, `4` tables.
- **Table 0** (`6x2`): Header metadata (`Course Outcome`, `CO5 ...`).
- **Table 1** (`8x3`): 7 requirements summing to **15 marks** (`1 + 1 + 3 + 3 + 2 + 3 + 2`), plus 1 header row.
  - **Defect (a) observed — NOT to be copied**: Every single row in Table 1 has identical generic `"What Earns Full Marks"` text: `"Present, correctly labelled, and specific — generic or missing elements lose marks even if the overall map looks complete"`. Our Design Step enforces distinct, criterion-specific `full_marks`, `partial_marks`, and `zero_marks` descriptors per requirement.
- **Table 2** (`1x1`): Deliverables & 7 submission format rules.
- **Table 3** (`161x7`): Personalisation Bank with **160 data rows** (`No.`, `Roll No.`, `Name`, `Anchor Topic`, `Anchor Domain`, `Mandatory Cross-Link Pair`, `Interactivity Feature`):
  - `Anchor Topic`: **4** distinct values, `min=40`, `max=40`
  - `Anchor Domain`: **20** distinct values, `min=8`, `max=8`
  - `Mandatory Cross-Link Pair`: **6** distinct values, `min=26`, `max=27`
  - `Interactivity Feature`: **17** distinct values, `min=9`, `max=10`
  - Distinct 4-tuples: **160 / 160** (100% unique).
- **Defect (b) observed — NOT to be copied**: Tail paragraphs after the bank contain an unrelated leftover `Section B / Question 2` prompt block. Output validators reject any trailing unrelated section markers.

> Note on Spec Attachments: Only `Assignment_10_DAV.docx` was present in `.user_uploaded/` alongside the prompt amendments; any external separate 14-section spec document not present on disk is treated as unattached, with this document + the prompt serving as the source of truth.

---

## 1. Core Invariants & Guardrails

1. **No Student PII**: CourseCraft never collects, accepts, stores, or predicts real student names or roll numbers.
   - Every student item uses deterministic anonymous identifiers: `"<DivisionName> – Student <k>"` (e.g., `"Division 1 – Student 1"`, `1 <= k <= division.student_count`).
   - Student assignment documents include blank write-in header lines: `Name: ______________________   Roll No.: ______________________`.
   - Teacher Excel Personalisation Bank includes blank `Roll No.` and `Name` columns so faculty can paste class rosters offline.
2. **Zero Hardcoding**: Neither course codes (`PEIT33T`), CO numbers (`CO5`), mark totals (`15`), DAV topics, domains, pairs, features, nor cohort sizes (`160`) are hardcoded in production code. Everything derives dynamically from the course's Detailed Syllabus, Programme Structure, and LLM Design Step.
3. **Verified Resources Only**: Any textbook, paper, or online URL placed into an assignment document must come verbatim from already-verified `DetailedSyllabus.content` / `AAPSection` resources (or return zero URLs cleanly if absent — never LLM-invented URLs or `"Faculty to enter"` placeholders).
4. **No Invented Absolute Dates**: Design output expresses `duration` relatively (e.g., `"1 week from date of issue"`). Specific `issue_date` / `deadline_date` strings appear only if explicitly entered by faculty in Optional Assignment Details.
5. **Immutable Versioning**: Re-generating an individual student assignment or regenerating after an edit writes a new row in `assignment_item_versions` and increments `current_version` instead of mutating prior artifacts.
6. **Batch Cap & RBAC**:
   - Maximum batch size: `MAX_BATCH_STUDENTS = 1000` (sum across all divisions; each division `>= 1`, minimum 1 division).
   - Strictly `faculty` role only; `401` if unauthenticated, `403` for mentor-only accounts or non-faculty users, `404`/`403` when accessing another user's course or batch.

---

## 2. Relational Data Model

```
+------------------------+       1:N      +------------------------+
|   assignment_batches   |--------------->|  assignment_divisions  |
+------------------------+                +------------------------+
| id (UUID PK)           |                | id (UUID PK)           |
| course_id (FK courses) |                | batch_id (FK batches)  |
| user_id (FK users)     |                | division_index (int)   |
| title (str)            |                | division_name (str)    |
| assignment_type (str)  |                | student_count (int)    |
| module_scope (str)     |                +-----------+------------+
| co_target (str, null)  |                            |
| mode (str)             |                            | 1:N
| total_marks (int, null)|                            v
| marks_suggested (bool) |                +------------------------+
| duration (str)         |                |    assignment_items    |
| issue_date (str, null) |                +------------------------+
| deadline_date (str,nl) |                | id (UUID PK)           |
| extra_options (JSON)   |                | batch_id (FK batches)  |
| design_json (JSON)     |                | division_id (FK divs)  |
| allocator_seed (int)   |                | global_index (int 1..N)|
| allocator_stats (JSON) |                | division_student_idx   |
| status (str)           |                | student_identifier (str|
| total_students (int)   |                |   unique per batch)    |
| job_id (str, null)     |                | tuple_json (JSON)      |
| error (str, null)      |                | tuple_hash (str idx)   |
| created_at / updated_at|                | difficulty_tier (float)|
+-----------+------------+                | scenario_text (text)   |
            |                             | current_version (int)  |
            | 1:N (ZIP / Master Bank)     | status (str)           |
            +------------------------+    | error (str, null)      |
                                     |    +-----------+------------+
                                     |                | 1:N
                                     v                v
                          +------------------------------------+
                          |      assignment_item_versions      |
                          +------------------------------------+
                          | id (UUID PK)                       |
                          | item_id (FK assignment_items)      |
                          | version (int, unique per item)     |
                          | tuple_json (JSON)                  |
                          | tuple_hash (str)                   |
                          | difficulty_tier (float)            |
                          | scenario_text (text)               |
                          | design_snapshot (JSON)             |
                          | docx_path (str, null)              |
                          | pdf_path (str, null)               |
                          | created_by_action (str)            |
                          | created_at (timestamptz)           |
                          +------------------------------------+
```

### Status Lifecycle
- Batch `status`: `created` -> (`designing` -> `designed` -> `rendering` -> `completed` | `partial_failed` | `failed`)
- Item `status`: `pending_design` -> `allocated` -> `rendered` | `failed`

---

## 3. Pipeline Stages

### Stage 1 (Phase 1): Course Auto-Fetch & Anonymous Batch Registration
- Backend reads `Course` (owner-checked), latest `Approved` (else latest `Draft`) `DetailedSyllabus`, and `load_saved_structure_facts_for_course(db, course)`.
- Resolves ISA max marks automatically if confirmed structure assessment contains `isa` / `ia` / `internal` marks (`marks_source = "programme_structure_isa"`, `marks_suggested = False`). If unavailable, leaves `total_marks` null or suggests a non-binding default marked `marks_suggested = True` (`"suggested"`).
- Validates `divisions` (`>= 1` rows, unique trimmed names, `student_count >= 1`, `sum <= 1000`).
- Generates anonymous sequential identifiers `"<DivisionName> – Student <k>"` (`global_index` `1..N`), stores `assignment_batches`, `assignment_divisions`, `assignment_items`, and initial `assignment_item_versions` (`version = 1`, `created_by_action = "batch_created"`).

### Stage 2 (Phase 2): Design Step (1 LLM Call per Batch)
Returns strict structured JSON validated by Pydantic before acceptance:
```json
{
  "assignment_type": "mind_map | case_study | coding_lab | mini_project | problem_set",
  "title": "Descriptive title grounded in target module(s)",
  "module_scope": "Module(s) covered",
  "target_cos": ["CO3"],
  "mode": "Individual",
  "duration": "1 week from date of issue",
  "total_marks": 15,
  "deliverables": ["Single flattened PDF or source archive ..."],
  "submission_format": ["Naming rule: <Division>_<RollNo>_Assignment.pdf", "..."],
  "requirements": [
    {
      "name": "Problem Formulation & Scope",
      "marks": 3,
      "rubric": {
        "full_marks": "Criterion-specific full credit standard",
        "partial_marks": "Criterion-specific partial credit criteria",
        "zero_marks": "What earns 0 marks for this criterion"
      }
    }
  ],
  "dimensions": [
    {
      "name": "Anchor Topic",
      "values": [
        {"value": "Bayesian Networks", "tier": 2},
        {"value": "Markov Random Fields", "tier": 2}
      ]
    }
  ]
}
```
Validation rules:
- `sum(req.marks for req in requirements) == total_marks`
- All rubric strings across requirements must be distinct and criterion-specific (rejects generic boilerplate).
- `prod(len(d.values) for d in dimensions) >= batch.total_students` (checked before finalizing design; if smaller, prompt asks faculty/LLM to expand smallest dimension(s)).

---

## 4. Deterministic Seeded Allocator (`backend/app/services/assignment_allocator.py`)

Given `N` students and `D` dimensions $d_0, \dots, d_{D-1}$ with value lists $V_j$ of cardinality $k_j = |V_j|$ (each item tagged with difficulty/effort tier $t \in \{1, 2, 3\}$ or float weight) and integer `seed`:

1. **Capacity Pre-check**:
   $$C = \prod_{j=0}^{D-1} k_j$$
   If $C < N$: raise `CapacityExceededError(requested=N, capacity=C, smallest_dimensions=[...])`, listing the smallest dimensions sorted by cardinality ascending so UI/Design knows exactly where to add candidate values.

2. **Exact Per-Dimension Balance Pool**:
   For each dimension $j$ and value index $v \in \{0,\dots,k_j-1\}$:
   Each value appears either $\lfloor N / k_j \rfloor$ or $\lceil N / k_j \rceil$ times (`max_count - min_count <= 1`), using a seeded shuffle (`random.Random(seed)`) on the extra $+1$ remainder slots so no single value is over- or under-represented globally.

3. **Zero-Duplicate Permutation Coupling**:
   Build `N` tuples by pairing shuffled pools dimension-by-dimension while enforcing global tuple uniqueness (`tuple_key not in seen`):
   - Initial greedy pass selects candidates from remaining dimension pools with maximum Hamming distance from the previous item $i-1$ and unseen composite tuple.
   - If a remaining suffix creates a tuple collision, deterministic swap repair exchanges element $j$ between row $i$ and an earlier/later candidate row $m$ where both swapped tuples remain unique — guaranteed by randomized swap repair for $N \le C$ (with small-backtrack safety fallback when $N$ approaches $C$).
   - **Neighbor-Difference Optimization Pass**: Performs seeded local 2-opt within-column swaps (accepting a swap iff *both* resulting tuples stay unique AND the sum of Hamming distances of adjacent pairs $(i-1, i)$ strictly improves, preserving exact column value multiplicities!).

4. **Single-Student Equivalent-Tier Regeneration**:
   `regenerate_student_tuple(existing_tuples, dimensions, target_idx, seed, target_tier=None)` samples candidate unused tuples outside `existing_tuples` (prioritizing minimum tier deviation $|T(x) - T_{\text{target}}|$) deterministically from `(seed, target_idx)` — guaranteeing zero collisions across all `N` students and comparable effort.

### Worked Example (`N = 160`, DAV-like synthetic dimensions `(4, 20, 6, 17)`)
- Capacity $C = 4 \times 20 \times 6 \times 17 = 8{,}160 \ge 160$.
- Expected counts per value:
  - Dim 0 ($k=4$): every value occurs **40** times ($\lfloor 160/4 \rfloor = 40$).
  - Dim 1 ($k=20$): every value occurs **8** times ($\lfloor 160/20 \rfloor = 8$).
  - Dim 2 ($k=6$): 4 values occur **27** times, 2 values occur **26** times.
  - Dim 3 ($k=17$): 7 values occur **10** times, 10 values occur **9** times.
- Uniqueness: **160 / 160** distinct tuples (`0` collisions).
- Adjacent neighbor distance: `avg_neighbor_diff >= 3.8 / 4.0`, `min_neighbor_diff >= 3` on standard seeds (consecutive students `Student k` and `Student k+1` differ on almost every dimension).
- Replayability: Identical `(dimensions, N, seed)` produces byte-for-byte identical sequence of tuples.

---

## 5. Per-Student Render, Fairness & Exports (Phase 2+)

- **Batched LLM Scenario Render**: Groups `10–15` allocated tuples per Groq call (`request_groq_completion`) with cache keyed by `SHA-256(course_id + design_hash + tuple_hash)` so retries never re-pay tokens for already-rendered tuples. Partial failures mark only affected items `failed`, saving checkpoint state to DB + `JOB_STATE_DIR` so resume finishes only missing items.
- **Fairness Validator**: Runs post-render invariants before packaging:
  - `unique_tuples == N`
  - Every dimension frequency within `floor(N/k) .. ceil(N/k)`
  - No empty scenarios, no `Faculty to enter`, no `Section B` leaks, no unverified URLs, and all rubric rows distinct.
- **Exports**:
  - **Storage Architecture Decision (Phase 4 Deterministic Render + Hash/Template Cache):**
    - Instead of blindly regenerating via LLM or holding `N` giant binary blobs permanently in DB columns, every student assignment (`AssignmentItemVersion` `v1, v2, ...`) holds its immutable `content` JSON, `tuple_json`, and `design_snapshot` in PostgreSQL.
    - DOCX rendering is **100% deterministic**: given `(batch_id, item_id, version, content_hash, TEMPLATE_VERSION)` where `TEMPLATE_VERSION = "assign_docx_v2"`, `assignment_export_service.render_student_docx_bytes(...)` produces the exact same structure on demand for **any historical version (`?version=N`) without touching the LLM**.
    - Rendered artifacts are cached on disk under `EXPORTS_DIR / "assignments" / str(batch.id) / f"v{version}_{content_hash[:12]}_{TEMPLATE_VERSION}"` (`<DivDir>/<ShortFile>.docx`, cached PDFs `<ShortStem>.pdf`, `Personalisation_Bank.xlsx`, and streamed `TempZip`), guaranteeing O(1) repeated downloads, stale-free invalidation when `content_hash` or `TEMPLATE_VERSION` changes, and zero OneDrive `MAX_PATH` (`260`-char) overflow via `<= 60`-char ZIP arcnames.
  - Per-student `.docx` files (`Division_1/Division1_Student01_Assignment.docx`, zero-padded to division width) + root `Personalisation_Bank.xlsx` (3 sheets: `Personalisation Bank`, `Batch Summary`, `Version History`, with formula-injection protection) streamed via temp-file `ZipFile`.
  - On-demand per-student PDF via serialized `render_docx_to_pdf` (single-flight Word COM lock, timeout + orphan `WINWORD.EXE` cleanup, cached by `content_hash + TEMPLATE_VERSION`).
  - Partial cohorts (`assignments_partial`) never masquerade as complete batches: full exports stay gated on `Assignments ready`; partial exports emit `"partial"` button labels and a root `MANIFEST.txt` listing excluded IDs and reasons.
  - Stored `export_validation_report` on `AssignmentBatch` (checked before any export succeeds).
