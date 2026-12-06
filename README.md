# CourseCraft

**CourseCraft** is an AI-assisted academic documentation and review workspace built for Vidyalankar Institute of Technology (VIT Mumbai) Autonomous (R2023/R2024 NEP) courses. It scans official Programme Structure PDFs, builds and validates Detailed Syllabi, executes a grounded 17-agent pipeline for the 12-section Academic Activity Plan (AAP), generates Lecture Handbooks with synced Table of Contents page numbers, produces Exam-Grounded Question Papers & Audit sheets, and coordinates Department Cluster Mentor reviews.

---

## Architecture Overview

```mermaid
flowchart LR
    UI["React + Vite Frontend\n(Dashboard, Studios, Review Hub,\nSend for Review, Mentor Portal)"]
    API["FastAPI Backend\n(REST + JWT Auth + Rate/Upload Guards)"]
    WORKER["Celery Worker\n(Upstash Redis Broker)"]
    DB["PostgreSQL + pgvector\n(Courses, Sections, Clusters,\nReviews, Question Papers)"]
    SCAN["Programme Structure Scanner\n(pdfplumber Fact Extraction)"]
    AGENTS["17-Agent AAP Pipeline\n(Groq LLM + Curated Resource Registry\n+ External Verifiers)"]
    DOCX["DOCX Export Engine\n(AAP, Handbook, Detailed Syllabus,\nAudit, Question Paper + ZIP)"]

    UI <-->|HTTPS JSON| API
    API -->|Enqueue Long Jobs| WORKER
    API <--> DB
    WORKER <--> DB
    API --> SCAN
    WORKER --> AGENTS
    API --> AGENTS
    API --> DOCX
```

---

## Prerequisites

- **Python** `3.11+` (verified on Python `3.13.1`)
- **Node.js** `20+` and `npm` (verified on Node `v24.18.0`)
- **PostgreSQL** with `pgvector` extension enabled (`CREATE EXTENSION IF NOT EXISTS vector;`)
- **Redis** (or TLS Upstash Redis) when running background Celery workers (`USE_CELERY_WORKER=1`)
- **Microsoft Word** (Windows COM automation for Handbook TOC pagination & DOCX-to-PDF rendering; LibreOffice `soffice` on Linux when installed)

---

## Clean-Room Setup

### 1. Environment Configuration

Copy `backend/.env.example` to `backend/.env` and supply your database, JWT secret, Redis, and API credentials (never commit `backend/.env`):

```powershell
Copy-Item backend\.env.example backend\.env
```

### 2. Backend Dependencies & Database Migrations

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# Run Alembic migrations from scratch (0001 -> head)
alembic upgrade head

# Seed idempotent demo clusters, demo accounts, and sample courses (optional)
python -m app.services.demo_seed seed
```

*(To remove demo seed data later without affecting user courses: `python -m app.services.demo_seed remove`.)*

### 3. Frontend Dependencies

```powershell
cd frontend
npm ci
```

---

## Running Locally

Start each component in its own terminal:

**Backend API (FastAPI + Uvicorn):**
```powershell
cd backend
.\.venv\Scripts\uvicorn.exe main:app --host 127.0.0.1 --port 8000
```

**Optional Celery Worker (when `USE_CELERY_WORKER=1`):**
```powershell
cd backend
.\.venv\Scripts\celery.exe -A app.core.celery_app worker --pool=solo -l info
```

**Frontend Dev Server (Vite):**
```powershell
cd frontend
npm run dev
```

*(Optionally set `VITE_API_URL=http://127.0.0.1:8000` if targeting a non-default backend port.)*

---

## Demo Accounts (Seeded by `demo_seed.py`)

| Role | Name | Email | Password |
| :--- | :--- | :--- | :--- |
| Faculty | Prof. Meera Iyer | `meera.iyer@vit.edu` | `CourseCraftDemo@2026` |
| Faculty + Cluster Mentor | Dr. Anil Deshpande | `anil.deshpande@vit.edu` | `CourseCraftDemo@2026` |
| Cluster Mentor Only | Dr. Kavita Rao | `kavita.rao@vit.edu` | `CourseCraftDemo@2026` |

---

## Running Verification & Builds

**Frontend Type-Check & Production Build:**
```powershell
cd frontend
npx tsc --noEmit
npm run build
```

**Backend Test Suites (isolated test schema — never runs on `public`):**
```powershell
cd backend
$env:COURSECRAFT_TESTING = "1"
$env:TEST_SCHEMA = "coursecraft_test"
python -m pytest tests/test_phase1_programme_structure.py tests/test_auth_password.py tests/test_withdraw_and_subject_clusters.py -q
```

---

## Known Limitations

- **Handbook TOC & DOCX Rendering Engine:** Real TOC page numbering and DOCX-to-PDF visual verification use Microsoft Word COM automation on Windows when LibreOffice (`soffice`) is not installed.
- **Celery Hard-Kill Window:** Celery configures `task_acks_late=True`, `task_reject_on_worker_lost=True`, and `visibility_timeout=900`; if a worker process is terminated abruptly (`SIGKILL`) mid-task, the unacknowledged job remains `running` until `visibility_timeout` (900s) elapses or re-trigger.
- **Offline / Network-Disabled Mode:** Setting `COURSECRAFT_ALLOW_NETWORK=0` falls back cleanly to `backend/app/data/resource_registry.json`, leaving live Layer-3 external web discovery intentionally degraded.
- **Frontend Tooling:** `frontend/package.json` defines `dev` and `build` scripts (`vite`); no standalone `lint` or `test` script is configured.
