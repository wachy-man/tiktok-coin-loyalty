from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require_worker_api_key
from app.db import get_db, transaction
from app.models.link_job import LinkJob
from app.models.order import AffiliateOrder
from app.models.user import User
from app.services.line_service import push_text
from app.services.order_service import upsert_affiliate_order

router = APIRouter(prefix="/api/worker", tags=["worker"], dependencies=[Depends(require_worker_api_key)])


class CompleteJobPayload(BaseModel):
    job_id: int
    affiliate_link: str | None = None
    error_message: str | None = None
    status: str = "completed"  # completed | failed


class SyncOrdersPayload(BaseModel):
    orders: list[dict]


@router.get("/next-job")
def next_job(worker_id: str = "worker-1", db: Session = Depends(get_db)):
    """Return next pending job and lock it. Simple portable lock (MVP)."""
    with transaction(db):
        query = select(LinkJob).where(LinkJob.status == "pending").order_by(LinkJob.created_at.asc()).limit(1)
        # Postgres: prevent double-claim by concurrent workers
        if db.bind and db.bind.dialect.name != "sqlite":
            query = query.with_for_update(skip_locked=True)

        job = db.execute(query).scalars().first()
        if not job:
            return {"job": None}

        job.status = "processing"
        job.locked_by = worker_id
        job.locked_at = datetime.now(timezone.utc)
        job.attempts = (job.attempts or 0) + 1
        db.flush()
        return {
            "job": {
                "id": job.id,
                "original_url": job.original_url,
                "normalized_url": job.normalized_url,
                "product_id": job.product_id,
                "attempts": job.attempts,
            }
        }


@router.post("/complete-job")
async def complete_job(payload: CompleteJobPayload, db: Session = Depends(get_db)):
    job = db.execute(select(LinkJob).where(LinkJob.id == payload.job_id)).scalar_one_or_none()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    if payload.status == "completed":
        if not payload.affiliate_link:
            raise HTTPException(status_code=400, detail="affiliate_link required for completed job")
        job.status = "completed"
        job.affiliate_link = payload.affiliate_link
        job.error_message = None
        job.completed_at = datetime.now(timezone.utc)
    else:
        job.status = "failed"
        job.error_message = payload.error_message or "Unknown error"
        job.completed_at = datetime.now(timezone.utc)

    db.add(job)
    db.commit()

    # Notify user (push) - necessary result delivery
    user = db.execute(select(User).where(User.id == job.user_id)).scalar_one_or_none()
    if user:
        if job.status == "completed":
            await push_text(user.line_user_id, f"ลิงก์แอฟฟิลิเอตพร้อมแล้วค่ะ\n{job.affiliate_link}")
        else:
            await push_text(user.line_user_id, "ขออภัยค่ะ สร้างลิงก์ไม่สำเร็จในรอบนี้ เดี๋ยวลองใหม่ให้อีกครั้ง")

    return {"ok": True, "job_id": job.id, "status": job.status}


@router.post("/sync-orders")
def sync_orders(payload: SyncOrdersPayload, db: Session = Depends(get_db)):
    """Receive affiliate orders JSON from scraper agent. Idempotent upsert."""
    results = []
    with transaction(db):
        for item in payload.orders:
            try:
                order = upsert_affiliate_order(db, item)
                results.append({"tiktok_order_id": order.tiktok_order_id, "status": order.order_status, "ok": True})
            except Exception as e:
                results.append({"tiktok_order_id": item.get("tiktok_order_id") or item.get("order_id"), "ok": False, "error": str(e)})
    return {"ok": True, "count": len(results), "results": results}
