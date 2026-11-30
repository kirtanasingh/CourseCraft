from dotenv import load_dotenv
load_dotenv()
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.api.routes import auth, courses, upload, generate, sections, question_paper, analytics
from app.core.database import Base, engine
from app.core.config import settings
# Import models so SQLAlchemy registers them before create_all runs.
from app.models import aap_section, course, generation_job, user, document_chunk, section_version, question_paper as qp_models, activity_event  # noqa: F401

from sqlalchemy import text

Base.metadata.create_all(bind=engine)
with engine.connect() as conn:
    try:
        conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS token_version INTEGER NOT NULL DEFAULT 1;"))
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

app.add_middleware(
	CORSMiddleware,
	allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
	allow_origins=frontend_origins,
	allow_credentials=True,
	allow_methods=["*"],
	allow_headers=["*"],
	expose_headers=["Content-Disposition"],
)
app.include_router(auth.router)
app.include_router(courses.router, prefix="/api")
app.include_router(upload.router, prefix="/api")
app.include_router(generate.router, prefix="/api")
app.include_router(sections.router, prefix="/api")
app.include_router(question_paper.router, prefix="/api")
app.include_router(question_paper.papers_router, prefix="/api")
app.include_router(analytics.router, prefix="/api")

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
