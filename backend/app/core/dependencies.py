"""
get_current_user — decodes the JWT for the user id ONLY, then does a real
DB lookup. This is the fix for the "default name" bug: if this function (or
the frontend) ever trusted name/email fields baked into the token instead of
re-reading the user row, stale/placeholder data is what you'd see after any
profile edit — or on first login if the token was issued before full_name
was set correctly.
"""

from fastapi import Depends, HTTPException
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import decode_token
from app.models.user import User

bearer_scheme = HTTPBearer()


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    try:
        payload = decode_token(credentials.credentials)
        if not payload:
            raise HTTPException(status_code=401, detail="Invalid or expired token")
        user_id = payload.get("sub")
        if not user_id:
            raise ValueError("token missing sub claim")
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid or expired token")

    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=401, detail="User not found")

    token_ver = payload.get("token_version")
    user_ver = getattr(user, "token_version", 1)
    if token_ver is not None and token_ver != user_ver:
        raise HTTPException(status_code=401, detail="Session expired. Please log in again with your new password.")

    return user
