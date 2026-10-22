# CourseCraft: Codebase Audit Report

**Date**: 2026-10-22  
**Commit Checkpoint**: Baseline committed (`checkpoint before phase work`)  
**Scope**: 4 Core Functional Areas across Backend and Frontend

---

## 1. Area (a): Question Paper Feature

### File Paths
- **Backend**:
  - `backend/app/models/question_paper.py` (SQLAlchemy models: `QuestionPaper`, `ReferenceMaterial`)
  - `backend/app/api/routes/question_paper.py` (FastAPI routes for upload, settings, generation, export)
  - `backend/app/services/question_paper_service.py` (Prompt generation, validation, audit feeder)
  - `backend/app/services/reference_material_service.py` (PDF/PPTX parsing and chunking)
  - `backend/app/services/generators/question_paper_generator.py` (Docx template fill)
- **Frontend**:
  - `frontend/src/app/screens/QuestionPaperScreen.tsx` (UI tab interface: materials, settings, questions)
  - `frontend/src/app/lib/api.ts` (`questionPaperApi` client functions)

### What is Real
- **Material Ingestion**: Real extraction from PDF (PyMuPDF) and PPTX (`python-pptx` with speaker notes) storing chunks in PostgreSQL (`ReferenceMaterial.chunks`).
- **Keyword Retrieval**: Real lexical search (`search_chunks`) with query word counts and module match boosts.
- **LLM Question Generation**: Real Groq integration (`generate_single_question_prompt`) generating scenario-based questions with model answers and marking rubrics.
- **Audit Linking**: Real feed calculation (`prepare_audit_feed_from_paper`) computing Part A1 (module weights), Part A2 (Bloom weights), and Part C (CO coverage).

### What is Dummy / Hardcoded
- **Fixed 2-Question Renderer**: In `question_paper_generator.py`, the renderer is hardcoded to fill only Question 1 (rows 0–3) and Question 2 (rows 5–7). It cannot render arbitrary question counts ($N=3, 4, 5, \dots$).
- **Default Frontend Blueprint**: `QuestionPaperScreen.tsx` defaults to a hardcoded 20-mark, 2-question structure (`Q1: 2 of 3 @ 5m`, `Q2: 1 of 2 @ 10m`).
- **CO Statement Association**: The bottom CO mapping table in the template is populated with generic placeholders rather than statements pulled directly from course outcomes.

### What is Missing
- Dynamic N-question table row cloner that clones Question headers, sub-question rows, and spacers dynamically.
- Interactive question management in UI: reorder questions, delete sub-questions, and live running total validation preventing submission if attempted marks $\neq$ total marks.
- Support for customizable choice rules ("Solve any N of M", compulsory, mixed sub-question marks).

---

## 2. Area (b): AAP / Handbook / Detailed Syllabus / Audit Generators & Data Sources

### File Paths
- **Backend Generators**:
  - `backend/app/services/generators/aap_generator.py`
  - `backend/app/services/generators/handbook_generator.py`
  - `backend/app/services/generators/detailed_syllabus_generator.py`
  - `backend/app/services/generators/audit_generator.py`
  - `backend/app/services/generators/base_generator.py`
  - `backend/app/services/export_service.py`
- **Reference Templates**:
  - `templates/AAP template.docx` (89 tables)
  - `templates/hand book.docx` (11 tables)
  - `templates/detailed syllabus.docx` (9 tables)
  - `templates/audit.docx` (8 tables)
  - `templates/question paper format.docx` (3 tables)

### What is Real
- **In-Place OOXML Run Cloning**: `base_generator.py` implements deep row cloning (`copy.deepcopy(source_tr)`) and run-level text injection (`set_cell_text`) that preserves font styles, table borders, cell shading (`w:shd`), and cell margins.
- **Data Insertion Logic**: Title blocks, CO-PO matrices, module names, textbook citations, and audit calculations map context variables into target template cells.
- **Skeleton Fidelity**: Validated to pass 100% table and column structure matches in `scripts/diff_skeletons.py`.

### What is Dummy / Hardcoded
- **Fallback String Leaks**: In `aap_generator.py`, `handbook_generator.py`, and `detailed_syllabus_generator.py`, missing fields default to strings like `"IT41T"`, `"Text, Web & Social Media Analytics"`, `"Information Technology"`, `"2026-27"`, and `"Pearson / McGraw Hill"`.
- **Untouched Template Sections**: In `handbook_generator.py`, only Tables 1, 2, and 4 are populated. The remaining handbook sections (71-row TOC, module lecture plans, lab tasks, student self-study guidelines) retain the original template's sample content.
- **Fixed Row Index Assumptions**: `aap_generator.py` assumes fixed module row indices (`[2, 7, 12, 17, 22, 27]` in Table 24) rather than dynamically inserting and removing module rows according to actual syllabus structure.

### What is Missing
- Complete data pipeline connecting parsed syllabus and marking scheme uploads directly into the generators without hardcoded fallback constants.
- Dynamic row addition and deletion for variable-length sections (modules, weekly plans, lab practicals, assignments).
- Leak test script ensuring zero residual strings from reference template samples ("Text, Web", "IT41T", "Santosh", "Neha Kudu", "ICON 2026").
- Missing data report identifying missing user-entered fields (faculty signatures, past results, room numbers).

---

## 3. Area (c): Settings > Change Password & Authentication System

### File Paths
- **Backend**:
  - `backend/app/models/user.py` (`User` SQLAlchemy model)
  - `backend/app/api/routes/auth.py` (`register`, `login`, `get_me`, `update_profile`, `change_password`)
  - `backend/app/schemas/auth.py` (`PasswordChangeRequest`, `UserResponse`, etc.)
  - `backend/app/core/security.py` (Bcrypt password hashing & JWT token generation)
  - `backend/app/core/dependencies.py` (`get_current_user`)
- **Frontend**:
  - `frontend/src/app/screens/SettingsScreen.tsx`
  - `frontend/src/app/context/AuthContext.tsx`
  - `frontend/src/app/lib/api.ts` (`authApi`)

### What is Real
- **Password Hashing**: Real passlib bcrypt hashing (`hash_password`, `verify_password`) in `backend/app/core/security.py`.
- **Database User Record**: Real PostgreSQL `users` table with email uniqueness and hashed password storage.
- **Backend Change Password Endpoint**: `PUT /api/auth/profile/password` exists in `auth.py` and validates the current password hash and updates `user.hashed_password`.

### What is Dummy / Hardcoded
- **Frontend Settings Form**: In `SettingsScreen.tsx` (`handleSave`), the form checks `if (form.newPw && form.newPw !== form.confirmPw)` and shows `toast.success("Settings saved")` without calling the backend API!
- **Default Profile State**: Form defaults to hardcoded strings (`INFT-FAC-2018-031`, `Division A`, `Prof. R. Mehta`).

### What is Missing
- Dedicated `POST /api/auth/change-password` endpoint matching specification requirements.
- Session invalidation mechanism: `User` model lacks a `token_version` or `session_version` integer column. Changing a password currently leaves existing JWT tokens valid until expiration.
- Rate limiting for repeated failed password change attempts.
- Password strength validation in frontend with field-level error messages.
- Success modal popup ("Password changed successfully. Please log in again...") clearing client tokens and redirecting to `/login`.

---

## 4. Area (d): Analytics Page & Widget System

### File Paths
- **Frontend**:
  - `frontend/src/app/screens/AnalyticsScreen.tsx`
- **Backend**:
  - **No backend analytics file exists** (missing `backend/app/api/routes/analytics.py` or service).

### What is Real
- UI layout and chart primitives using Recharts (`BarChart`, `ResponsiveContainer`).
- Theme integration with `useTheme()`.

### What is Dummy / Hardcoded
- **All KPI Cards**: Hardcoded strings ("6 Total AAPs", "94% NBA Pass Rate", "88% Avg CO Coverage", "91/100 Quality Score", "6 Courses").
- **All Charts**: Hardcoded static arrays:
  - `CO_DATA` (`CO1: 95%`, `CO2: 88%`, etc.)
  - `BLOOM_DATA` (`L1: 12`, `L2: 18`, `L3: 22`, etc.)
- **Time Saved Formula**: Hardcoded constant subtraction (`TRADITIONAL (40) - PPN_HOURS (8) = 32 hours`).
- **Recommendations**: Hardcoded mock cards ("Add IEEE citations to Module 3").

### What is Missing
- Activity tracking event model (`ActivityLog` or `UserEvent` table) logging uploads, generations, downloads, question paper creations, and logins.
- Backend analytics route (`GET /api/analytics/dashboard`) computing:
  - Total courses created,
  - Total documents generated by type (AAP, Handbook, Syllabus, Audit, Question Paper),
  - Actual CO coverage and Bloom distribution aggregated from the user's real courses,
  - Generation success and failure counts,
  - Recent activity feed.
- Frontend data fetching with loading, error, and empty states ("No documents generated yet").
