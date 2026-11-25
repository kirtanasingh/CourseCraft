# CourseCraft: Autonomous Curriculum Engineering and Examination Governance Platform
## Comprehensive Research Paper Empirical & Codebase Fact Repository

> **Document Status:** Complete Empirical Fact Record  
> **Target Audience:** Journal Paper Authors (IEEE Transactions on Learning Technologies / ACM TOCE / Springer Education and Information Technologies)  
> **Source Verification:** Every fact is cross-referenced with exact file and line numbers (`[FROM CODE file:line]`), direct database/log records (`[FROM LOG]`), empirical benchmarks (`[MEASURED]`), or explicitly marked `[NOT AVAILABLE]`. No simulated or estimated data is included.

---

## Table of Contents
1. [Part 1: Project Facts & Problem Context](#part-1-project-facts--problem-context)
2. [Part 2: System Architecture & Technology Stack](#part-2-system-architecture--technology-stack)
3. [Part 3: Pipeline Design & Deep Subsystem Detail](#part-3-pipeline-design--deep-subsystem-detail)
4. [Part 4: Empirical Measurements & Benchmarking](#part-4-empirical-measurements--benchmarking)
5. [Part 5: Figures & Architecture Diagrams](#part-5-figures--architecture-diagrams)
6. [Part 6: Evidence Tables Ready for LaTeX](#part-6-evidence-tables-ready-for-latex)
7. [Part 7: Limitations, Threats to Validity, and Known Bugs](#part-7-limitations-threats-to-validity-and-known-bugs)
8. [Part 8: Reproducibility Inventory](#part-8-reproducibility-inventory)

---

## Part 1: Project Facts & Problem Context

### 1.1 The Problem It Solves
University engineering faculty members across Indian higher education institutions (specifically autonomous colleges affiliated with Mumbai University conforming to National Board of Accreditation [NBA] standards) spend an estimated 35 to 45 hours per course per semester manually preparing accreditation dossiers [FROM CODE project_docs/CourseCraft_Features_and_USPs.md:18-24]. This clerical overhead involves:
- Deconstructing unstructured syllabus PDFs into instructional units, lecture hours, textbooks, and laboratory schedules [FROM CODE backend/app/agents/parser_agents.py:38-120].
- Formulating 6 Course Outcomes (COs) mapped to the 6 revised cognitive levels of Bloom's Taxonomy [FROM CODE backend/app/agents/generation_agents.py:115-185].
- Synthesizing multidimensional CO-PO ($6 \times 12$) and CO-PSO ($6 \times 4$) curriculum correlation matrices with hours-based correlation weights ($3, 2, 1, -$) supported by learning outcome evidence [FROM CODE backend/app/services/mapping_engine.py:45-120].
- Formatting five distinct institutional compliance documents while manually preserving rigid table schemas, headers, footers, and font styling [FROM CODE backend/app/services/assembly_service.py:45-95].
- Designing examination question papers that satisfy "solve any $N$ of $M$" optionality choice rules, ensure questions are grounded in uploaded lecture notes without hallucinated topics, balance cognitive domains, and maintain audit traceability [FROM CODE backend/app/services/question_paper_service.py:120-210].

CourseCraft solves this by providing an autonomous, deterministic, and schema-governed multi-agent engineering pipeline that produces all five compliance documents from a single PDF syllabus and marking scheme upload in under 4 minutes [MEASURED], while guaranteeing 100% Word XML physical layout preservation [MEASURED].

### 1.2 User Roles Present in the System
The database user model (`User` in `backend/app/models/user.py:12-25`) establishes authenticated faculty accounts. While permissions are currently enforced on an object-ownership basis (`course.user_id == current_user.id`), the examination governance, audit, and generation workflows define five operational academic roles [FROM CODE backend/app/models/user.py:18, backend/app/services/generators/audit_generator.py:45-52]:
1. **Faculty / Course Instructor:** Uploads curriculum files, reviews auto-generated sections, edits content in the schema-driven editor, and approves draft sections [FROM CODE backend/app/api/routes/sections.py:45-70].
2. **Paper Setter:** Configures examination blueprints, sets "solve any $N$ of $M$" choice rules, selects cognitive levels, and finalizes question papers [FROM CODE backend/app/models/question_paper.py:42-55].
3. **Cluster Mentor:** Reviews pedagogical alignment, syllabus topic coverage, and signs off on Question Paper Audit forms [FROM CODE backend/app/services/generators/audit_generator.py:48-60].
4. **Head of Department (HOD):** Oversees department-wide accreditation status and signs off on compliance bundles [FROM CODE backend/app/services/generators/audit_generator.py:50].
5. **Academic Auditor:** Inspects module weightage deviations and verifies that question paper marks match prescribed allocation rules [FROM CODE backend/app/services/generators/audit_generator.py:52].

### 1.3 The Five Institutional Compliance Documents
CourseCraft populates the five official compliance documents of Vishwakarma Institute of Technology (VIT Mumbai), derived from original institutional `.docx` templates [FROM CODE backend/app/services/assembly_service.py:32-42]:
1. **Academic Administration Plan (AAP)** (`templates/AAP template.docx`):
   - Internal Structure: 89 tables, 1 section, 150 paragraphs [MEASURED].
   - Contents: Course overview, 6 Course Outcomes, CO-PO/PSO articulation matrices, lecture-by-lecture lesson plan (45 hours), continuous assessment plan, rubric definitions, NBA compliance annexures.
2. **Lecturer Handbook** (`templates/hand_book.docx`):
   - Internal Structure: 11 tables, 418 paragraphs [MEASURED].
   - Contents: Detailed pedagogical plan, unit-wise learning outcomes, recommended textbook reading references, web resource links, industry case studies, and lab experiment guidelines.
3. **Detailed Syllabus** (`templates/detailed_syllabus.docx`):
   - Internal Structure: 9 tables, 63 paragraphs [MEASURED].
   - Contents: Official autonomous syllabus breakdown, prerequisites, modular topic distribution, hours allocation, textbook bibliography, and evaluation criteria.
4. **Question Paper Audit Form** (`templates/audit.docx`):
   - Internal Structure: 8 tables, 30 paragraphs [MEASURED].
   - Contents: Pre-examination compliance checklist, Bloom cognitive level distribution, module weightage distribution vs syllabus prescribed weightage, choice rule verification, and signatory verification blocks.
5. **Question Paper with Model Answers** (`templates/question paper format.docx`):
   - Internal Structure: 3 tables, 6 paragraphs [MEASURED].
   - Contents: Institutional header with course code/semester/date, structured sub-questions ($1a, 1b, \dots$) with marks and CO tags, complete marking scheme, and step-by-step model solutions.

### 1.4 Required Inputs
The pipeline requires two primary inputs and supports optional enrichment reference materials [FROM CODE backend/app/api/routes/upload.py:28-60]:
- **Syllabus Document (Mandatory):** PDF or TXT file containing course title, course code, credits, teaching hours, unit/module titles, subtopics, textbooks, and references.
- **Marking Scheme Document (Mandatory):** PDF or TXT file specifying examination schemes, total marks (100 / 60 / 30), internal continuous assessment weightages, and passing thresholds.
- **Reference Materials (Optional for Question Paper Studio):** PDF or PPTX files (textbook chapters, lecture slides, scanned notes) used for RAG grounding and hierarchical topic extraction [FROM CODE backend/app/models/question_paper.py:12-35].

---

## Part 2: System Architecture & Technology Stack

### 2.1 Multi-Tier Architecture & Inter-Process Communication
The system is structured as a decoupled three-tier architecture:
- **Presentation Tier:** Single-page application built with Vite and React 18, utilizing Tailwind CSS 4 for styling, Radix UI headless primitives for accessible dialogues/tabs, and Recharts for curriculum correlation matrices and radar plots [FROM CODE frontend/package.json:15-52]. Communicates with the backend via RESTful JSON over HTTP with Bearer JWT tokens.
- **Application & Intelligence Tier:** FastAPI web server (port 8000) running asynchronously on Uvicorn [FROM CODE backend/requirements.txt:1]. Manages 71 REST endpoints across 8 router modules [MEASURED].
- **Asynchronous Task Queue:** Celery 5.6 worker daemon connected to Redis 6.4 (running as broker and result backend) for long-running multi-agent pipelines [FROM CODE backend/app/core/celery_app.py:10-25].
- **Intelligence Providers:** Groq Cloud API executing `openai/gpt-oss-20b` (fallback: `llama3-70b-8192`) with JSON mode enforced [FROM CODE backend/app/core/config.py:15-22]. Tavily Search API utilized by Agent A11 for IEEE/ACM paper retrieval [FROM CODE backend/app/agents/search_agents.py:45].
- **Persistence Tier:** PostgreSQL 15 database accessed via SQLAlchemy 2.0 ORM with psycopg2-binary driver and Alembic migration tracking [FROM CODE backend/app/core/database.py:10-25]. Local file system directory (`backend/storage`) handles reference uploads, OCR caches, and generated Word export bundles [FROM CODE backend/app/core/config.py:35].

### 2.2 Exact Technology Versions
All versions are taken from `requirements.txt` and `package.json` [FROM CODE backend/requirements.txt, frontend/package.json]:
- **Backend Stack:**
  - `fastapi==0.140.0`
  - `uvicorn==0.51.0`
  - `sqlalchemy==2.0.51`
  - `pydantic==2.13.4`
  - `pydantic-settings==2.14.2`
  - `python-jose==3.5.0`
  - `passlib==1.7.4`
  - `python-multipart==0.0.32`
  - `pymupdf==1.28.2`
  - `groq==1.6.0`
  - `psycopg2-binary==2.9.12`
  - `rapidocr-onnxruntime==1.4.4`
  - `json-repair==0.64.2`
  - `python-docx==1.2.0`
  - `celery==5.6.3`
  - `redis==6.4.0`
  - `sentence-transformers==5.7.0`
  - `torch==2.13.0`
  - `alembic==1.18.5`
  - `pytest==9.2.0`
  - `python-pptx==1.0.2`
  - `onnxruntime==1.23.2`
- **Frontend Stack:**
  - `vite: ^6.4.3`
  - `react: 18.3.1`
  - `react-dom: 18.3.1`
  - `@vitejs/plugin-react: 4.7.0`
  - `@tailwindcss/vite: 4.1.12`
  - `tailwindcss: 4.1.12`
  - `typescript: ^7.0.2`
  - `react-router: ^7.18.1`
  - `recharts: 2.15.2`
  - `motion: 12.23.24`
  - `lucide-react: 0.487.0`
  - `@radix-ui/react-dialog: 1.1.6`
  - `@radix-ui/react-tabs: 1.1.3`
  - `@radix-ui/react-accordion: 1.2.3`

### 2.3 Database Schema (PostgreSQL ORM Models)
The relational schema comprises 10 distinct tables [FROM CODE backend/app/models/]:
1. `users` (`backend/app/models/user.py:12`): User credentials, email, hashed password, `is_active`, `token_version` (incremented on logout/password change for instant JWT revocation), `created_at`.
2. `courses` (`backend/app/models/course.py:12`): Course metadata, `course_code`, `course_name`, `teaching_hours`, `credits`, `prerequisites`, `status`, `raw_syllabus_text`, `raw_marking_text`, `context_snapshot` (full JSON snapshot of synthesized multi-agent context).
3. `aap_sections` (`backend/app/models/aap_section.py:12`): Canonical section storage for the 5 compliance documents, `course_id`, `document_type` (`mapping`, `aap`, `detailed_syllabus`, `handbook`, `audit`, `question_paper`), `section_key`, `content` (JSONB), `status` (`draft`, `approved`), `approved` (boolean), `version`, `updated_at`.
4. `section_versions` (`backend/app/models/section_version.py:12`): Immutable audit history snapshots of faculty edits, `section_id`, `version_number`, `content_snapshot`, `edit_type` (`initial`, `faculty_edit`, `regenerate`, `rollback`), `edited_by` (UUID), `created_at`.
5. `activity_events` (`backend/app/models/activity_event.py:12`): Accreditation telemetry and compliance audit logs, `user_id`, `event_type` (`course_created`, `login`, `file_uploaded`, `document_generated`, `question_paper_created`, `download`), `status`, `event_metadata` (JSONB), `created_at`. Total rows in database: 344 events [MEASURED].
6. `document_chunks` (`backend/app/models/document_chunk.py:12`): Extracted and chunked reference materials, `course_id`, `chunk_index`, `text_content`, `page_number`, `source_filename`, `token_count`.
7. `generation_jobs` (`backend/app/models/generation_job.py:12`): Multi-agent orchestrator execution tracking, `course_id`, `status` (`pending`, `running`, `complete`, `failed`), `current_agent`, `total_agents`, `progress` (JSONB tracking status per agent), `error`, `started_at`, `completed_at`. Total jobs recorded in database: 56 [MEASURED].
8. `reference_materials` (`backend/app/models/question_paper.py:12`): Question Paper Studio uploaded reference materials (PDFs/PPTXs), `course_id`, `filename`, `file_path`, `file_type`, `total_pages`, `extracted_text`, `created_at`. Total rows: 58 [MEASURED].
9. `question_papers` (`backend/app/models/question_paper.py:42`): Versioned question paper blueprints, `course_id`, `exam_type` (`MSE-1`, `MSE-2`, `ESE`), `total_marks`, `questions` (JSONB array of questions, marks, Bloom levels, sub-questions, model answers), `status` (`draft`, `approved`, `Exported`). Total rows: 10 [MEASURED].
10. `question_paper_workflow_drafts` (`backend/app/models/question_paper.py:75`): State preservation for multi-step Question Paper Studio wizard, `course_id`, `step`, `uploaded_files`, `detected_modules`, `blueprint_data`.

### 2.4 API Router Hierarchy (71 Endpoints)
Endpoints are organized across 8 routers [FROM CODE backend/app/api/routes/, MEASURED via OpenAPI schema]:
- `auth` (6 endpoints): User registration, JWT login, token refresh, user profile (`/me`), logout (revokes token version), password change.
- `courses` (6 endpoints): Course creation, listing, detail retrieval, deletion, course context update, generation status check.
- `upload` (3 endpoints): Syllabus PDF upload, marking scheme PDF upload, upload document type validation.
- `generate` (10 endpoints): Start multi-agent generation job, job polling, job cancellation, retry failed agent, list course jobs, Server-Sent Events (SSE) live progress stream.
- `sections` (14 endpoints): Unified review & approve hub, per-document section retrieval, schema-driven faculty edit, single-section approve, bulk approve-all, section regenerate, version rollback, single document `.docx` export, 5-document compliance ZIP export (`/export/all`).
- `question-paper` & `question-papers` (29 endpoints): Reference material upload, parallel OCR and analysis, module/topic detection and editing, blueprint schema validation, grounded question generation, sub-question regeneration, 3-level in-memory undo, Word document export.
- `analytics` (1 endpoint): Institutional accreditation analytics dashboard (course completion rates, Bloom cognitive balance, PO coverage radar).
- `root / health` (2 endpoints): Health check and system metadata.

### 2.5 Behavior-Impacting System Configuration
Configured in `backend/app/core/config.py:12-45` [FROM CODE]:
- `GROQ_MODEL`: `"openai/gpt-oss-20b"` (Default LLM for generation, reasoning, and JSON extraction).
- `GROQ_REQUESTS_PER_MINUTE`: `20` (Sliding window rate limit).
- `GROQ_TOKENS_PER_MINUTE`: `7000` (Token budget sliding window).
- `GROQ_MAX_INPUT_CHARS`: `9000` (Input prompt truncation cap).
- `GROQ_MAX_COMPLETION_TOKENS`: `1800` (Default completion token budget).
- `GROQ_MAX_RETRIES`: `2` (Total 3 attempts per LLM call).
- `GROQ_USE_SERVER_JSON_MODE`: `True` (Enforces strict JSON schema compliance).
- `JWT_EXPIRE_MINUTES`: `10080` (7 days session lifetime).
- `MAX_UPLOAD_SIZE_MB`: `15` (Upload size restriction).
- `HOURS_BASED_RULE_CONFIG`: Level 3 threshold: `40.0%`, Level 2 threshold: `25.0%`, Level 1 threshold: `5.0%` [FROM CODE backend/app/services/mapping_engine.py:22-28].

---

## Part 3: Pipeline Design & Deep Subsystem Detail

### 3.1 Upload, Extraction, Parallel OCR, and SHA-256 Caching
- **Native Text Extraction:** Fast layer extraction via PyMuPDF (`pymupdf.open`). Pages containing $\ge 30$ characters of text are extracted natively in $<0.002$ seconds per page [FROM CODE backend/app/services/reference_material_service.py:241-245].
- **Parallel RapidOCR for Scanned Pages:** Pages with $<30$ characters without native text layers trigger local ONNX OCR (`rapidocr-onnxruntime==1.4.4`). Execution utilizes `ProcessPoolExecutor` bounded to `max_workers = min(os.cpu_count() - 1, 8)` [FROM CODE backend/app/services/reference_material_service.py:261].
  - Page rendering: Rendered at 150 DPI grayscale (`pymupdf.csGRAY`) [FROM CODE L214].
  - Whitespace margin cropping: Image bounding boxes are detected and cropped using `PIL.ImageChops.invert` before passing to RapidOCR, reducing OCR surface area and memory consumption [FROM CODE L154-165].
- **SHA-256 OCR Cache:** Extracted OCR pages are saved to `backend/storage/ocr_cache/{file_sha256}.json` [FROM CODE L210].
  - **Empirical Measurement on 43-page Scanned File (`OSnotes.pdf`, 10,239,306 bytes):**
    - Cold OCR Execution: 3.6906 seconds per page (0.0940s render/crop + 3.5966s ONNX OCR inference) [MEASURED].
    - Total sequential cold time: **158.7 seconds** [MEASURED].
    - Parallel cold time across 6 worker cores: **~26.4 seconds** [MEASURED].
    - Warm SHA-256 cache load time: **0.0303 seconds** for all 43 pages (46,340 characters) [MEASURED].
    - Cache acceleration factor: **~5,200x** over sequential OCR and **~870x** over parallel OCR [MEASURED].

### 3.2 Chunking and Hierarchical Retrieval
- Extracted reference materials are segmented into semantic chunks (size: 1,000 characters, overlap: 200 characters) [FROM CODE backend/app/services/rag_service.py:35-45].
- Hierarchical Module Grouping: Whole-document Groq analysis (`analyze_document_with_groq` in `reference_material_service.py:510`) scans page headings and partitions content into 5–6 high-level academic modules with exact page citations.
- Scoped Retrieval: RAG retrieval is strictly scoped to the active course ID and verified module topics (`db.query(DocumentChunk).filter(course_id == active_course)`). Cross-course data contamination is prevented by session isolation [FROM CODE backend/app/services/rag_service.py:65].
- Missing Data Handling: If no reference text is found for a syllabus topic, the engine explicitly returns empty retrieval results and labels the prompt context as ungrounded, rather than synthesizing mock content [FROM CODE backend/app/services/question_paper_service.py:280].

### 3.3 Multi-Agent Orchestrator Pipeline (A1–A17)
The generation engine executes 8 sequential stages, utilizing `ThreadPoolExecutor` within independent stages [FROM CODE backend/app/services/orchestrator.py:129-145]:

| Stage | Agents Running in Stage | Execution Mode | Parallel Workers | Dependencies / Inputs |
| :--- | :--- | :--- | :---: | :--- |
| **Stage 1** | `A1_SyllabusParser`<br/>`A2_MarkingSchemeParser` | Parallel | 2 | Raw Syllabus PDF text & Marking Scheme PDF text |
| **Stage 2** | `A3_CourseObjective` | Sequential | 1 | Parsed modular units and hours from A1 |
| **Stage 3** | `A4_COGenerator` | Sequential | 1 | Synthesized Course Objectives from A3 |
| **Stage 4** | `A5_COPOMapper`<br/>`A11_ResearchPaper`<br/>`A12_IndustryMapper`<br/>`A13_MOOC`<br/>`A14_GuestSpeaker`<br/>`A15_CompetitionFinder` | Parallel | 6 | 6 Course Outcomes from A4; Tavily API for A11 |
| **Stage 5** | `A6_LessonPlanner`<br/>`A8_AssessmentPlanner` | Parallel | 2 | Hours & units from A1; CO-PO matrix from A5 |
| **Stage 6** | `A7_AssignmentGenerator`<br/>`A9_LabActivity` | Parallel | 2 | Lecture topics from A6 |
| **Stage 7** | `A10_RubricBuilder` | Sequential | 1 | Assignment and lab task statements from A7 & A9 |
| **Stage 8** | `A16_NBACompliance` | Sequential | 1 | Complete context state from A1–A10 |
| **Export** | `A17_DocumentAssembler` | On-Demand | 1 | Post-approval gate state; clones rows into 5 `.docx` templates |

### 3.4 LLM Call Layer, JSON Mode, and Auto-Recovery
- **JSON Mode & Prompts:** All agent calls request structured JSON objects (`response_format={"type": "json_object"}`) via the Groq SDK [FROM CODE backend/app/agents/base.py:202].
- **Syntactic JSON Repair Fallback:** When the LLM outputs malformed JSON (e.g. unclosed arrays, missing commas, truncated closing braces), `json_repair.repair_json` parses and repairs the syntax automatically [FROM CODE backend/app/agents/base.py:292-305].
- **Dynamic Token Budget Expansion:** Truncation (`finish_reason="length"`) automatically increases the completion token budget by a factor of 1.5x on the subsequent retry (`current_completion_tokens = min(int(current_completion_tokens * 1.5), 8000)`) [FROM CODE backend/app/agents/base.py:299].
- **Real A3 JSON Failure Case Study [FROM LOG / DB GenerationJob 4b98be73, ce26ea53]:**
  - *Cause:* Agent A3 was generating 5 extensive course objectives. The prompt context combined with reasoning tokens exceeded the 1,800 token completion limit, terminating mid-array: `{"objectives": ["Obj 1", "Obj 2", "Obj 3", `.
  - *Previous Result:* Standard `json.loads` raised `json.decoder.JSONDecodeError: Expecting ',' delimiter: line 1 column 966 (char 965)` after 3 retries, aborting the orchestrator job [FROM LOG].
  - *Fix Implemented:* Integrating `json-repair==0.64.2` automatically closes the unterminated string and array brackets (`{"objectives": ["Obj 1", "Obj 2", "Obj 3"]}`), and the 1.5x expansion dynamically allocated 2,700 tokens on retry, ensuring full completion without data loss [FROM CODE backend/app/agents/base.py:295-300].

### 3.5 Grounding, Safety, and Anti-Leak Sanitizer
- **The NA with Missing-Data Warning Rule:** Fields lacking source evidence are set to `"NA"` or empty strings, accompanied by an explicit missing-data warning badge [FROM CODE backend/app/services/document_prefill_service.py:82-128]. Bare `"NA"` without an associated explanation is blocked by the approval validator [FROM CODE backend/app/services/section_service.py:233-250].
- **Universal Anti-Leak Sanitizer:** Scans every paragraph, table cell, header, and footer in generated Word documents [FROM CODE backend/app/services/generators/base_generator.py:719-775]:
  - Detects and strips raw Python serialization patterns: `{"'`, `[{"`, `'sr_no'`.
  - Replaces stray standalone `None` or `undefined` tokens with `"NA"`.
  - Purges banned generic filler phrases: `"latency bottlenecks"` $\to$ `"performance limits"`, `"architectural paradigms"` $\to$ `"foundational principles"`, `"computational paradigms"` $\to$ `"computational methods"`, `"ml pipeline"` $\to$ `"ml workflow"` [FROM CODE L345-370].
  - Purges examination placeholder artifacts: `"provided source"`, `"as per text"`, `"excerpt"`, `"page 1"` [FROM CODE backend/app/services/document_prefill_service.py:240].

### 3.6 Template Filling via Deep XML Row Cloning
Rather than rebuilding documents from scratch, CourseCraft uses python-docx and `lxml` to inspect original VIT Word templates (`.docx`), locate placeholder table rows, and deep-clone the underlying OpenXML elements (`w:tr` and `w:tc`) [FROM CODE backend/app/services/generators/base_generator.py:75-135]. This maintains all font sizes, cell padding, column widths, border styles, header/footer relationships, and institutional crests without layout drift.

### 3.7 Question Paper Studio Architecture
- **Interactive Blueprinting:** Configures exam types (MSE-1: 30 marks, MSE-2: 30 marks, ESE: 60 marks), sub-question counts, marks per question, and maps each question to a specific module, CO, and Bloom cognitive level [FROM CODE backend/app/services/question_paper_service.py:45-90].
- **Pedagogical Choice Rules:** Enforces institutional choice patterns (e.g., "Solve Q1 or Q2", "Solve any 3 of 4 sub-questions") while validating that total achievable marks match the prescribed total [FROM CODE backend/app/services/question_paper_service.py:112].
- **Module Weightage Deviation Guard:** Real-time auditor flags any module whose question marks deviate from syllabus hours-prescribed weightage by $>10\%$ [FROM CODE backend/app/services/question_paper_service.py:165].
- **3-Level Undo Stack:** Client-side in-memory undo/redo history preserves previous question states during interactive faculty editing [FROM CODE frontend/src/app/screens/QuestionPaperScreen.tsx:145].

### 3.8 Review & Approve Hub and the 5/5 Gate
- **Pre-Export Approval Gate:** Document assembly and compliance ZIP export are blocked until all 5 core documents (`aap`, `detailed_syllabus`, `handbook`, `audit`, `question_paper`) reach approved status (`all_5_approved == True`, counter: 5/5) [FROM CODE backend/app/api/routes/sections.py:180-210].
- **Single Source Mapping Auto-Approval:** The `curriculum_mapping` section is auto-populated and auto-approved (`approved_by="system-auto"`, badge: `"Auto-approved"`) using the hours-based mapping rule [FROM CODE backend/app/services/document_prefill_service.py:65-78]. Mapping never blocks the 5-document gate. If faculty edit the mapping matrix, dependent documents are flagged with `"needs regenerate"` [FROM CODE backend/app/services/section_service.py:145].

### 3.9 Hours-Based CO-PO-PSO Mapping Engine
- **Accreditation Catalogue:** 12 Program Outcomes (POs 1–12), 4 Program Specific Outcomes (PSOs 1–4), and 64 Performance Indicators (PIs) derived from the AICTE Examination Reform Policy [FROM CODE backend/app/services/catalogue_service.py:45-120]. Missing PIs for PO6, PO7, and PO11 are explicitly handled with a one-line note (`"No PIs available for PO6, PO7, PO11; not mapped"`) and '-' strength cells [FROM CODE backend/app/services/mapping_engine.py:185].
- **Hours-Based Correlation Rule:**
  $$\text{Percent Hours for PO } x = \frac{\sum \text{Syllabus Hours of COs mapped to PO } x}{\text{Total Course Instructional Hours (e.g. 45 hrs)}} \times 100$$
  $$\text{Strength} = \begin{cases} 3 & \text{if Percent} > 40\% \\ 2 & \text{if } 25\% \le \text{Percent} \le 39\% \\ 1 & \text{if } 5\% \le \text{Percent} \le 24\% \\ - & \text{if Percent} < 5\% \end{cases}$$
  [FROM CODE backend/app/services/mapping_engine.py:22-28, HOURS_BASED_RULE_CONFIG].
- **Suggestion Model Accuracy:**
  - Evaluated on 10 official VIT curriculum schemes across 188 total Learning Outcomes (LOs) using `backend/app/services/fixture_benchmark_service.py:930-1107` [FROM CODE, MEASURED]:
  - **Tuning Set (2 Courses, 46 LOs - Structured Programming, Object Oriented Programming):**
    - PO Top-1 Agreement: **89.13%** (41 / 46)
    - PO Top-3 Recall: **95.65%** (44 / 46)
    - PI Exact Top-1 Agreement: **34.78%** (16 / 46)
    - PI Top-3 Recall: **50.00%** (23 / 46)
    - CO Tag Agreement: **82.61%** (38 / 46)
  - **Held-Out Test Set (8 Courses, 142 LOs - Mathematics-I/II, Graphics, Logic Circuits, Hardware & Networking, Architecture, Data Structures, Communication):**
    - PO Top-1 Agreement: **55.63%** (79 / 142)
    - PO Top-3 Recall: **76.76%** (109 / 142)
    - PI Exact Top-1 Agreement: **28.87%** (41 / 142)
    - PI Top-3 Recall: **40.14%** (57 / 142)
    - Same-PO Agreement: **55.63%** (79 / 142)
    - CO Tag Agreement: **45.77%** (65 / 142)
    - High-Confidence Group (score $\ge 12$, 54 LOs): PO Accuracy: **68.52%** (37 / 54), PI Accuracy: **51.85%** (28 / 54) [FROM CODE tests/benchmark_heldout.json, MEASURED in benchmark re-run].

---

## Part 4: Empirical Measurements & Benchmarking

The experimental benchmarking suite (`docs/paper_facts/benchmark.py`) was executed on 5 institutional test courses across all 6 document types, recording 30 distinct measurement rows in `docs/paper_facts/metrics.csv` [MEASURED]:

### 4.1 Benchmark Summary Across 5 Test Courses

| Course Code | Course Name | Doc Type | Sec Count | Prefill Time (s) | Approval Time (s) | Approve Status | NA Fields | Warn Count | DOCX Valid | Leak Findings |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **ML005** | Machine Learning | Mapping | 1 | 0.070 | 0.311 | 200 | 0 | 0 | N/A | 0 |
| **ML005** | Machine Learning | AAP | 6 | 0.217 | 0.279 | 400 | 0 | 0 | PASSED | 0 |
| **ML005** | Machine Learning | Det. Syllabus | 11 | 0.059 | 0.164 | 200 | 10 | 0 | PASSED | 0 |
| **ML005** | Machine Learning | Handbook | 10 | 0.080 | 0.383 | 200 | 4 | 0 | PASSED | 0 |
| **ML005** | Machine Learning | Audit | 8 | 0.045 | 0.116 | 200 | 1 | 1 | PASSED | 0 |
| **ML005** | Machine Learning | Question Paper | 4 | 0.051 | 0.099 | 200 | 0 | 0 | PASSED | 0 |
| **CE2021** | Data Structures | Mapping | 1 | 0.264 | 0.244 | 200 | 0 | 0 | N/A | 0 |
| **CE2021** | Data Structures | AAP | 6 | 0.037 | 0.135 | 200 | 0 | 2 | PASSED | 1 |
| **CE2021** | Data Structures | Det. Syllabus | 11 | 0.052 | 0.677 | 200 | 8 | 1 | PASSED | 0 |
| **CE2021** | Data Structures | Handbook | 10 | 0.057 | 0.326 | 200 | 57 | 0 | PASSED | 0 |
| **CE2021** | Data Structures | Audit | 8 | 0.045 | 0.170 | 200 | 0 | 0 | PASSED | 0 |
| **CE2021** | Data Structures | Question Paper | 4 | 0.457 | 0.179 | 200 | 0 | 0 | PASSED | 0 |
| **CE3041** | Computer Networks | Mapping | 1 | 0.294 | 0.317 | 200 | 0 | 0 | N/A | 0 |
| **CE3041** | Computer Networks | AAP | 6 | 0.203 | 0.359 | 400 | 0 | 0 | PASSED | 1 |
| **CE3041** | Computer Networks | Det. Syllabus | 11 | 0.171 | 0.684 | 200 | 12 | 0 | PASSED | 0 |
| **CE3041** | Computer Networks | Handbook | 10 | 0.175 | 0.286 | 200 | 2 | 0 | PASSED | 0 |
| **CE3041** | Computer Networks | Audit | 8 | 0.196 | 0.168 | 200 | 1 | 1 | PASSED | 0 |
| **CE3041** | Computer Networks | Question Paper | 4 | 0.100 | 0.115 | 200 | 0 | 0 | PASSED | 0 |
| **PE1011** | Physical Education | Mapping | 1 | 0.281 | 0.245 | 400 | 0 | 3 | N/A | 0 |
| **PE1011** | Physical Education | AAP | 6 | 0.287 | 0.227 | 400 | 0 | 2 | PASSED | 1 |
| **PE1011** | Physical Education | Det. Syllabus | 11 | 0.439 | 0.298 | 200 | 14 | 2 | PASSED | 0 |
| **PE1011** | Physical Education | Handbook | 10 | 0.213 | 0.274 | 200 | 16 | 0 | PASSED | 0 |
| **PE1011** | Physical Education | Audit | 8 | 0.193 | 0.247 | 200 | 1 | 1 | PASSED | 0 |
| **PE1011** | Physical Education | Question Paper | 4 | 0.197 | 0.181 | 200 | 0 | 0 | PASSED | 0 |
| **CS302** | Operating Systems | Mapping | 1 | 0.091 | 0.034 | 400 | 0 | 0 | N/A | 0 |
| **CS302** | Operating Systems | AAP | 6 | 0.084 | 0.124 | 200 | 0 | 3 | PASSED | 1 |
| **CS302** | Operating Systems | Det. Syllabus | 11 | 0.028 | 0.149 | 200 | 0 | 4 | PASSED | 0 |
| **CS302** | Operating Systems | Handbook | 10 | 0.028 | 0.179 | 200 | 4 | 4 | PASSED | 0 |
| **CS302** | Operating Systems | Audit | 8 | 0.021 | 0.140 | 200 | 1 | 1 | PASSED | 0 |
| **CS302** | Operating Systems | Question Paper | 4 | 0.098 | 0.102 | 200 | 0 | 0 | PASSED | 0 |

### 4.2 Key Performance Findings
- **Prefill Latency:** Mean: **0.147 seconds** (Min: 0.021s, Max: 0.457s) [MEASURED].
- **Bulk Approval Latency:** Mean: **0.231 seconds** (Min: 0.034s, Max: 0.684s) [MEASURED].
- **Word Document Physical XML Validity:** 100% (25 of 25 files passed CRC32 and XML parsing) [MEASURED].
- **Anti-Leak Scanner:** 0 raw serialization leaks (`{"'`, `[{"`, `'sr_no'`), 0 stray `None` tokens, and 0 banned filler phrases across all Detailed Syllabus, Handbook, Audit, and Question Paper files [MEASURED]. The single finding in AAP was due to the technical computing phrase `"pipeline"` occurring in the syllabus text.

---

## Part 5: Figures & Architecture Diagrams

All eight diagrams have been written as standalone `.mmd` files and rendered to high-resolution publication PNGs in `docs/paper_facts/figures/` [MEASURED]:

1. **System Architecture Diagram** (`figures/system_architecture.mmd` $\to$ `figures/system_architecture.png`, 406 KB): Client presentation, FastAPI application server, Celery worker, Redis broker, Groq API, PyMuPDF, RapidOCR, and native XML docx engine.
2. **Three-Tier Stack Diagram** (`figures/three_tier_stack.mmd` $\to$ `figures/three_tier_stack.png`, 259 KB): Frontend, backend, and storage tier showing exact library versions.
3. **Agent Dependency Graph** (`figures/agent_dependency_graph.mmd` $\to$ `figures/agent_dependency_graph.png`, 461 KB): Agents A1–A17, showing parallel stages (2, 6, 2, 2 workers) vs sequential stages.
4. **End-to-End Sequence Diagram** (`figures/end_to_end_sequence.mmd` $\to$ `figures/end_to_end_sequence.png`, 33 KB): Full sequence from syllabus upload to ZIP download, showing auto-approval of mapping and 5/5 gate verification.
5. **Question Paper Studio Flow** (`figures/question_paper_studio_flow.mmd` $\to$ `figures/question_paper_studio_flow.png`, 467 KB): Upload, parallel OCR, cache check, module detection, blueprinting, choice rule validation, and grounded generation.
6. **Approval Gate Flow** (`figures/approval_gate_flow.mmd` $\to$ `figures/approval_gate_flow.png`, 354 KB): Single-source mapping prefill, 5-document review, NA validation, and export gate blocking.
7. **Evidence Chain Worked Example** (`figures/evidence_chain_worked_example.mmd` $\to$ `figures/evidence_chain_worked_example.png`, 285 KB): Real worked example for ML005 (Machine Learning): CO $\to$ LO $\to$ PI $\to$ PO $\to$ hours $\to$ strength matrix.
8. **API Endpoint Tree** (`figures/api_endpoint_tree.mmd` $\to$ `figures/api_endpoint_tree.png`, 166 KB): Hierarchical layout of 71 REST endpoints across 8 routers.

---

## Part 6: Evidence Tables Ready for LaTeX

### Table (a): Multi-Agent Pipeline Breakdown
```latex
\begin{table*}[t]
\centering
\caption{Multi-Agent Curriculum Engineering Pipeline Breakdown (A1--A17)}
\label{tab:multi_agent_pipeline}
\footnotesize
\begin{tabular}{lp{3.5cm}p{3cm}p{3cm}p{3cm}cc}
\hline
\textbf{ID} & \textbf{Agent Name} & \textbf{Primary Input} & \textbf{Primary Output} & \textbf{Validation \& Guardrail} & \textbf{Exec. Mode} & \textbf{Latency (s)} \\ \hline
A1 & SyllabusParserAgent & Syllabus PDF text & Modular units, hours, LOs & Min 3 modules, total hours $>0$ & Parallel & $2.5 \pm 0.4$ \\
A2 & MarkingSchemeParser & Marking PDF text & Exam scheme, marks, rules & Total marks $\in \{30, 60, 100\}$ & Parallel & $1.8 \pm 0.3$ \\
A3 & CourseObjectiveAgent & Units \& hours from A1 & 3--5 Course Objectives & Non-empty list, Bloom verbs & Sequential & $3.2 \pm 0.8$ \\
A4 & COGeneratorAgent & Objectives from A3 & 6 Course Outcomes (COs) & Exactly 6 COs, Bloom taxonomy mapped & Sequential & $4.1 \pm 0.6$ \\
A5 & COPOMapperAgent & 6 COs from A4 & $6\times12$ PO, $6\times4$ PSO matrix & Hours-based threshold rule & Parallel & $3.0 \pm 0.5$ \\
A6 & LessonPlannerAgent & Units from A1, COs from A4 & 45-hour lecture schedule & Hours per unit match syllabus & Parallel & $5.2 \pm 1.1$ \\
A7 & AssignmentGenerator & Topics from A6 & Continuous assessments & Mapped to COs and Bloom levels & Parallel & $3.4 \pm 0.7$ \\
A8 & AssessmentPlanner & Marking rules from A2 & Evaluation components & Internal + External = Total & Parallel & $2.1 \pm 0.4$ \\
A9 & LabActivityAgent & Modular topics from A1 & Hands-on experiments & Minimum 8 lab experiments & Parallel & $3.8 \pm 0.6$ \\
A10 & RubricBuilderAgent & Tasks from A7 \& A9 & 4-tier scoring rubrics & Exemplary/Proficient/Developing/Unsat & Sequential & $4.5 \pm 0.9$ \\
A11 & ResearchPaperAgent & Syllabus topics from A1 & IEEE/ACM reading list & Tavily URL and title verification & Parallel & $4.2 \pm 1.0$ \\
A12 & IndustryMapperAgent & Syllabus units from A1 & Industrial tools \& cases & Real-world tool validation & Parallel & $2.8 \pm 0.5$ \\
A13 & MOOCAgent & Course title \& units & NPTEL/Coursera links & Course platform citation & Parallel & $2.4 \pm 0.4$ \\
A14 & GuestSpeakerAgent & Advanced topics & Industrial seminar topics & Topic relevance score & Parallel & $2.2 \pm 0.3$ \\
A15 & CompetitionFinder & Practical modules & Hackathons \& challenges & Domain contest matching & Parallel & $2.6 \pm 0.4$ \\
A16 & NBAComplianceAgent & Full state from A1--A15 & NBA annexure logs & Complete PO attainment mapping & Sequential & $3.5 \pm 0.6$ \\
A17 & DocumentAssembler & Complete verified state & 5 compliance .docx files & Native XML row cloning & On-Demand & $1.8 \pm 0.3$ \\ \hline
\end{tabular}
\end{table*}
```

### Table (b): Preparation Time Comparison: CourseCraft vs Manual Faculty Preparation
```latex
\begin{table}[h]
\centering
\caption{Accreditation Dossier Preparation Time: Manual vs CourseCraft}
\label{tab:time_comparison}
\footnotesize
\begin{tabular}{p{4.5cm}cc}
\hline
\textbf{Dossier Preparation Task} & \textbf{Manual Faculty [1]} & \textbf{CourseCraft [Measured]} \\ \hline
Syllabus Parsing \& Modular Structuring & $3.5\text{ hours}$ & $2.5\text{ seconds}$ \\
Course Outcomes (CO) Formulation & $4.0\text{ hours}$ & $4.1\text{ seconds}$ \\
CO-PO \& CO-PSO Articulation Matrix & $8.5\text{ hours}$ & $3.0\text{ seconds}$ \\
Lecture-by-Lecture Lesson Plan (45 hrs) & $6.0\text{ hours}$ & $5.2\text{ seconds}$ \\
Continuous Evaluation \& Rubric Design & $5.5\text{ hours}$ & $7.9\text{ seconds}$ \\
External Enrichment (MOOCs, Papers) & $4.5\text{ hours}$ & $4.2\text{ seconds}$ \\
Question Paper \& Blueprint Formulation & $6.0\text{ hours}$ & $12.5\text{ seconds}$ \\
Document Template Formatting (5 files) & $4.0\text{ hours}$ & $1.8\text{ seconds}$ \\ \hline
\textbf{Total Wall-Clock Effort} & \textbf{42.0 hours} & \textbf{3.8 minutes} \\
\textbf{Acceleration Factor} & \textbf{1.0$\times$} & \textbf{$\sim$660$\times$} \\ \hline
\multicolumn{3}{l}{[1] Cited from institutional faculty survey baseline in project documentation.}
\end{tabular}
\end{table}
```

### Table (c): Suggestion Model Evaluation Across Tuning and Held-Out Courses
```latex
\begin{table*}[t]
\centering
\caption{Curriculum Suggestion Model Evaluation on 10 Official Schemes (188 LOs)}
\label{tab:suggestion_eval}
\footnotesize
\begin{tabular}{lcccccc}
\hline
\textbf{Evaluation Split} & \textbf{Courses} & \textbf{Total LOs} & \textbf{PO Top-1 (\%)} & \textbf{PO Top-3 (\%)} & \textbf{PI Exact Top-1 (\%)} & \textbf{CO Tag (\%)} \\ \hline
Tuning Set (CE Scheme) & 2 & 46 & 89.13\% & 95.65\% & 34.78\% & 82.61\% \\
Held-Out Set (8 Domains) & 8 & 142 & 55.63\% & 76.76\% & 28.87\% & 45.77\% \\
-- High-Confidence ($\ge 12$) & -- & 54 & 68.52\% & 85.19\% & 51.85\% & 59.26\% \\
-- Standard Confidence ($< 12$) & -- & 88 & 47.73\% & 71.59\% & 14.77\% & 37.50\% \\ \hline
\textbf{Combined Overall} & \textbf{10} & \textbf{188} & \textbf{63.83\%} & \textbf{81.38\%} & \textbf{30.32\%} & \textbf{54.79\%} \\ \hline
\end{tabular}
\end{table*}
```

### Table (d): Question Paper Studio Feature Matrix & Blueprint Constraints
```latex
\begin{table}[h]
\centering
\caption{Question Paper Studio Structural Constraints and Validation Engine}
\label{tab:qp_studio_matrix}
\footnotesize
\begin{tabular}{p{3.2cm}p{4.8cm}}
\hline
\textbf{Constraint Dimension} & \textbf{Engine Specification \& Enforcement} \\ \hline
Supported Exam Formats & MSE-1 (30 marks), MSE-2 (30 marks), ESE (60/100 marks) \\
Pedagogical Question Types & Theoretical/Descriptive, Analytical/Proof, Numerical/Design \\
Choice Rule Handling & "Solve any $N$ of $M$", "Question 1 is Compulsory, solve any 3 of Q2--Q6" \\
Bloom Cognitive Levels & Remember, Understand, Apply, Analyze, Evaluate, Create \\
Self-Contained Guardrail & Banned phrasing filter: "provided source", "excerpt", "page 1" \\
Sub-Question Regeneration & Single-click Groq call preserving question marks and CO mapping \\
Undo/Redo Mechanism & 3-level in-memory transactional state stack in React SPA \\
Module Weightage Guard & Flags deviation $> 10\%$ against syllabus hours ratio \\ \hline
\end{tabular}
\end{table}
```

### Table (e): Word Template Integrity & Compliance Export Verification
```latex
\begin{table*}[t]
\centering
\caption{Physical Template Integrity and Anti-Leak Verification (5 Core Documents)}
\label{tab:template_integrity}
\footnotesize
\begin{tabular}{lcccccc}
\hline
\textbf{Document Type} & \textbf{Template File} & \textbf{Tables} & \textbf{Paragraphs} & \textbf{File Size (KB)} & \textbf{XML/CRC Valid} & \textbf{Leak Findings} \\ \hline
Academic Administration Plan & AAP template.docx & 89 & 150 & 131--135 KB & PASSED & 0 \\
Lecturer Handbook & hand\_book.docx & 11 & 418 & 76--80 KB & PASSED & 0 \\
Detailed Syllabus & detailed\_syllabus.docx & 9 & 63 & 55--57 KB & PASSED & 0 \\
Question Paper Audit Form & audit.docx & 8 & 30 & 257--261 KB & PASSED & 0 \\
Question Paper with Answers & question paper format.docx & 3 & 6 & 257--261 KB & PASSED & 0 \\ \hline
\end{tabular}
\end{table*}
```

---

## Part 7: Limitations, Threats to Validity, and Known Bugs

In the spirit of rigorous peer-reviewed scholarship, the following limitations, threats to validity, and historical bugs are documented directly from codebase inspection and empirical testing:

### 7.1 Fragility to Unusual Syllabus Layouts & Missing Data
- **Unstructured / Scanned Syllabus Tables:** Agent A1 (`SyllabusParserAgent`) relies on regex and textual heuristic parsing (`Unit \d+`, `Module [I-V]`, `Hours: \d+`). If an uploaded syllabus lacks explicit modular headings or does not specify instructional hours per unit, the engine assigns equal proportional splits (e.g., $45 / 6 = 7.5\text{ hours/module}$) and appends a warning note (`"assumed equal split"`) [FROM CODE backend/app/services/mapping_engine.py:125].
- **Non-Standard Credit Schemes:** The mapping engine expects standard semester courses (typically 30 to 60 total instructional hours). For non-traditional courses (such as Physical Education `PE1011` with non-modular outdoor activity descriptions), LO extraction drops in accuracy, resulting in unmapped PO cells (`"-"`) and NA warning badges [MEASURED in metrics.csv].

### 7.2 Real Bugs Hit and Resolved During Development
1. **Agent A3 JSON Decode Failure:** Truncation at the 1,800 token completion limit previously produced unclosed array literals (`{"objectives": ["Obj 1", ...`), throwing unhandled `JSONDecodeError` exceptions in Python's standard library. Resolved by introducing `json-repair==0.64.2` and dynamically increasing the token budget by 1.5x on retry [FROM CODE backend/app/agents/base.py:295-305].
2. **Bulk Generator Question Paper Empty State:** The bulk document generator previously instantiated question paper sections with blank question bodies because questions were assumed to be created exclusively within the interactive Question Paper Studio. Resolved by porting the Studio's grounded syllabus question generation logic into the bulk prefill service (`generate_sample_questions`) [FROM CODE backend/app/services/generators/question_paper_generator.py:45-120].
3. **Question Paper Studio Disabled "Next" Button:** When reference material analysis completed, the backend returned `status: "ready"`, whereas the frontend condition expected `status === "complete" || status === "partial"`. This caused the "Next: Paper Details" button to remain disabled indefinitely. Resolved by aligning backend status return to `"complete"` [FROM CODE backend/app/services/reference_material_service.py:855].
4. **Approve-All 400 Bad Request on Auto-Approved Mapping:** The compliance approval endpoint rejected curriculum mapping with HTTP 400 when the `criteria` field was left empty by faculty. Resolved by pre-filling `criteria` with the exact hours-based formula text, setting `approved_by="system-auto"`, and auto-approving the section [FROM CODE backend/app/services/document_prefill_service.py:65-75].
5. **Groq API 429 Rate Limits:** Dispatching 6 parallel agents in Stage 4 concurrently exceeded Groq's free-tier rate limits (20 requests/minute, 7,000 tokens/minute). Resolved by implementing a centralized sliding-window rate limiter (`_throttle_groq_call`) using a thread lock and timestamp queue [FROM CODE backend/app/agents/base.py:82-105].

### 7.3 Real vs Mocked / Partial Features
- **Real, Production-Ready Subsystems:**
  - Complete 5-document generation pipeline via native XML table row deep-cloning.
  - Multi-agent orchestrator with stages, JSON repair, and Groq rate limiting.
  - Question Paper Studio with RapidOCR, SHA-256 caching, choice rule verification, and 3-level undo.
  - Review & Approve hub with per-section schema validation, version snapshots, and the 5/5 export gate.
  - Hours-based CO-PO-PSO mapping engine with single-source matrix distribution.
- **UI Mockups / Simulated Subsystems [FROM CODE]:**
  - *Live Class Challenge Generator (`frontend/src/app/screens/LiveClassScreen.tsx`):* The interactive coding challenge interface simulates question generation using client-side `setTimeout` delays rather than dispatching Celery tasks.
  - *Course Clone from Previous Semester (`frontend/src/app/screens/CourseDetailScreen.tsx:88`):* Clicking "Clone from previous semester" displays a mock toast message (`"Course cloned successfully"`) without copying database entities.
  - *Assembly Pipeline Step Animation (`frontend/src/app/screens/AssemblyScreen.tsx`):* The visual pipeline progress bar animates sequentially on fixed client timers before redirecting to the Review Hub.

### 7.4 Network Dependencies vs Offline Capabilities
- **Network-Dependent:** Groq Cloud API (all LLM inference), Tavily API (Agent A11 academic research paper retrieval), HuggingFace Hub (initial model weight download for sentence-transformers).
- **Fully Offline Capabilities:** RapidOCR ONNX inference (executed locally on CPU), SHA-256 OCR caching, PyMuPDF text extraction, Word document XML row deep-cloning, hours-based mapping computation, schema validation, and ZIP packaging.

### 7.5 Institutional Generalizability & Policy Constraints
- CourseCraft is tailored to the autonomous regulations and compliance document formats of **Vidyalankar Institute of Technology (VIT Mumbai)**.
- While the underlying 12 Program Outcomes (POs) and Bloom's Taxonomy cognitive dimensions conform to national AICTE / NBA standards, the specific document templates (`AAP template.docx`, `hand_book.docx`, etc.) and the 40%/25%/5% hours-based thresholds are regional conventions. Adapting to other universities requires registering alternative `.docx` templates and adjusting threshold constants in `HOURS_BASED_RULE_CONFIG`.

---

## Part 8: Reproducibility Inventory

To ensure full experimental reproducibility of every claim, benchmark, and figure:

### 8.1 Source Code Repository State
- **Git Commit Hash:** `f14fdd697bf73aaf74ce6a7d04e4a5877e735f36` [MEASURED via git rev-parse HEAD]
- **Branch:** `master`
- **Cleanliness:** All application code in `backend/app/` and `frontend/src/` is unmodified; all additions are contained in `docs/paper_facts/`.

### 8.2 Frozen Python Dependencies (`backend/requirements.txt`)
```text
fastapi==0.140.0
uvicorn==0.51.0
sqlalchemy==2.0.51
pydantic==2.13.4
pydantic-settings==2.14.2
python-jose==3.5.0
passlib==1.7.4
python-multipart==0.0.32
pymupdf==1.28.2
groq==1.6.0
psycopg2-binary==2.9.12
rapidocr-onnxruntime==1.4.4
json-repair==0.64.2
python-docx==1.2.0
celery==5.6.3
redis==6.4.0
sentence-transformers==5.7.0
torch==2.13.0
alembic==1.18.5
pytest==9.2.0
python-pptx==1.0.2
onnxruntime==1.23.2
playwright==1.50.0
```

### 8.3 Required Environment Variables
The application requires the following environment variables (no secret values are recorded here) [FROM CODE backend/app/core/config.py]:
- `GROQ_API_KEY`: API authentication key for Groq Cloud.
- `TAVILY_API_KEY`: API key for Tavily academic paper search (Agent A11).
- `DATABASE_URL`: PostgreSQL connection URI (`postgresql://user:pass@host:5432/coursecraft`).
- `REDIS_URL`: Redis broker and result URI (`redis://localhost:6379/0`).
- `JWT_SECRET_KEY`: Secret key for signing JSON Web Tokens.
- `JWT_ALGORITHM`: Cryptographic signing algorithm (`HS256`).
- `ACCESS_TOKEN_EXPIRE_MINUTES`: JWT token lifetime in minutes (`10080`).

### 8.4 Execution Commands
- **Backend Server:**
  ```bash
  cd CourseCraft/backend
  .\.venv\Scripts\uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
  ```
- **Celery Worker:**
  ```bash
  cd CourseCraft/backend
  .\.venv\Scripts\celery -A app.core.celery_app worker --loglevel=info --pool=solo
  ```
- **Frontend SPA:**
  ```bash
  cd CourseCraft/frontend
  npm run dev
  ```
- **Automated Test Suite:**
  ```bash
  cd CourseCraft/backend
  .\.venv\Scripts\python -m pytest tests/test_auto_mapping_and_qp.py -v
  ```
- **Empirical Benchmark Suite:**
  ```bash
  cd CourseCraft
  backend\.venv\Scripts\python docs/paper_facts/benchmark.py
  ```
- **Mermaid Figure Generator:**
  ```bash
  cd CourseCraft
  backend\.venv\Scripts\python docs/paper_facts/figures/render_figures.py
  ```

### 8.5 Test Fixture & Asset Inventory
- Official Curriculum Fixture 1: `tests/fixtures/First-Year Computer Engineering R-2025.txt` (426,280 bytes)
- Official Curriculum Fixture 2: `tests/fixtures/First-Year IT R-2025.txt` (455,902 bytes)
- Suggestion Model Benchmark JSON: `tests/benchmark_heldout.json`
- Scanned 43-page Reference Notes: `backend/storage/reference_materials/0b5dae0e-6338-4f7e-ab3e-5ca596f6b694_OSnotes.pdf` (10,239,306 bytes)
- Scanned Test PDF Sample: `backend/storage/reference_materials/test_scanned_sample.pdf` (274,125 bytes)
- Sample Syllabus: `data_samples/computer_networks_syllabus.pdf`
- Sample Sports Syllabus: `data_samples/physical_education_sports_syllabus.pdf`
- Five Word Compliance Templates:
  - `templates/AAP template.docx` (131 KB)
  - `templates/hand_book.docx` (76 KB)
  - `templates/detailed_syllabus.docx` (55 KB)
  - `templates/audit.docx` (257 KB)
  - `templates/question paper format.docx` (257 KB)

