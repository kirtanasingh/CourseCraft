"""
POST /register   -> creates the user with the full_name they actually typed,
                     returns a token + the real UserResponse (no placeholder)
POST /login       -> same: real UserResponse, not a decoded-token guess
GET  /me          -> always a fresh DB read by user_id — this is the one
                     source of truth the frontend should call to display
                     "who's logged in", never the JWT payload itself
PUT  /profile     -> update name/department/program
"""

import time
import threading
from collections import defaultdict
import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import select

from app.core.database import get_db
from app.core.security import hash_password, verify_password, create_access_token
from app.core.dependencies import get_current_user
from app.models.user import User
from app.services.analytics_service import log_activity_event
from app.schemas.auth import (
    RegisterRequest,
    LoginRequest,
    TokenResponse,
    UserResponse,
    ProfileUpdateRequest,
    PasswordChangeRequest,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])

@router.post("/register", response_model=TokenResponse, status_code=201)
def register(body: RegisterRequest, db: Session = Depends(get_db)):
    print(">>> REGISTER ENDPOINT HIT <<<")

    existing = db.execute(select(User).where(User.email == body.email)).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=409, detail="An account with this email already exists")

    user = User(
        id=uuid.uuid4(),
        email=body.email,
        hashed_password=hash_password(body.password),
        full_name=body.full_name,
        department=body.department,
        program=body.program,
        token_version=1,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    log_activity_event(
        db=db,
        user_id=user.id,
        event_type="register",
        metadata={"description": f"User account created ({user.email})"},
    )

    token = create_access_token(data={"sub": str(user.id), "token_version": user.token_version})

    return TokenResponse(access_token=token, user=UserResponse.model_validate(user))


@router.post("/login", response_model=TokenResponse)
def login(body: LoginRequest, db: Session = Depends(get_db)):
    user = db.execute(select(User).where(User.email == body.email)).scalar_one_or_none()
    if not user or not verify_password(body.password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Incorrect email or password")

    log_activity_event(
        db=db,
        user_id=user.id,
        event_type="login",
        metadata={"description": f"User logged in ({user.email})"},
    )

    token = create_access_token(data={"sub": str(user.id), "token_version": getattr(user, "token_version", 1)})
    return TokenResponse(access_token=token, user=UserResponse.model_validate(user))


@router.get("/me", response_model=UserResponse)
def get_me(user: User = Depends(get_current_user)):
    # get_current_user (see core/dependencies.py) does a fresh DB lookup by
    # id on every call — this endpoint can never return stale/placeholder data.
    return user


@router.put("/profile", response_model=UserResponse)
def update_profile(
    body: ProfileUpdateRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(user, field, value)
    db.commit()
    db.refresh(user)
    return user


_failed_password_attempts: dict[str, list[float]] = defaultdict(list)
_rate_limit_lock = threading.Lock()
_ATTEMPT_WINDOW_SECONDS = 900.0  # 15 minutes
_MAX_FAILED_ATTEMPTS = 5


def _check_and_record_failed_attempt(user_id: str, is_failed: bool):
    with _rate_limit_lock:
        now = time.time()
        # Clean expired attempts
        attempts = [t for t in _failed_password_attempts[user_id] if now - t < _ATTEMPT_WINDOW_SECONDS]
        _failed_password_attempts[user_id] = attempts
        if len(attempts) >= _MAX_FAILED_ATTEMPTS:
            raise HTTPException(
                status_code=429,
                detail="Too many failed password attempts. Please try again after 15 minutes."
            )
        if is_failed:
            _failed_password_attempts[user_id].append(now)


def _execute_password_change(body: PasswordChangeRequest, db: Session, user: User):
    user_id_str = str(user.id)
    _check_and_record_failed_attempt(user_id_str, is_failed=False)

    if not verify_password(body.current_password, user.hashed_password):
        _check_and_record_failed_attempt(user_id_str, is_failed=True)
        raise HTTPException(status_code=401, detail="Current password is incorrect")

    # Clear failed attempts on success
    with _rate_limit_lock:
        _failed_password_attempts.pop(user_id_str, None)

    user.hashed_password = hash_password(body.new_password)
    # Invalidate all prior sessions/tokens
    user.token_version = getattr(user, "token_version", 1) + 1
    db.commit()
    db.refresh(user)

    log_activity_event(
        db=db,
        user_id=user.id,
        event_type="security",
        metadata={"description": "Changed account password; invalidated active sessions"},
    )

    return {
        "status": "success",
        "message": "Password changed successfully. Please log in again with your new password.",
        "token_version": user.token_version,
    }


@router.post("/change-password")
def change_password_post(
    body: PasswordChangeRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return _execute_password_change(body, db, user)


@router.put("/profile/password")
def change_password_put(
    body: PasswordChangeRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return _execute_password_change(body, db, user)
