# Course Craft backend — Phase 1

## Included workflow

1. Faculty registration and JWT login.
2. Authenticated course creation with syllabus and marking-scheme PDFs.
3. Text extraction from both PDFs (text-based PDFs only).
4. A1 syllabus parsing, A4 Course Outcome generation, and A6 lesson-plan generation.

The three agents use Groq when `GROQ_API_KEY` is configured. Without it, deterministic local generation keeps the complete workflow usable for development and testing.

## Local start

### Demo / stable mode (recommended — no auto-reload restarts)

Start the API, Celery worker, and Vite frontend in separate terminals:

```powershell
# Terminal 1 — FastAPI backend (recommended for demos & testing)
cd CourseCraft\backend
Copy-Item .env.example .env   # if .env does not exist yet
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\uvicorn.exe main:app --host 127.0.0.1 --port 8000

# Terminal 2 — Celery worker (required for AI Agent Pipeline generation)
cd CourseCraft\backend
.\venv\Scripts\celery.exe -A app.core.celery_app worker --loglevel=info --pool=solo

# Terminal 3 — Vite frontend
cd CourseCraft\frontend
npm run dev
```

### Development auto-reload mode

Runtime uploads, exports, OCR/verification caches, and logs are stored outside `backend/` in `CourseCraft/runtime_data/` (configurable via `COURSECRAFT_DATA_DIR`), so they do not trigger restarts. When using `--reload`, scope the watcher to `app/` and exclude runtime/venv folders:

```powershell
cd CourseCraft\backend
.\venv\Scripts\uvicorn.exe main:app --reload --reload-dir app --reload-exclude "storage/*" --reload-exclude "uploads/*" --reload-exclude "venv/*" --reload-exclude ".venv/*" --host 127.0.0.1 --port 8000
```

Use `DATABASE_URL=sqlite:///./coursecraft.db` for local development. For production, provide a real Supabase/Postgres URL and a strong `JWT_SECRET`. Set `FRONTEND_ORIGINS` to the deployed frontend URL (comma-separated if needed).

## Required environment values

- Phase 1: `DATABASE_URL`, `JWT_SECRET`, `FRONTEND_ORIGINS`
- AI quality via Groq: `GROQ_API_KEY`. The backend shares one request/token
  budget across document validation and every generation agent. The safe
  defaults are in `.env.example`; tune the `GROQ_*` limit values only to the
  limits displayed in your Groq project dashboard.
- Later storage/background-job stages: Supabase Storage and Redis configuration
