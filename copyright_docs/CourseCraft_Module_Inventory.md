# CourseCraft — Software Copyright / SOP Module Inventory

**Date:** October 2026  
**Platform:** CourseCraft: Automated Academic Courseware & Curriculum Compliance Platform  
**Total Hand-Written Modules:** 35  
**Total Source Code Files Included:** 112  
**Total Source Code Lines:** 28,031 lines  

---

## 1. Module Inventory & Line Counts

| Sr. No | Module Name | Primary Source Files | Files | Lines | Est. Pages (@48 l/p) |
|:------:|:------------|:---------------------|:-----:|:-----:|:--------------------:|
| 1 | **Backend Core Configuration & Environment Settings** | `backend/app/core/config.py` (38 lines)<br>`backend/app/core/celery_app.py` (36 lines)<br>`backend/app/core/__init__.py` (0 lines)<br>`backend/app/__init__.py` (0 lines)<br>`backend/requirements.txt` (12 lines) | 5 | 86 | 1.8 |
| 2 | **Database Engine & Session Management** | `backend/app/core/database.py` (16 lines) | 1 | 16 | 0.3 |
| 3 | **Security, Cryptography & Dependency Injection** | `backend/app/core/security.py` (32 lines)<br>`backend/app/core/dependencies.py` (46 lines) | 2 | 78 | 1.6 |
| 4 | **Database ORM Entities & Data Models** | `backend/app/models/user.py` (25 lines)<br>`backend/app/models/course.py` (32 lines)<br>`backend/app/models/aap_section.py` (24 lines)<br>`backend/app/models/section_version.py` (29 lines)<br>`backend/app/models/document_chunk.py` (41 lines)<br>`backend/app/models/generation_job.py` (22 lines)<br>`backend/app/models/question_paper.py` (59 lines)<br>`backend/app/models/activity_event.py` (17 lines)<br>`backend/app/models/__init__.py` (11 lines) | 9 | 260 | 5.4 |
| 5 | **Pydantic Schemas & Data Transfer Objects (DTOs)** | `backend/app/schemas/auth.py` (119 lines)<br>`backend/app/schemas/enums.py` (35 lines)<br>`backend/app/schemas/upload.py` (21 lines)<br>`backend/app/schemas/section.py` (87 lines)<br>`backend/app/schemas/aap_context.py` (110 lines)<br>`backend/app/schemas/analytics.py` (53 lines)<br>`backend/app/schemas/__init__.py` (0 lines) | 7 | 425 | 8.9 |
| 6 | **Authentication API Controller** | `backend/app/api/routes/auth.py` (174 lines)<br>`backend/app/api/__init__.py` (0 lines)<br>`backend/app/api/routes/__init__.py` (1 lines) | 3 | 175 | 3.6 |
| 7 | **Course Management API Controller** | `backend/app/api/routes/courses.py` (202 lines) | 1 | 202 | 4.2 |
| 8 | **Document & Syllabus Ingestion API Controller** | `backend/app/api/routes/upload.py` (154 lines) | 1 | 154 | 3.2 |
| 9 | **Document Generation API Controller** | `backend/app/api/routes/generate.py` (475 lines) | 1 | 475 | 9.9 |
| 10 | **Section Review & Editing API Controller** | `backend/app/api/routes/sections.py` (335 lines) | 1 | 335 | 7.0 |
| 11 | **Question Paper API Controller** | `backend/app/api/routes/question_paper.py` (1990 lines) | 1 | 1990 | 41.5 |
| 12 | **Curriculum Analytics API Controller** | `backend/app/api/routes/analytics.py` (24 lines) | 1 | 24 | 0.5 |
| 13 | **PDF Document Extraction & OCR Service** | `backend/app/services/pdf_extraction_service.py` (143 lines) | 1 | 143 | 3.0 |
| 14 | **Syllabus Parsing & Document Pre-fill Service** | `backend/app/services/document_prefill_service.py` (646 lines)<br>`backend/app/services/document_schemas.py` (89 lines) | 2 | 735 | 15.3 |
| 15 | **Grounded Course Data & Strict Hallucination Guard Service** | `backend/app/services/grounded_course_service.py` (285 lines)<br>`backend/app/services/grounding_verifier.py` (171 lines) | 2 | 456 | 9.5 |
| 16 | **Base Document Generator Framework** | `backend/app/services/generators/base_generator.py` (368 lines) | 1 | 368 | 7.7 |
| 17 | **Academic Activity Plan (AAP) Generator Service** | `backend/app/services/generators/aap_generator.py` (678 lines) | 1 | 678 | 14.1 |
| 18 | **Course Handbook Generator Service** | `backend/app/services/generators/handbook_generator.py` (601 lines) | 1 | 601 | 12.5 |
| 19 | **Detailed Syllabus Generator Service** | `backend/app/services/generators/detailed_syllabus_generator.py` (293 lines) | 1 | 293 | 6.1 |
| 20 | **Course Audit Compliance Report Generator Service** | `backend/app/services/generators/audit_generator.py` (444 lines) | 1 | 444 | 9.2 |
| 21 | **Document Template Assembly & DOCX Engine** | `backend/app/services/assembly_service.py` (359 lines)<br>`backend/app/services/document_validation_service.py` (174 lines)<br>`backend/app/services/docx_validation_service.py` (95 lines) | 3 | 628 | 13.1 |
| 22 | **Document Export & Package Delivery Service** | `backend/app/services/export_service.py` (543 lines) | 1 | 543 | 11.3 |
| 23 | **Question Paper Generation Service** | `backend/app/services/generators/question_paper_generator.py` (170 lines)<br>`backend/app/services/question_paper_service.py` (1608 lines)<br>`backend/app/services/question_paper_naming.py` (139 lines) | 3 | 1917 | 39.9 |
| 24 | **Question Types & Taxonomy Evaluation Engine** | `backend/app/services/question_types_service.py` (200 lines) | 1 | 200 | 4.2 |
| 25 | **Document Generation Jobs & Background Tasks** | `backend/app/services/document_job_service.py` (209 lines)<br>`backend/app/services/question_paper_job_service.py` (376 lines)<br>`backend/app/services/question_generation_job_service.py` (261 lines)<br>`backend/app/tasks/generation_tasks.py` (88 lines)<br>`backend/app/tasks/__init__.py` (0 lines) | 5 | 934 | 19.5 |
| 26 | **Section Versioning & Cascade Propagation Service** | `backend/app/services/section_service.py` (239 lines)<br>`backend/app/services/cascade_service.py` (69 lines) | 2 | 308 | 6.4 |
| 27 | **Reference Material, Search & RAG Services** | `backend/app/services/reference_material_service.py` (990 lines)<br>`backend/app/services/rag_service.py` (103 lines)<br>`backend/app/services/analytics_service.py` (252 lines)<br>`backend/app/services/__init__.py` (0 lines) | 4 | 1345 | 28.0 |
| 28 | **Multi-Agent LLM Orchestration Engine** | `backend/app/agents/base.py` (288 lines)<br>`backend/app/agents/parser_agents.py` (77 lines)<br>`backend/app/agents/generation_agents.py` (262 lines)<br>`backend/app/agents/compliance_agent.py` (65 lines)<br>`backend/app/agents/assembly_agent.py` (80 lines)<br>`backend/app/agents/search_agents.py` (140 lines)<br>`backend/app/agents/__init__.py` (0 lines)<br>`backend/app/services/orchestrator.py` (251 lines) | 8 | 1163 | 24.2 |
| 29 | **Backend Application Entrypoint** | `backend/main.py` (87 lines) | 1 | 87 | 1.8 |
| 30 | **Frontend Application Shell, Routing & Styling** | `frontend/src/main.tsx` (7 lines)<br>`frontend/src/app/App.tsx` (14 lines)<br>`frontend/src/app/routes.tsx` (67 lines)<br>`frontend/src/styles/theme.css` (356 lines)<br>`frontend/src/styles/tailwind.css` (4 lines)<br>`frontend/src/styles/index.css` (3 lines)<br>`frontend/src/styles/fonts.css` (1 lines)<br>`frontend/src/styles/globals.css` (0 lines)<br>`frontend/src/vite-env.d.ts` (1 lines)<br>`frontend/package.json` (91 lines)<br>`frontend/vite.config.ts` (36 lines)<br>`frontend/tsconfig.json` (25 lines) | 12 | 605 | 12.6 |
| 31 | **Frontend API Client & State Contexts** | `frontend/src/app/lib/api.ts` (1009 lines)<br>`frontend/src/app/context/AuthContext.tsx` (53 lines)<br>`frontend/src/app/context/ThemeContext.tsx` (305 lines)<br>`frontend/src/app/contexts/ThemeContext.tsx` (3 lines) | 4 | 1370 | 28.5 |
| 32 | **CourseCraft Core Academic UI Components** | `frontend/src/app/components/Header.tsx` (443 lines)<br>`frontend/src/app/components/Sidebar.tsx` (180 lines)<br>`frontend/src/app/components/Layout.tsx` (25 lines)<br>`frontend/src/app/components/PipelineStepper.tsx` (140 lines)<br>`frontend/src/app/components/SectionEditor.tsx` (652 lines)<br>`frontend/src/app/components/ErrorBoundary.tsx` (140 lines)<br>`frontend/src/app/components/ThemeComponents.tsx` (163 lines)<br>`frontend/src/app/components/figma/ImageWithFallback.tsx` (27 lines) | 8 | 1770 | 36.9 |
| 33 | **Course Lifecycle & Ingestion Screens** | `frontend/src/app/screens/DashboardScreen.tsx` (303 lines)<br>`frontend/src/app/screens/CourseDetailScreen.tsx` (292 lines)<br>`frontend/src/app/screens/UploadScreen.tsx` (604 lines)<br>`frontend/src/app/screens/HomeScreen.tsx` (681 lines) | 4 | 1880 | 39.2 |
| 34 | **Document Generation, Review & Evaluator Screens** | `frontend/src/app/screens/ProcessingScreen.tsx` (200 lines)<br>`frontend/src/app/screens/ReviewScreen.tsx` (406 lines)<br>`frontend/src/app/screens/EvaluatorScreen.tsx` (338 lines)<br>`frontend/src/app/screens/AssemblyScreen.tsx` (224 lines)<br>`frontend/src/app/screens/QuickEditScreen.tsx` (288 lines)<br>`frontend/src/app/screens/OutputScreen.tsx` (505 lines) | 6 | 1961 | 40.9 |
| 35 | **Question Paper Studio & Academic Workspace Screens** | `frontend/src/app/screens/QuestionPaperScreen.tsx` (3178 lines)<br>`frontend/src/app/screens/AnalyticsScreen.tsx` (411 lines)<br>`frontend/src/app/screens/LiveClassScreen.tsx` (324 lines)<br>`frontend/src/app/screens/AgentsScreen.tsx` (276 lines)<br>`frontend/src/app/screens/SettingsScreen.tsx` (638 lines)<br>`frontend/src/app/screens/LoginScreen.tsx` (226 lines)<br>`frontend/src/app/screens/SignupScreen.tsx` (329 lines) | 7 | 5382 | 112.1 |
| **Total** | **All 35 Modules** | **112 Hand-Written Files** | **112** | **28,031** | **584.0** |

## 2. Excluded Directories and Assets

In compliance with the copyright document specifications and agreed scoping, the following items were excluded from the source code listings:

1. **Third-Party Frontend UI Primitives (`frontend/src/app/components/ui/`):** 48 files, 5,110 lines. Excluded because they are standard open-source UI component boilerplates (Radix UI / shadcn/ui primitives such as buttons, dialogs, accordions, and dropdowns) rather than original CourseCraft domain code.
2. **Imported Vector Graphics & Illustrations (`frontend/src/imports/`):** 7 files, 957 lines. Excluded because they represent Figma-exported SVG path data and graphical art illustrations rather than executable software logic.
3. **Automated Test Suite (`backend/tests/`):** 14 files, 3,898 lines. Excluded per user selection to keep document size bounded, as tests verify functionality but are not part of production runtime software.
4. **Virtual Environments & Node Dependencies (`.venv/`, `node_modules/`):** Excluded external third-party binary libraries, interpreters, and npm vendor packages.
5. **Build Outputs & Caches (`dist/`, `build/`, `__pycache__/`):** Excluded compiled assets and bytecode caches.
6. **Storage & User Uploads (`storage/`, `storage/uploads/`, `storage/ocr_cache/`, `*.db`):** Excluded runtime user session data, SQLite databases, cached OCR files, and uploaded test documents.
7. **Document Templates (`backend/app/templates/*.docx`):** Excluded blank institutional Word templates, as they are document templates rather than source code.
8. **Configuration Locks & Secrets (`.env`, `package-lock.json`, `.git/`):** Excluded environment secrets, version control histories, and lock files.

## 3. Secrets Redacted

| File Path | Secret Type | Original Snippet (Masked) | Redacted Replacement |
|:----------|:------------|:--------------------------|:---------------------|
| `backend/app/core/config.py` | Local JWT Development Secret | `JWT_SECRET: str = "change-this-loca...` | `JWT_SECRET: str = "<REDACTED>"` |


## 4. Cross-Check Table

Verification that every file in the module inventory table appears in the source code listing, and every included source file is documented in the inventory table:

| File Path | Documented in Module Table | Present in Source Listing Section | Verified Identical |
|:----------|:--------------------------:|:----------------------------------:|:------------------:|
| `backend/app/core/config.py` | Yes | Yes | Yes |
| `backend/app/core/celery_app.py` | Yes | Yes | Yes |
| `backend/app/core/__init__.py` | Yes | Yes | Yes |
| `backend/app/__init__.py` | Yes | Yes | Yes |
| `backend/requirements.txt` | Yes | Yes | Yes |
| `backend/app/core/database.py` | Yes | Yes | Yes |
| `backend/app/core/security.py` | Yes | Yes | Yes |
| `backend/app/core/dependencies.py` | Yes | Yes | Yes |
| `backend/app/models/user.py` | Yes | Yes | Yes |
| `backend/app/models/course.py` | Yes | Yes | Yes |
| `backend/app/models/aap_section.py` | Yes | Yes | Yes |
| `backend/app/models/section_version.py` | Yes | Yes | Yes |
| `backend/app/models/document_chunk.py` | Yes | Yes | Yes |
| `backend/app/models/generation_job.py` | Yes | Yes | Yes |
| `backend/app/models/question_paper.py` | Yes | Yes | Yes |
| `backend/app/models/activity_event.py` | Yes | Yes | Yes |
| `backend/app/models/__init__.py` | Yes | Yes | Yes |
| `backend/app/schemas/auth.py` | Yes | Yes | Yes |
| `backend/app/schemas/enums.py` | Yes | Yes | Yes |
| `backend/app/schemas/upload.py` | Yes | Yes | Yes |
| `backend/app/schemas/section.py` | Yes | Yes | Yes |
| `backend/app/schemas/aap_context.py` | Yes | Yes | Yes |
| `backend/app/schemas/analytics.py` | Yes | Yes | Yes |
| `backend/app/schemas/__init__.py` | Yes | Yes | Yes |
| `backend/app/api/routes/auth.py` | Yes | Yes | Yes |
| `backend/app/api/__init__.py` | Yes | Yes | Yes |
| `backend/app/api/routes/__init__.py` | Yes | Yes | Yes |
| `backend/app/api/routes/courses.py` | Yes | Yes | Yes |
| `backend/app/api/routes/upload.py` | Yes | Yes | Yes |
| `backend/app/api/routes/generate.py` | Yes | Yes | Yes |
| `backend/app/api/routes/sections.py` | Yes | Yes | Yes |
| `backend/app/api/routes/question_paper.py` | Yes | Yes | Yes |
| `backend/app/api/routes/analytics.py` | Yes | Yes | Yes |
| `backend/app/services/pdf_extraction_service.py` | Yes | Yes | Yes |
| `backend/app/services/document_prefill_service.py` | Yes | Yes | Yes |
| `backend/app/services/document_schemas.py` | Yes | Yes | Yes |
| `backend/app/services/grounded_course_service.py` | Yes | Yes | Yes |
| `backend/app/services/grounding_verifier.py` | Yes | Yes | Yes |
| `backend/app/services/generators/base_generator.py` | Yes | Yes | Yes |
| `backend/app/services/generators/aap_generator.py` | Yes | Yes | Yes |
| `backend/app/services/generators/handbook_generator.py` | Yes | Yes | Yes |
| `backend/app/services/generators/detailed_syllabus_generator.py` | Yes | Yes | Yes |
| `backend/app/services/generators/audit_generator.py` | Yes | Yes | Yes |
| `backend/app/services/assembly_service.py` | Yes | Yes | Yes |
| `backend/app/services/document_validation_service.py` | Yes | Yes | Yes |
| `backend/app/services/docx_validation_service.py` | Yes | Yes | Yes |
| `backend/app/services/export_service.py` | Yes | Yes | Yes |
| `backend/app/services/generators/question_paper_generator.py` | Yes | Yes | Yes |
| `backend/app/services/question_paper_service.py` | Yes | Yes | Yes |
| `backend/app/services/question_paper_naming.py` | Yes | Yes | Yes |
| `backend/app/services/question_types_service.py` | Yes | Yes | Yes |
| `backend/app/services/document_job_service.py` | Yes | Yes | Yes |
| `backend/app/services/question_paper_job_service.py` | Yes | Yes | Yes |
| `backend/app/services/question_generation_job_service.py` | Yes | Yes | Yes |
| `backend/app/tasks/generation_tasks.py` | Yes | Yes | Yes |
| `backend/app/tasks/__init__.py` | Yes | Yes | Yes |
| `backend/app/services/section_service.py` | Yes | Yes | Yes |
| `backend/app/services/cascade_service.py` | Yes | Yes | Yes |
| `backend/app/services/reference_material_service.py` | Yes | Yes | Yes |
| `backend/app/services/rag_service.py` | Yes | Yes | Yes |
| `backend/app/services/analytics_service.py` | Yes | Yes | Yes |
| `backend/app/services/__init__.py` | Yes | Yes | Yes |
| `backend/app/agents/base.py` | Yes | Yes | Yes |
| `backend/app/agents/parser_agents.py` | Yes | Yes | Yes |
| `backend/app/agents/generation_agents.py` | Yes | Yes | Yes |
| `backend/app/agents/compliance_agent.py` | Yes | Yes | Yes |
| `backend/app/agents/assembly_agent.py` | Yes | Yes | Yes |
| `backend/app/agents/search_agents.py` | Yes | Yes | Yes |
| `backend/app/agents/__init__.py` | Yes | Yes | Yes |
| `backend/app/services/orchestrator.py` | Yes | Yes | Yes |
| `backend/main.py` | Yes | Yes | Yes |
| `frontend/src/main.tsx` | Yes | Yes | Yes |
| `frontend/src/app/App.tsx` | Yes | Yes | Yes |
| `frontend/src/app/routes.tsx` | Yes | Yes | Yes |
| `frontend/src/styles/theme.css` | Yes | Yes | Yes |
| `frontend/src/styles/tailwind.css` | Yes | Yes | Yes |
| `frontend/src/styles/index.css` | Yes | Yes | Yes |
| `frontend/src/styles/fonts.css` | Yes | Yes | Yes |
| `frontend/src/styles/globals.css` | Yes | Yes | Yes |
| `frontend/src/vite-env.d.ts` | Yes | Yes | Yes |
| `frontend/package.json` | Yes | Yes | Yes |
| `frontend/vite.config.ts` | Yes | Yes | Yes |
| `frontend/tsconfig.json` | Yes | Yes | Yes |
| `frontend/src/app/lib/api.ts` | Yes | Yes | Yes |
| `frontend/src/app/context/AuthContext.tsx` | Yes | Yes | Yes |
| `frontend/src/app/context/ThemeContext.tsx` | Yes | Yes | Yes |
| `frontend/src/app/contexts/ThemeContext.tsx` | Yes | Yes | Yes |
| `frontend/src/app/components/Header.tsx` | Yes | Yes | Yes |
| `frontend/src/app/components/Sidebar.tsx` | Yes | Yes | Yes |
| `frontend/src/app/components/Layout.tsx` | Yes | Yes | Yes |
| `frontend/src/app/components/PipelineStepper.tsx` | Yes | Yes | Yes |
| `frontend/src/app/components/SectionEditor.tsx` | Yes | Yes | Yes |
| `frontend/src/app/components/ErrorBoundary.tsx` | Yes | Yes | Yes |
| `frontend/src/app/components/ThemeComponents.tsx` | Yes | Yes | Yes |
| `frontend/src/app/components/figma/ImageWithFallback.tsx` | Yes | Yes | Yes |
| `frontend/src/app/screens/DashboardScreen.tsx` | Yes | Yes | Yes |
| `frontend/src/app/screens/CourseDetailScreen.tsx` | Yes | Yes | Yes |
| `frontend/src/app/screens/UploadScreen.tsx` | Yes | Yes | Yes |
| `frontend/src/app/screens/HomeScreen.tsx` | Yes | Yes | Yes |
| `frontend/src/app/screens/ProcessingScreen.tsx` | Yes | Yes | Yes |
| `frontend/src/app/screens/ReviewScreen.tsx` | Yes | Yes | Yes |
| `frontend/src/app/screens/EvaluatorScreen.tsx` | Yes | Yes | Yes |
| `frontend/src/app/screens/AssemblyScreen.tsx` | Yes | Yes | Yes |
| `frontend/src/app/screens/QuickEditScreen.tsx` | Yes | Yes | Yes |
| `frontend/src/app/screens/OutputScreen.tsx` | Yes | Yes | Yes |
| `frontend/src/app/screens/QuestionPaperScreen.tsx` | Yes | Yes | Yes |
| `frontend/src/app/screens/AnalyticsScreen.tsx` | Yes | Yes | Yes |
| `frontend/src/app/screens/LiveClassScreen.tsx` | Yes | Yes | Yes |
| `frontend/src/app/screens/AgentsScreen.tsx` | Yes | Yes | Yes |
| `frontend/src/app/screens/SettingsScreen.tsx` | Yes | Yes | Yes |
| `frontend/src/app/screens/LoginScreen.tsx` | Yes | Yes | Yes |
| `frontend/src/app/screens/SignupScreen.tsx` | Yes | Yes | Yes |


## 5. Items Requiring Confirmation

1. **Framework & Engine Versions:** Backend verified as Python 3.10+, FastAPI 0.115, SQLAlchemy 2.0, PostgreSQL / Supabase, PyMuPDF 1.24, RapidOCR ONNX Runtime, and Groq SDK (`openai/gpt-oss-20b`). Frontend verified as React 18, React Router 7, Vite 6, TypeScript, and Tailwind CSS 4.
2. **Redactions Applied:** Local development placeholder secret in `backend/app/core/config.py` was replaced with `<REDACTED>` in the copyright document.
3. **Scope Confirmation:** Non-original UI primitives (`frontend/src/app/components/ui/`), Figma vector assets (`frontend/src/imports/`), and automated test suites (`backend/tests/`) were excluded per explicit user approval to maintain optimal readability while preserving 100% of the hand-written academic courseware and document generation logic.
