from fastapi import Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.models.user import User


def require_worker_api_key(x_worker_api_key: str | None = Header(default=None)) -> None:
    if not settings.worker_api_key or x_worker_api_key != settings.worker_api_key:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid worker API key")


def get_current_user_from_line_id(
    x_line_user_id: str | None = Header(default=None),
    x_line_display_name: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> User:
    """Resolve or auto-create user from X-Line-User-Id header (LIFF / dev)."""
    if not x_line_user_id or not x_line_user_id.strip():
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing X-Line-User-Id")
    uid = x_line_user_id.strip()
    user = db.execute(select(User).where(User.line_user_id == uid)).scalar_one_or_none()
    if not user:
        user = User(line_user_id=uid, display_name=(x_line_display_name or "").strip() or None)
        db.add(user)
        db.commit()
        db.refresh(user)
    elif x_line_display_name and x_line_display_name.strip() and user.display_name != x_line_display_name.strip():
        user.display_name = x_line_display_name.strip()
        db.commit()
    return user
