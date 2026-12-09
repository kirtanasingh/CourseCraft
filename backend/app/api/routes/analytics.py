from typing import Any, Dict, Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user, get_db
from app.models.user import User
from app.schemas.analytics import AnalyticsDashboardResponse
from app.services.analytics_service import get_user_analytics_dashboard
from app.services.analytics_workspace_service import get_analytics_workspace

router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.get("/dashboard", response_model=AnalyticsDashboardResponse)
def get_analytics_dashboard(
    date_range: Optional[str] = Query(default="This Semester", alias="range"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Returns aggregated real-time analytics scoped exclusively to the authenticated user."""
    return get_user_analytics_dashboard(
        db=db,
        user_id=current_user.id,
        date_range=date_range or "This Semester",
    )


@router.get("/workspace")
def get_analytics_workspace_endpoint(
    course_id: Optional[str] = Query(default=None),
    semester: Optional[str] = Query(default=None),
    doc_type: Optional[str] = Query(default="all"),
    scope: Optional[str] = Query(default="faculty"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Dict[str, Any]:
    """Read-only, RBAC-scoped visual analytics endpoint backed by computed CourseCraft artifacts."""
    return get_analytics_workspace(
        db=db,
        user=current_user,
        course_id=course_id,
        semester=semester,
        doc_type=doc_type or "all",
        scope=scope or "faculty",
    )
