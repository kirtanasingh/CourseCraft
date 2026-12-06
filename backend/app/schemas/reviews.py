"""Pydantic schemas for Cluster Mentor review workflow & notifications (Phase B)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field


class ClusterMemberInput(BaseModel):
    user_id: Optional[uuid.UUID] = None
    email: Optional[str] = None
    role: Literal["faculty", "mentor"] = "mentor"


class ClusterCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    department: Optional[str] = None
    description: Optional[str] = None


class UserMini(BaseModel):
    id: uuid.UUID
    full_name: str
    email: str


class ClusterSubjectOut(BaseModel):
    id: uuid.UUID
    department: str
    subject_prefix: str
    subject_title: Optional[str] = None
    cluster_id: uuid.UUID


class ClusterSubjectMoveRequest(BaseModel):
    subject_prefix: str = Field(min_length=2, max_length=40)
    target_cluster_id: uuid.UUID
    subject_title: Optional[str] = None
    department: Optional[str] = None


class ClusterResolveResponse(BaseModel):
    cluster_id: Optional[uuid.UUID] = None
    cluster_name: str = "Unassigned"
    assigned: bool = False
    is_unassigned: bool = True
    subject_prefix: str = ""
    department: str = "Information Technology"


class ClusterResponse(BaseModel):
    id: uuid.UUID
    name: str
    department: Optional[str] = None
    description: Optional[str] = None
    mentors: List[UserMini] = Field(default_factory=list)
    faculty: List[UserMini] = Field(default_factory=list)
    subjects: List[ClusterSubjectOut] = Field(default_factory=list)


class ReviewSubmitRequest(BaseModel):
    course_id: uuid.UUID
    document_type: Optional[str] = None
    document_types: Optional[List[str]] = None
    cluster_id: uuid.UUID
    mentor_id: uuid.UUID


class ReviewReplyRequest(BaseModel):
    comment_id: uuid.UUID
    faculty_reply: str = Field(min_length=1)
    resolve: bool = True


class ReviewCommentCreateRequest(BaseModel):
    section_key: str = Field(min_length=1)
    kind: Literal["suggestion", "improvement", "required_change"] = "suggestion"
    text: str = Field(min_length=1)


class ReviewRateRequest(BaseModel):
    rating: Optional[int] = Field(default=None, ge=1, le=5)
    rubric_scores: Optional[Dict[str, int]] = None
    comment: Optional[str] = None


class ReviewRequestChangesRequest(BaseModel):
    overall_feedback: str = Field(min_length=3)
    rating: Optional[int] = Field(default=None, ge=1, le=5)
    rubric_scores: Optional[Dict[str, int]] = None


class ReviewApproveRequest(BaseModel):
    overall_feedback: Optional[str] = None
    rating: Optional[int] = Field(default=None, ge=1, le=5)
    rubric_scores: Optional[Dict[str, int]] = None


class ReviewCommentOut(BaseModel):
    id: uuid.UUID
    submission_id: uuid.UUID
    section_key: str
    author_id: uuid.UUID
    author_name: str
    kind: str
    text: str
    resolved: bool
    faculty_reply: Optional[str] = None
    resolved_at: Optional[datetime] = None
    created_at: datetime


class ReviewEventOut(BaseModel):
    id: uuid.UUID
    submission_id: uuid.UUID
    actor_id: uuid.UUID
    actor_name: str
    event: str
    payload: Dict[str, Any] = Field(default_factory=dict)
    at: datetime


class ReviewSubmissionSummaryOut(BaseModel):
    id: uuid.UUID
    course_id: uuid.UUID
    course_name: str
    course_code: Optional[str] = None
    document_type: str
    document_label: str
    version_no: int
    cluster_id: uuid.UUID
    cluster_name: str
    faculty_id: uuid.UUID
    faculty_name: str
    mentor_id: uuid.UUID
    mentor_name: str
    status: str
    rating: Optional[int] = None
    rubric_scores: Optional[Dict[str, int]] = None
    overall_feedback: Optional[str] = None
    submitted_at: datetime
    decided_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    previous_submission_id: Optional[uuid.UUID] = None
    unresolved_comment_count: int = 0


class NotificationOut(BaseModel):
    id: uuid.UUID
    submission_id: Optional[uuid.UUID] = None
    title: str
    description: str
    variant: str
    link: Optional[str] = None
    read: bool
    created_at: datetime
