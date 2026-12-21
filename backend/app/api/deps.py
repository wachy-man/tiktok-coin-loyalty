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
    db: Session = Depends(get_db),
) -> User:
    """Minimal auth for LIFF/dev. In production, verify LINE ID token and map to line_user_id."""
    if not x_line_user_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing X-Line-User-Id")
    user = db.execute(select(User).where(User.line_user_id == x_line_user_id)).scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return user
