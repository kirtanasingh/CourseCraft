# Import every model so SQLAlchemy can resolve foreign keys between them
# in any process (uvicorn, Celery, scripts), not just where each is used.
from app.models import (  # noqa: F401
    user,
    course,
    document_chunk,
    generation_job,
    section_version,
    aap_section,
    detailed_syllabus,
    question_paper,
    activity_event,
    review,
    assignment,
)