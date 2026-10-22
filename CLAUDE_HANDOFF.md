# CourseCraft change summary for Claude

## Goal

Make the Groq-backed AAP pipeline reliable, quota-aware, observable, and
resumable while the user navigates the frontend.

## Backend changes

- `backend/app/agents/base.py`
  - Replaced the incorrect OpenRouter-configured client with the Groq SDK and
    `GROQ_API_KEY`.
  - Added one process-wide request/token limiter shared by every generation
    agent and document validation call.
  - Added prompt/output caps, bounded retries, Retry-After support, and local
    JSON extraction/repair.
  - Disabled brittle Groq `json_object` server validation by default. Groq was
    returning `json_validate_failed` 400s before the application could retry.

- `backend/app/core/config.py` and `backend/.env.example`
  - Added configurable `GROQ_*` settings:
    - `GROQ_MODEL=openai/gpt-oss-20b`
    - `GROQ_REQUESTS_PER_MINUTE=20`
    - `GROQ_TOKENS_PER_MINUTE=7000`
    - `GROQ_MAX_INPUT_CHARS=9000`
    - `GROQ_MAX_COMPLETION_TOKENS=1800`
    - `GROQ_MAX_RETRIES=2`
    - `GROQ_USE_SERVER_JSON_MODE=false`

- `backend/app/services/document_validation_service.py`
  - Uses the shared Groq gateway, so upload validation cannot bypass quota
    controls.

- Agent modules (`generation_agents.py`, `parser_agents.py`,
  `search_agents.py`, `compliance_agent.py`)
  - Use the configured Groq model consistently.
  - A5 CO–PO/PSO mapping has a deterministic, reviewable fallback if Groq
    returns an API error or malformed mapping shape, preventing this layer
    from stopping the job.

- `backend/app/services/orchestrator.py`
  - Marks every agent in a stage as `running` before dispatching it, then
    persists `complete` or `failed` states as futures resolve.

- `backend/app/api/routes/generate.py`
  - Added authenticated JSON `GET /api/generate/status/{job_id}` for live UI
    polling.
  - `POST /api/generate/{course_id}` now reuses a queued/running job for that
    course instead of creating a duplicate pipeline on refresh/back navigation.

## Frontend changes

- `frontend/src/app/lib/api.ts`
  - Added generation-status API support.
  - Persists active job IDs per course in localStorage.

- `frontend/src/app/screens/ProcessingScreen.tsx`
  - Stores the job ID after starting/resuming generation and passes it to the
    Agents route.

- `frontend/src/app/screens/AgentsScreen.tsx`
  - Rebuilt as a 17-agent, four-layer live dashboard.
  - Polls status every 1.5 seconds with the normal bearer-authenticated fetch.
  - Shows total percentage, per-agent pending/running/completed/failed cards,
    animated running state, and the backend failure reason.
  - Can resume the current course's saved job even if the `job` query
    parameter is missing.

## Operational notes

- Start API, Celery worker, and Vite frontend in separate terminals.
- Navigation/refresh does not cancel Celery: work is persisted in Postgres and
  the worker continues independently.
- A new generation should be started only after restarting API and worker to
  load these changes.
- The frontend production build was verified successfully after the live
  dashboard changes.
