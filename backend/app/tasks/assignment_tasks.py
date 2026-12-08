"""Celery task wrapper for Assignment Generator Phase 2 jobs."""

from __future__ import annotations

from app.core.celery_app import celery_app


@celery_app.task(name="app.tasks.assignment_tasks.run_assignment_phase2_task")
def run_assignment_phase2_task(
    batch_id: str,
    mode: str,
    job_id: str,
    division_index: int | None = None,
) -> dict:
    from app.services.assignment_job_service import execute_assignment_job_sync

    info = execute_assignment_job_sync(
        batch_id,
        mode=mode,
        job_id=job_id,
        dispatched_via_celery=True,
        division_index=division_index,
    )
    return info.to_dict()
