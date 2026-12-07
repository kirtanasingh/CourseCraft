from dotenv import load_dotenv
load_dotenv()

import os
import ssl
from celery import Celery

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")

celery_app = Celery(
    "course_craft",
    broker=REDIS_URL,
    backend=REDIS_URL,
)

# Enable TLS for Upstash Redis (rediss://)
if REDIS_URL.startswith("rediss://"):
    celery_app.conf.broker_use_ssl = {
        "ssl_cert_reqs": ssl.CERT_NONE,
    }
    celery_app.conf.redis_backend_use_ssl = {
        "ssl_cert_reqs": ssl.CERT_NONE,
    }

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_time_limit=15 * 60,
    task_soft_time_limit=12 * 60,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    broker_transport_options={"visibility_timeout": 900},
)

celery_app.autodiscover_tasks(["app.tasks"])
import app.tasks.generation_tasks
import app.tasks.assignment_tasks