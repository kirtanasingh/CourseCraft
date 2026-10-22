from typing import Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user, get_db
from app.models.user import User
from app.schemas.analytics import AnalyticsDashboardResponse
from app.services.analytics_service import get_user_analytics_dashboard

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
