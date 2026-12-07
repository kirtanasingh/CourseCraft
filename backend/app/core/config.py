from pathlib import Path
from pydantic_settings import BaseSettings
from app.core.paths import UPLOADS_DIR


class Settings(BaseSettings):
    DATABASE_URL: str
    GROQ_API_KEY: str = ""
    JWT_SECRET: str = "change-this-local-development-secret"
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 10080
    SUPABASE_URL: str = ""
    SUPABASE_KEY: str = ""
    FRONTEND_ORIGINS: str = "http://localhost:5173"
    UPLOAD_DIR: str = str(UPLOADS_DIR)
    MAX_UPLOAD_SIZE_MB: int = 15
    TAVILY_API_KEY: str = ""
    TAVILY_MAX_CALLS_PER_RUN: int = 25
    REDIS_URL: str = ""
    # Groq controls.  Keep the defaults below the smallest developer-plan
    # limits; raise them only after checking the limits for this API project.
    GROQ_MODEL: str = "openai/gpt-oss-20b"
    GROQ_REQUESTS_PER_MINUTE: int = 20
    GROQ_TOKENS_PER_MINUTE: int = 7000
    GROQ_MAX_INPUT_CHARS: int = 9000
    # Nested syllabus and CO-to-PO mapping JSON can be fairly large. The
    # shared TPM limiter queues parallel calls when necessary, rather than
    # exceeding the API-project token budget.
    GROQ_MAX_COMPLETION_TOKENS: int = 1800
    GROQ_MAX_RETRIES: int = 2
    GROQ_USE_SERVER_JSON_MODE: bool = True
    RECENT_YEARS: int = 7

    class Config:
        env_file = [".env", "backend/.env", str(Path(__file__).resolve().parent.parent.parent / ".env")]


settings = Settings()
