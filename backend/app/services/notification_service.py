import logging

from sqlalchemy.orm import Session

from app.config import settings
from app.models.system import SystemEvent
from app.services.line_service import push_text

logger = logging.getLogger(__name__)


async def notify_admin(db: Session, message: str, event_type: str = "admin_alert", payload: dict | None = None) -> None:
    event = SystemEvent(event_type=event_type, level="warning", message=message, payload=payload)
    db.add(event)
    # commit is handled by caller's transaction; but push is best-effort
    if settings.admin_line_user_id:
        try:
            await push_text(settings.admin_line_user_id, f"[Admin Alert] {message}")
        except Exception:
            logger.exception("Failed to push admin alert")
