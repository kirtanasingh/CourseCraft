# CourseCraft: Software Module Inventory & Verification Catalog

This document provides a concise, verifiable inventory of all software modules, component files, line counts, and functional descriptions for the **CourseCraft** software copyright documentation.

---

## Module 1: User Authentication & Session Security Module

**Description**: Implements end-to-end user registration, credential authentication using OAuth2 password bearer flow with bcrypt password hashing, and JSON Web Token (JWT) issuance (HS256 algorithm with 7-day expiration). Enforces role and profile management, and provides a database-backed token_version session revocation mechanism that immediately invalidates all active sessions across devices upon password modification.

| Sr. No. | Relative File Path | Language / Type | Line Count (LOC) | Primary Functional Role |
|:---:|:---|:---:|:---:|:---|
| 1 | `backend/app/api/routes/auth.py` | Python | 174 | Component source for auth.py |
| 2 | `backend/app/core/security.py` | Python | 32 | Component source for security.py |
| 3 | `backend/app/core/dependencies.py` | Python | 46 | Component source for dependencies.py |
| 4 | `backend/app/schemas/auth.py` | Python | 119 | Component source for auth.py |
| 5 | `backend/app/models/user.py` | Python | 25 | Component source for user.py |
| 6 | `frontend/src/app/screens/LoginScreen.tsx` | TypeScript (React) | 318 | Component source for LoginScreen.tsx |
| 7 | `frontend/src/app/screens/SignupScreen.tsx` | TypeScript (React) | 383 | Component source for SignupScreen.tsx |
| 8 | `frontend/src/app/context/AuthContext.tsx` | TypeScript (React) | 53 | Component source for AuthContext.tsx |

**Subtotal**: 8 files | **1,150 Lines of Code**

---

## Module 2: Application Shell, Routing & Dashboard Navigation Module

**Description**: Provides the top-level React 18 single-page application framework, Vite build pipeline, and client-side routing. Features protected route guards, responsive layout scaffolding (Header, Sidebar, Navigation), theme context switching (light/dark modes), and centralized HTTP API client wrappers.

| Sr. No. | Relative File Path | Language / Type | Line Count (LOC) | Primary Functional Role |
|:---:|:---|:---:|:---:|:---|
| 1 | `frontend/src/main.tsx` | TypeScript (React) | 7 | Component source for main.tsx |
| 2 | `frontend/src/app/App.tsx` | TypeScript (React) | 14 | Component source for App.tsx |
| 3 | `frontend/src/app/routes.tsx` | TypeScript (React) | 49 | Component source for routes.tsx |
| 4 | `frontend/src/app/screens/DashboardScreen.tsx` | TypeScript (React) | 311 | Component source for DashboardScreen.tsx |
| 5 | `frontend/src/app/screens/HomeScreen.tsx` | TypeScript (React) | 684 | Component source for HomeScreen.tsx |
| 6 | `frontend/src/app/screens/CourseDetailScreen.tsx` | TypeScript (React) | 331 | Component source for CourseDetailScreen.tsx |
| 7 | `frontend/src/app/context/ThemeContext.tsx` | TypeScript (React) | 97 | Component source for ThemeContext.tsx |
| 8 | `frontend/src/app/components/Header.tsx` | TypeScript (React) | 402 | Component source for Header.tsx |
| 9 | `frontend/src/app/components/Layout.tsx` | TypeScript (React) | 25 | Component source for Layout.tsx |
| 10 | `frontend/src/app/components/Sidebar.tsx` | TypeScript (React) | 167 | Component source for Sidebar.tsx |
| 11 | `frontend/src/app/lib/api.ts` | TypeScript | 650 | Component source for api.ts |

**Subtotal**: 11 files | **2,737 Lines of Code**

---

## Module 3: Syllabus Ingestion & Multi-Format Parsing Module

**Description**: Handles multipart ingestion of course syllabus and evaluation scheme documents in PDF and DOCX formats. Utilizes PyMuPDF (fitz) for high-speed vector text and bounding-box extraction, incorporates pytesseract OCR fallback for scanned materials, executes deterministic regex structuring for modular units and contact hours, and provides an interactive human-in-the-loop review and correction interface.

| Sr. No. | Relative File Path | Language / Type | Line Count (LOC) | Primary Functional Role |
|:---:|:---|:---:|:---:|:---|
| 1 | `backend/app/api/routes/upload.py` | Python | 154 | Component source for upload.py |
| 2 | `backend/app/schemas/upload.py` | Python | 21 | Component source for upload.py |
| 3 | `backend/app/services/pdf_extraction_service.py` | Python | 143 | Component source for pdf_extraction_service.py |
| 4 | `backend/app/services/grounded_course_service.py` | Python | 285 | Component source for grounded_course_service.py |
| 5 | `frontend/src/app/screens/UploadScreen.tsx` | TypeScript (React) | 622 | Component source for UploadScreen.tsx |
| 6 | `frontend/src/app/screens/ReviewScreen.tsx` | TypeScript (React) | 291 | Component source for ReviewScreen.tsx |
| 7 | `frontend/src/app/screens/QuickEditScreen.tsx` | TypeScript (React) | 288 | Component source for QuickEditScreen.tsx |

**Subtotal**: 7 files | **1,804 Lines of Code**

---

## Module 4: Canonical Course Data Model & Persistence Module

**Description**: Maintains the validated canonical course model serving as the single source of truth across all downstream generation pipelines. Manages relational entities in PostgreSQL and SQLite, stores serialized context_snapshot JSON representations, provides section-level CRUD endpoints, and enforces cascading deletion across dependent tables.

| Sr. No. | Relative File Path | Language / Type | Line Count (LOC) | Primary Functional Role |
|:---:|:---|:---:|:---:|:---|
| 1 | `backend/app/core/database.py` | Python | 16 | Component source for database.py |
| 2 | `backend/app/models/course.py` | Python | 32 | Component source for course.py |
| 3 | `backend/app/schemas/enums.py` | Python | 35 | Component source for enums.py |
| 4 | `backend/app/schemas/aap_context.py` | Python | 110 | Component source for aap_context.py |
| 5 | `backend/app/schemas/section.py` | Python | 44 | Component source for section.py |
| 6 | `backend/app/api/routes/courses.py` | Python | 202 | Component source for courses.py |
| 7 | `backend/app/api/routes/sections.py` | Python | 169 | Component source for sections.py |
| 8 | `backend/app/services/section_service.py` | Python | 168 | Component source for section_service.py |
| 9 | `backend/app/services/cascade_service.py` | Python | 69 | Component source for cascade_service.py |
| 10 | `frontend/src/app/components/SectionEditor.tsx` | TypeScript (React) | 413 | Component source for SectionEditor.tsx |

**Subtotal**: 10 files | **1,258 Lines of Code**

---

## Module 5: Multi-Agent AI Curriculum Orchestration Module

**Description**: Orchestrates a 17-agent AI workflow organized across 8 structured stages. Leverages Python ThreadPoolExecutor for concurrent I/O-bound tasks, interfaces with Groq Llama 3 via a TokenBucket rate limiter, generates Course Objectives, Course Outcomes, CO-PO/PSO correlation matrices, lesson plans, and NBA compliance annexures with client-side JSON repair.

| Sr. No. | Relative File Path | Language / Type | Line Count (LOC) | Primary Functional Role |
|:---:|:---|:---:|:---:|:---|
| 1 | `backend/app/services/orchestrator.py` | Python | 251 | Component source for orchestrator.py |
| 2 | `backend/app/agents/base.py` | Python | 287 | Component source for base.py |
| 3 | `backend/app/agents/parser_agents.py` | Python | 77 | Component source for parser_agents.py |
| 4 | `backend/app/agents/generation_agents.py` | Python | 262 | Component source for generation_agents.py |
| 5 | `backend/app/agents/search_agents.py` | Python | 140 | Component source for search_agents.py |
| 6 | `backend/app/agents/compliance_agent.py` | Python | 65 | Component source for compliance_agent.py |
| 7 | `backend/app/agents/assembly_agent.py` | Python | 80 | Component source for assembly_agent.py |
| 8 | `backend/app/services/assembly_service.py` | Python | 46 | Component source for assembly_service.py |
| 9 | `backend/app/models/generation_job.py` | Python | 22 | Component source for generation_job.py |
| 10 | `backend/app/models/aap_section.py` | Python | 23 | Component source for aap_section.py |
| 11 | `backend/app/models/section_version.py` | Python | 29 | Component source for section_version.py |
| 12 | `frontend/src/app/screens/ProcessingScreen.tsx` | TypeScript (React) | 206 | Component source for ProcessingScreen.tsx |
| 13 | `frontend/src/app/screens/AssemblyScreen.tsx` | TypeScript (React) | 240 | Component source for AssemblyScreen.tsx |
| 14 | `frontend/src/app/components/PipelineStepper.tsx` | TypeScript (React) | 154 | Component source for PipelineStepper.tsx |

**Subtotal**: 14 files | **1,882 Lines of Code**

---

## Module 6: Single-Source Grounding & Anti-Hallucination Verification Module

**Description**: Enforces strict curriculum provenance tracking and an allowed-content policy that restricts textbook citations to uploaded source documents. Enforces the 'NA' policy for unprovided research and industry items, scrubs legacy template residual terms, and exposes automated grounding verification reports.

| Sr. No. | Relative File Path | Language / Type | Line Count (LOC) | Primary Functional Role |
|:---:|:---|:---:|:---:|:---|
| 1 | `backend/app/services/grounding_verifier.py` | Python | 171 | Component source for grounding_verifier.py |

**Subtotal**: 1 files | **171 Lines of Code**

---

## Module 7: OpenXML Template-Based Document Generation Engine

**Description**: Performs in-place OpenXML manipulation on official VIT document templates (AAP_template.docx, hand_book.docx, detailed_syllabus.docx, audit.docx, question_paper_format.docx) using python-docx and lxml. Preserves institutional fonts, table borders, and headers while cloning table row XML (_tr), stripping residual hyperlinks, and dynamically generating the 71-row Handbook TOC and 24 dynamic AAP tables.

| Sr. No. | Relative File Path | Language / Type | Line Count (LOC) | Primary Functional Role |
|:---:|:---|:---:|:---:|:---|
| 1 | `backend/app/services/generators/base_generator.py` | Python | 300 | Component source for base_generator.py |
| 2 | `backend/app/services/generators/aap_generator.py` | Python | 639 | Component source for aap_generator.py |
| 3 | `backend/app/services/generators/handbook_generator.py` | Python | 496 | Component source for handbook_generator.py |
| 4 | `backend/app/services/generators/detailed_syllabus_generator.py` | Python | 238 | Component source for detailed_syllabus_generator.py |
| 5 | `backend/app/services/generators/audit_generator.py` | Python | 214 | Component source for audit_generator.py |
| 6 | `backend/app/services/generators/question_paper_generator.py` | Python | 168 | Component source for question_paper_generator.py |

**Subtotal**: 6 files | **2,055 Lines of Code**

---

## Module 8: Question Paper Blueprint Studio & Diversity Verification Module

**Description**: Provides an interactive blueprint configuration studio allowing faculty to define question structures, marks, and Bloom taxonomy levels (L2 to L6). Implements a 4-phase pipeline (Planner, Subtopic Retrieval, Generator, Verifier) that evaluates pairwise token Jaccard similarity across generated questions, rejecting drafts with similarity >= 0.75, backed by a 15-archetype diversity fallback pool.

| Sr. No. | Relative File Path | Language / Type | Line Count (LOC) | Primary Functional Role |
|:---:|:---|:---:|:---:|:---|
| 1 | `backend/app/api/routes/question_paper.py` | Python | 439 | Component source for question_paper.py |
| 2 | `backend/app/services/question_paper_service.py` | Python | 592 | Component source for question_paper_service.py |
| 3 | `backend/app/models/question_paper.py` | Python | 37 | Component source for question_paper.py |
| 4 | `frontend/src/app/screens/QuestionPaperScreen.tsx` | TypeScript (React) | 1062 | Component source for QuestionPaperScreen.tsx |

**Subtotal**: 4 files | **2,130 Lines of Code**

---

## Module 9: Vector Embedding & Reference Material RAG Module

**Description**: Ingests faculty-uploaded reference textbooks and lecture slides, chunks text into 500-character segments with 50-character overlap, extracts KeyBERT keywords, generates 384-dimensional dense vectors using sentence-transformers (all-MiniLM-L6-v2), and indexes embeddings in pgvector scoped by course_id.

| Sr. No. | Relative File Path | Language / Type | Line Count (LOC) | Primary Functional Role |
|:---:|:---|:---:|:---:|:---|
| 1 | `backend/app/services/rag_service.py` | Python | 103 | Component source for rag_service.py |
| 2 | `backend/app/services/reference_material_service.py` | Python | 116 | Component source for reference_material_service.py |
| 3 | `backend/app/models/document_chunk.py` | Python | 41 | Component source for document_chunk.py |

**Subtotal**: 3 files | **260 Lines of Code**

---

## Module 10: Fault-Tolerant Export & ZIP Packaging Module

**Description**: Manages asynchronous document export jobs, performs structural DOCX validation (checking [Content_Types].xml and minimum table counts), and packages generated documents into a consolidated {code}_VIT_Course_Documents.zip archive with per-document error isolation and Server-Sent Events (SSE) streaming.

| Sr. No. | Relative File Path | Language / Type | Line Count (LOC) | Primary Functional Role |
|:---:|:---|:---:|:---:|:---|
| 1 | `backend/app/services/export_service.py` | Python | 233 | Component source for export_service.py |
| 2 | `backend/app/services/docx_validation_service.py` | Python | 95 | Component source for docx_validation_service.py |
| 3 | `backend/app/services/document_validation_service.py` | Python | 174 | Component source for document_validation_service.py |
| 4 | `backend/app/services/document_job_service.py` | Python | 243 | Component source for document_job_service.py |
| 5 | `backend/app/api/routes/generate.py` | Python | 419 | Component source for generate.py |
| 6 | `frontend/src/app/screens/OutputScreen.tsx` | TypeScript (React) | 362 | Component source for OutputScreen.tsx |

**Subtotal**: 6 files | **1,526 Lines of Code**

---

## Module 11: Real-Time Analytics & Institutional Auditing Module

**Description**: Logs granular user activity events (upload, generate, download, question_paper, login), executes user-scoped SQL aggregation queries for document throughput and course distribution, and renders responsive analytical visualizations using Recharts.

| Sr. No. | Relative File Path | Language / Type | Line Count (LOC) | Primary Functional Role |
|:---:|:---|:---:|:---:|:---|
| 1 | `backend/app/api/routes/analytics.py` | Python | 24 | Component source for analytics.py |
| 2 | `backend/app/schemas/analytics.py` | Python | 53 | Component source for analytics.py |
| 3 | `backend/app/services/analytics_service.py` | Python | 252 | Component source for analytics_service.py |
| 4 | `backend/app/models/activity_event.py` | Python | 17 | Component source for activity_event.py |
| 5 | `frontend/src/app/screens/AnalyticsScreen.tsx` | TypeScript (React) | 384 | Component source for AnalyticsScreen.tsx |

**Subtotal**: 5 files | **730 Lines of Code**

---

## Module 12: Institutional Settings & User Profile Module

**Description**: Provides faculty profile management interfaces for university affiliation, employee ID, department, division, and office hours; facilitates secure password updates with client-side validation; and persists institutional preferences.

| Sr. No. | Relative File Path | Language / Type | Line Count (LOC) | Primary Functional Role |
|:---:|:---|:---:|:---:|:---|
| 1 | `frontend/src/app/screens/SettingsScreen.tsx` | TypeScript (React) | 636 | Component source for SettingsScreen.tsx |

**Subtotal**: 1 files | **636 Lines of Code**

---

## Module 13: Supplementary Academic Evaluation Views Module

**Description**: Houses supplementary institutional evaluation and monitoring views, including rubric grading interfaces, live lecture progress monitoring, and agent inspection panels.

| Sr. No. | Relative File Path | Language / Type | Line Count (LOC) | Primary Functional Role |
|:---:|:---|:---:|:---:|:---|
| 1 | `frontend/src/app/screens/EvaluatorScreen.tsx` | TypeScript (React) | 342 | Component source for EvaluatorScreen.tsx |
| 2 | `frontend/src/app/screens/LiveClassScreen.tsx` | TypeScript (React) | 326 | Component source for LiveClassScreen.tsx |
| 3 | `frontend/src/app/screens/AgentsScreen.tsx` | TypeScript (React) | 101 | Component source for AgentsScreen.tsx |

**Subtotal**: 3 files | **769 Lines of Code**

---

## Module 14: Core Configuration & Application Bootstrap Module

**Description**: Initializes the FastAPI ASGI web application, registers API routers and CORS middleware, configures Celery and Redis job broker connections, defines Pydantic BaseSettings environment mappings, and configures frontend build tooling.

| Sr. No. | Relative File Path | Language / Type | Line Count (LOC) | Primary Functional Role |
|:---:|:---|:---:|:---:|:---|
| 1 | `backend/main.py` | Python | 57 | Component source for main.py |
| 2 | `backend/app/core/config.py` | Python | 38 | Component source for config.py |
| 3 | `backend/app/core/celery_app.py` | Python | 36 | Component source for celery_app.py |
| 4 | `backend/requirements.txt` | Text | 11 | Component source for requirements.txt |
| 5 | `frontend/package.json` | JSON | 90 | Component source for package.json |
| 6 | `frontend/vite.config.ts` | TypeScript | 36 | Component source for vite.config.ts |
| 7 | `frontend/index.html` | HTML | 22 | Component source for index.html |

**Subtotal**: 7 files | **290 Lines of Code**

---

## Module 15: Quality Assurance & Automated Test Suite Module

**Description**: Contains 32 automated unit and integration tests across 7 test files, verifying format fidelity, zero template residual leaks, cross-domain isolation, question paper diversity (Jaccard similarity < 0.75), password lifecycles, and resilient ZIP bundling.

| Sr. No. | Relative File Path | Language / Type | Line Count (LOC) | Primary Functional Role |
|:---:|:---|:---:|:---:|:---|
| 1 | `backend/tests/test_priority2_grounding.py` | Python | 437 | Component source for test_priority2_grounding.py |
| 2 | `backend/tests/test_priority1_handbook_bundle.py` | Python | 232 | Component source for test_priority1_handbook_bundle.py |
| 3 | `backend/tests/test_auth_password.py` | Python | 174 | Component source for test_auth_password.py |
| 4 | `backend/tests/test_analytics.py` | Python | 191 | Component source for test_analytics.py |
| 5 | `backend/tests/test_handbook_leak.py` | Python | 160 | Component source for test_handbook_leak.py |
| 6 | `backend/tests/test_question_paper_dynamic.py` | Python | 197 | Component source for test_question_paper_dynamic.py |
| 7 | `backend/tests/test_question_paper_diversity.py` | Python | 110 | Component source for test_question_paper_diversity.py |

**Subtotal**: 7 files | **1,501 Lines of Code**

---

## Overall Codebase Statistics

- **Total Documented Modules**: 15

- **Total Documented Source Files**: 93

- **Total Source Code Lines (LOC)**: 18,899

- **Verification Status**: 100% of listed files verified to exist in repository.
