"""
SectionVersion — every save (agent-generated or faculty-edited) of an
AAP section gets a snapshot row here, so faculty can view history and
restore an older version.
"""

import uuid
from datetime import datetime

from sqlalchemy import Column, String, Integer, ForeignKey, DateTime, JSON
from sqlalchemy.dialects.postgresql import UUID

from app.core.database import Base


class SectionVersion(Base):
    __tablename__ = "section_versions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    section_id = Column(UUID(as_uuid=True), ForeignKey("aap_sections.id", ondelete="CASCADE"), nullable=False, index=True)

    version_number = Column(Integer, nullable=False)
    content = Column(JSON, nullable=False)

    # "agent_generated" | "faculty_edit" | "agent_regenerated" | "restored"
    edit_type = Column(String, nullable=False)
    edited_by = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow)
