from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require_worker_api_key
from app.db import get_db
from app.models.system import SystemEvent

router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(require_worker_api_key)])


@router.get("/events")
def list_events(db: Session = Depends(get_db)):
    rows = db.execute(select(SystemEvent).order_by(SystemEvent.created_at.desc()).limit(100)).scalars().all()
    return {
        "items": [
            {"id": e.id, "type": e.event_type, "level": e.level, "message": e.message, "created_at": e.created_at.isoformat()}
            for e in rows
        ]
    }
