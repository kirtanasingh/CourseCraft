from dotenv import load_dotenv
load_dotenv()
import contextvars
import logging
import re
import time
import uuid
from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from app.api.routes import auth, courses, upload, generate, sections, question_paper, analytics, structure, detailed_syllabus, reviews, assignments
from app.core.database import Base, engine
from app.core.config import settings
# Import models so SQLAlchemy registers them before create_all runs.
from app.models import aap_section, course, generation_job, user, document_chunk, section_version, question_paper as qp_models, detailed_syllabus as ds_models, activity_event, review as review_models, assignment as assignment_models  # noqa: F401

from sqlalchemy import event, text

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
req_logger = logging.getLogger("coursecraft.http")

# Store a mutable single-element list so mutations inside FastAPI's sync-endpoint
# worker thread are visible back in the async timing middleware.
_sql_query_counter: contextvars.ContextVar[list[int] | None] = contextvars.ContextVar(
    "sql_query_counter", default=None
)


@event.listens_for(engine, "before_cursor_execute")
def _count_sql_queries(conn, cursor, statement, parameters, context, executemany):
    counter = _sql_query_counter.get()
    if counter is not None:
        counter[0] += 1

Base.metadata.create_all(bind=engine)
with engine.connect() as conn:
    try:
        conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS token_version INTEGER NOT NULL DEFAULT 1;"))
        conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS roles JSON NOT NULL DEFAULT '[\"faculty\"]';"))
        conn.execute(text("ALTER TABLE courses ADD COLUMN IF NOT EXISTS cluster_id UUID REFERENCES clusters(id) ON DELETE SET NULL;"))
        conn.commit()
    except Exception as e:
        print(f"Migration notice: {e}")
    try:
        conn.execute(text("ALTER TABLE aap_sections ADD COLUMN IF NOT EXISTS document_type VARCHAR(50) DEFAULT 'aap';"))
        conn.execute(text("UPDATE aap_sections SET document_type = 'aap' WHERE document_type IS NULL;"))
        conn.commit()
    except Exception as e:
        pass
    try:
        conn.execute(text("ALTER TABLE reference_materials ADD COLUMN IF NOT EXISTS session_id VARCHAR;"))
        conn.execute(text("ALTER TABLE reference_materials ADD COLUMN IF NOT EXISTS scanned_pages JSON DEFAULT '[]';"))
        conn.execute(text("ALTER TABLE reference_materials ADD COLUMN IF NOT EXISTS analysis_metadata JSON DEFAULT '{}';"))
        conn.commit()
    except Exception as e:
        pass
    try:
        conn.execute(text("ALTER TABLE question_papers ADD COLUMN IF NOT EXISTS user_id UUID REFERENCES users(id);"))
        conn.execute(text("ALTER TABLE question_papers ADD COLUMN IF NOT EXISTS title VARCHAR;"))
        conn.execute(text("ALTER TABLE question_papers ADD COLUMN IF NOT EXISTS version INTEGER DEFAULT 1;"))
        conn.execute(text("ALTER TABLE question_papers ADD COLUMN IF NOT EXISTS source_files JSON DEFAULT '[]';"))
        conn.execute(text("""
            UPDATE question_papers qp
            SET user_id = c.user_id
            FROM courses c
            WHERE qp.course_id = c.id AND qp.user_id IS NULL;
        """))
        conn.commit()
    except Exception as e:
        print(f"Question papers migration notice: {e}")

    try:
        conn.execute(text("ALTER TABLE assignment_batches ADD COLUMN IF NOT EXISTS error_code VARCHAR(64);"))
        conn.execute(text("ALTER TABLE assignment_batches ADD COLUMN IF NOT EXISTS user_message TEXT;"))
        conn.execute(text("ALTER TABLE assignment_batches ADD COLUMN IF NOT EXISTS technical_detail TEXT;"))
        conn.commit()
    except Exception as e:
        print(f"Assignment batches migration notice: {e}")

    # Performance indexes for Review Hub, Generation polling, and Question Paper Studio
    _index_statements = [
        "CREATE INDEX IF NOT EXISTS ix_aap_sections_course_doc ON aap_sections (course_id, document_type);",
        "CREATE INDEX IF NOT EXISTS ix_generation_jobs_course_created ON generation_jobs (course_id, created_at DESC);",
        "CREATE INDEX IF NOT EXISTS ix_question_papers_course_exam_ver ON question_papers (course_id, exam_type, version DESC);",
        "CREATE INDEX IF NOT EXISTS ix_qp_drafts_course_user ON question_paper_workflow_drafts (course_id, user_id);",
        "CREATE INDEX IF NOT EXISTS ix_ref_materials_course_session ON reference_materials (course_id, session_id);",
        "CREATE INDEX IF NOT EXISTS ix_doc_chunks_course_source ON document_chunks (course_id, source_type);",
        "CREATE INDEX IF NOT EXISTS ix_courses_user_id ON courses (user_id);",
    ]
    for stmt in _index_statements:
        try:
            conn.execute(text(stmt))
            conn.commit()
        except Exception as idx_err:
            conn.rollback()
            print(f"Index migration notice ({stmt[:45]}...): {idx_err}")



print("===== RUNNING THIS MAIN.PY =====")
app = FastAPI(title="Course Craft API", version="1.0.0")

frontend_origins = [origin.strip() for origin in settings.FRONTEND_ORIGINS.split(",") if origin.strip()]
for origin in list(frontend_origins):
	if origin.startswith("http://localhost:"):
		frontend_origins.append(origin.replace("http://localhost:", "http://127.0.0.1:"))
	if origin.startswith("http://127.0.0.1:"):
		frontend_origins.append(origin.replace("http://127.0.0.1:", "http://localhost:"))

for port in ("5173", "5174"):
	frontend_origins.append(f"http://localhost:{port}")
	frontend_origins.append(f"http://127.0.0.1:{port}")

_CORS_ORIGIN_RE = re.compile(r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$")


def _apply_cors_headers(request: Request, response: JSONResponse) -> JSONResponse:
	"""Attach CORS headers to error responses so browser fetch() always reads
	the real JSON error body instead of masking 500s as 'Failed to fetch'."""
	origin = request.headers.get("origin")
	if origin and (origin in frontend_origins or _CORS_ORIGIN_RE.match(origin)):
		response.headers["Access-Control-Allow-Origin"] = origin
		response.headers["Access-Control-Allow-Credentials"] = "true"
		response.headers["Access-Control-Expose-Headers"] = "Content-Disposition, X-Error-Id"
		existing_vary = response.headers.get("Vary", "")
		if "Origin" not in existing_vary:
			response.headers["Vary"] = f"{existing_vary}, Origin".strip(", ")
	return response


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
	error_id = uuid.uuid4().hex[:10]
	if exc.status_code >= 500:
		req_logger.error(
			"[HTTP_%d] error_id=%s %s %s detail=%s",
			exc.status_code, error_id, request.method, request.url.path, exc.detail,
		)
	resp = JSONResponse(
		status_code=exc.status_code,
		content={"detail": exc.detail, "error_id": error_id},
		headers={"X-Error-Id": error_id},
	)
	return _apply_cors_headers(request, resp)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
	error_id = uuid.uuid4().hex[:10]
	safe_errors = jsonable_encoder(
		exc.errors(),
		custom_encoder={Exception: lambda e: str(e)},
	)
	resp = JSONResponse(
		status_code=422,
		content={"detail": safe_errors, "error_id": error_id},
		headers={"X-Error-Id": error_id},
	)
	return _apply_cors_headers(request, resp)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
	error_id = uuid.uuid4().hex[:10]
	req_logger.exception(
		"[UNHANDLED_500] error_id=%s %s %s: %s: %s",
		error_id, request.method, request.url.path, type(exc).__name__, exc,
	)
	resp = JSONResponse(
		status_code=500,
		content={
			"detail": f"Internal server error ({type(exc).__name__}). Reference error_id={error_id} in server logs.",
			"error_id": error_id,
		},
		headers={"X-Error-Id": error_id},
	)
	return _apply_cors_headers(request, resp)


app.add_middleware(
	CORSMiddleware,
	allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
	allow_origins=frontend_origins,
	allow_credentials=True,
	allow_methods=["*"],
	allow_headers=["*"],
	expose_headers=["Content-Disposition", "X-Error-Id"],
)


@app.middleware("http")
async def request_timing_middleware(request: Request, call_next):
	start = time.perf_counter()
	counter = [0]
	token = _sql_query_counter.set(counter)
	method = request.method
	path = request.url.path
	if request.url.query:
		path = f"{path}?{request.url.query}"
	try:
		response = await call_next(request)
	except Exception as exc:
		elapsed_ms = (time.perf_counter() - start) * 1000.0
		queries = counter[0]
		_sql_query_counter.reset(token)
		error_id = uuid.uuid4().hex[:10]
		req_logger.exception(
			"[REQ_ERR] error_id=%s %s %s status=500 duration=%.1fms sql_queries=%d",
			error_id, method, path, elapsed_ms, queries,
		)
		resp = JSONResponse(
			status_code=500,
			content={
				"detail": f"Internal server error ({type(exc).__name__}). Reference error_id={error_id} in server logs.",
				"error_id": error_id,
			},
			headers={"X-Error-Id": error_id},
		)
		return _apply_cors_headers(request, resp)

	elapsed_ms = (time.perf_counter() - start) * 1000.0
	queries = counter[0]
	_sql_query_counter.reset(token)

	size_bytes = 0
	cl = response.headers.get("content-length")
	if cl and cl.isdigit():
		size_bytes = int(cl)
	elif hasattr(response, "body") and isinstance(response.body, (bytes, bytearray)):
		size_bytes = len(response.body)
	size_kb = size_bytes / 1024.0

	if elapsed_ms >= 2000.0:
		req_logger.warning(
			"[SLOW_REQ] %s %s status=%d duration=%.1fms size=%.2fKB sql_queries=%d",
			method, path, response.status_code, elapsed_ms, size_kb, queries,
		)
	else:
		req_logger.info(
			"[REQ] %s %s status=%d duration=%.1fms size=%.2fKB sql_queries=%d",
			method, path, response.status_code, elapsed_ms, size_kb, queries,
		)
	return response
app.include_router(auth.router)
app.include_router(courses.router, prefix="/api")
app.include_router(upload.router, prefix="/api")
app.include_router(generate.router, prefix="/api")
app.include_router(sections.router, prefix="/api")
app.include_router(question_paper.router, prefix="/api")
app.include_router(question_paper.papers_router, prefix="/api")
app.include_router(analytics.router, prefix="/api")
app.include_router(structure.router, prefix="/api")
app.include_router(detailed_syllabus.router, prefix="/api")
app.include_router(reviews.router, prefix="/api")
app.include_router(reviews.router, include_in_schema=False)
app.include_router(assignments.router, prefix="/api")

@app.get("/")
def root():
        return {"message": "Course Craft API is running"}

@app.get("/health")
def health():
        return {"status": "ok"}

@app.on_event("startup")
def startup_prewarm():
    import threading
    def _prewarm():
        try:
            from app.services.rag_service import _get_embedder
            _get_embedder()
            print("[Startup] SentenceTransformer embedder pre-warmed successfully.")
        except Exception as e:
            print(f"[Startup] Embedder pre-warm notice: {e}")
    threading.Thread(target=_prewarm, daemon=True).start()
