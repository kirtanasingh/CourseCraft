import re
import uuid
from typing import Optional
from pydantic import BaseModel, EmailStr, Field, field_validator

from app.schemas.enums import DepartmentCode

# Requirements: 8+ chars, at least one uppercase, one lowercase, one digit,
# one special character. Adjust the regex below if you want a different bar
# (e.g. drop the special-char requirement) — kept as one constant so the
# rule lives in exactly one place.
_PASSWORD_MIN_LENGTH = 8
_UPPERCASE_RE = re.compile(r"[A-Z]")
_LOWERCASE_RE = re.compile(r"[a-z]")
_DIGIT_RE = re.compile(r"\d")
_SPECIAL_RE = re.compile(r"[!@#$%^&*()_+\-=\[\]{};':\"\\|,.<>\/?]")

# Reject the most common weak passwords outright even if they'd technically
# pass the character-class checks (e.g. "Password1!" is depressingly common
# and satisfies every rule above).
_COMMON_WEAK_PASSWORDS = {
    "password", "password1", "password123", "12345678", "qwerty123",
    "letmein1", "welcome1", "admin123", "iloveyou1",
}


def validate_password_strength(password: str) -> str:
    if len(password) < _PASSWORD_MIN_LENGTH:
        raise ValueError(f"Password must be at least {_PASSWORD_MIN_LENGTH} characters long")
    if not _UPPERCASE_RE.search(password):
        raise ValueError("Password must contain at least one uppercase letter")
    if not _LOWERCASE_RE.search(password):
        raise ValueError("Password must contain at least one lowercase letter")
    if not _DIGIT_RE.search(password):
        raise ValueError("Password must contain at least one number")
    if not _SPECIAL_RE.search(password):
        raise ValueError("Password must contain at least one special character (e.g. ! @ # $ %)")
    if password.lower() in _COMMON_WEAK_PASSWORDS:
        raise ValueError("This password is too common — please choose a stronger one")
    return password


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8)
    full_name: str = Field(min_length=1)   # required — no default, no "User" fallback
    department: Optional[DepartmentCode] = None
    program: Optional[str] = None

    @field_validator("password")
    @classmethod
    def _check_password_strength(cls, v: str) -> str:
        return validate_password_strength(v)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    # Returning the user alongside the token means the frontend can render
    # the real name immediately after login/register without a second
    # round trip — and without ever needing to decode the JWT client-side.
    user: "UserResponse"


class UserResponse(BaseModel):
    id: uuid.UUID
    email: EmailStr
    full_name: str
    department: Optional[DepartmentCode] = None
    program: Optional[str] = None

    class Config:
        from_attributes = True


class ProfileUpdateRequest(BaseModel):
    full_name: Optional[str] = None
    department: Optional[DepartmentCode] = None
    program: Optional[str] = None


class PasswordChangeRequest(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8)

    @field_validator("new_password")
    @classmethod
    def _check_password_strength(cls, v: str) -> str:
        return validate_password_strength(v)


TokenResponse.model_rebuild()
