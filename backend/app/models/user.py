import uuid

from sqlalchemy import Boolean, Column, DateTime, String, Integer, JSON, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func

from app.core.database import Base


class User(Base):
    __tablename__ = "users"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email = Column(String, unique=True, nullable=False, index=True)
    hashed_password = Column(String, nullable=False)
    full_name = Column(String, nullable=False)
    employee_id = Column(String, nullable=True)
    department = Column(String, nullable=True)
    program = Column(String, nullable=True)
    division = Column(String, nullable=True)
    university_name = Column(String, nullable=True, default="Vidyalankar Institute of Technology")
    office_hours = Column(String, nullable=True)
    roles = Column(JSON, nullable=False, default=lambda: ["faculty"])
    is_demo = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    token_version = Column(Integer, default=1, nullable=False, server_default="1")
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())