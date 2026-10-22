# Course Craft backend — Phase 1

## Included workflow

1. Faculty registration and JWT login.
2. Authenticated course creation with syllabus and marking-scheme PDFs.
3. Text extraction from both PDFs (text-based PDFs only).
4. A1 syllabus parsing, A4 Course Outcome generation, and A6 lesson-plan generation.

The three agents use Groq when `GROQ_API_KEY` is configured. Without it, deterministic local generation keeps the complete workflow usable for development and testing.

## Local start

```powershell
cd backend
Copy-Item .env.example .env
venv\Scripts\python.exe -m pip install -r requirements.txt
venv\Scripts\uvicorn main:app --reload --port 8000
```

Use `DATABASE_URL=sqlite:///./coursecraft.db` for local development. For production, provide a real Supabase/Postgres URL and a strong `JWT_SECRET`. Set `FRONTEND_ORIGINS` to the deployed frontend URL (comma-separated if needed).

## Required environment values

- Phase 1: `DATABASE_URL`, `JWT_SECRET`, `FRONTEND_ORIGINS`
- AI quality via Groq: `GROQ_API_KEY`. The backend shares one request/token
  budget across document validation and every generation agent. The safe
  defaults are in `.env.example`; tune the `GROQ_*` limit values only to the
  limits displayed in your Groq project dashboard.
- Later storage/background-job stages: Supabase Storage and Redis configuration
