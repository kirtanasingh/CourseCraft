from typing import Any, Dict, List, Optional
from pydantic import BaseModel


class KpiMetric(BaseModel):
    label: str
    value: str
    sub: str
    sub_color: str
    icon_type: str


class CoCoverageItem(BaseModel):
    co: str
    pct: int


class BloomDistributionItem(BaseModel):
    level: str
    label: str
    count: int


class ActivityEventItem(BaseModel):
    id: str
    event_type: str
    description: str
    timestamp: str
    status: str
    course_id: Optional[str] = None


class QualityReportSection(BaseModel):
    strengths: List[str]
    improvements: List[str]
    recommendations: List[str]


class AnalyticsDashboardResponse(BaseModel):
    empty: bool
    total_courses: int
    total_aaps: int
    nba_pass_rate: str
    avg_co_coverage: str
    quality_score: str
    hours_saved: int
    traditional_hours: int
    coursecraft_hours: int
    kpis: List[KpiMetric]
    co_data: List[CoCoverageItem]
    bloom_data: List[BloomDistributionItem]
    quality_report: QualityReportSection
    recent_activity: List[ActivityEventItem]
