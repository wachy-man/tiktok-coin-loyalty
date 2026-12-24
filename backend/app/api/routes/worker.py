from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require_worker_api_key
from app.db import get_db, transaction
from app.models.link_job import LinkJob
from app.models.user import User
from app.services.line_service import push_messages, push_text
from app.services.notification_service import notify_admin
from app.services.order_service import upsert_affiliate_order

router = APIRouter(prefix="/api/worker", tags=["worker"], dependencies=[Depends(require_worker_api_key)])


class CompleteJobPayload(BaseModel):
    job_id: int
    status: str  # "completed" | "failed"
    affiliate_link: str | None = None
    error_message: str | None = None


class SyncOrdersPayload(BaseModel):
    orders: list[dict]


def _affiliate_flex(affiliate_link: str, product_id: str | None) -> dict:
    subtitle = (
        f"รหัสสินค้า: {product_id}\nกดซื้อผ่านลิงก์นี้แล้วนำ Order ID มาเคลมรับ Coin ได้เลยครับ"
        if product_id
        else "กดซื้อผ่านลิงก์นี้แล้วนำ Order ID มาเคลมรับ Coin ได้เลยครับ"
    )
    return {
        "type": "flex",
        "altText": f"ลิงก์แอฟฟิลิเอตพร้อมแล้วครับ: {affiliate_link}",
        "contents": {
            "type": "bubble",
            "styles": {
                "header": {"backgroundColor": "#0F172A"},
                "body": {"backgroundColor": "#111827"},
                "footer": {"backgroundColor": "#111827"},
            },
            "header": {
                "type": "box",
                "layout": "vertical",
                "contents": [
                    {"type": "text", "text": "ลิงก์สินค้าพร้อมแล้ว!", "weight": "bold", "size": "lg", "color": "#22D3EE"},
                ],
            },
            "body": {
                "type": "box",
                "layout": "vertical",
                "contents": [
                    {"type": "text", "text": subtitle, "wrap": True, "size": "sm", "color": "#E2E8F0"},
                ],
            },
            "footer": {
                "type": "box",
                "layout": "vertical",
                "contents": [
                    {
                        "type": "button",
                        "style": "primary",
                        "color": "#06B6D4",
                        "action": {"type": "uri", "label": "ไปซื้อสินค้าที่ TikTok", "uri": affiliate_link},
                    }
                ],
            },
        },
    }


@router.get("/next-job")
def next_job(worker_id: str = "openbot-worker", db: Session = Depends(get_db)):
    """Fetch 1 pending link job with lock to prevent duplicate processing."""
    with transaction(db):
        job = (
            db.execute(
                select(LinkJob)
                .where(LinkJob.status == "pending")
                .order_by(LinkJob.id.asc())
                .limit(1)
                .with_for_update(skip_locked=True)
            )
            .scalars()
            .first()
        )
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


NOT_ELIGIBLE_MARKERS = ("not_eligible", "cannot_add", "not supported", "showcase_rejected", "ineligible")
NOT_ELIGIBLE_MESSAGE = "ขออภัยครับ สินค้านี้ไม่สามารถเข้าร่วมรายการรับ Coin ได้ในขณะนี้ รบกวนคุณลูกค้าเลือกลิงก์สินค้าอื่นแล้วส่งเข้ามาใหม่อีกครั้งนะครับ"


def _is_not_eligible_failure(status: str, error_message: str | None) -> bool:
    normalized_status = (status or "").strip().lower()
    if normalized_status in {"not_eligible", "rejected", "cannot_add", "ineligible"}:
        return True
    msg = (error_message or "").strip().lower()
    return any(marker in msg for marker in NOT_ELIGIBLE_MARKERS)


@router.post("/complete-job")
async def complete_job(payload: CompleteJobPayload, db: Session = Depends(get_db)):
    job = db.execute(select(LinkJob).where(LinkJob.id == payload.job_id)).scalar_one_or_none()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    not_eligible = _is_not_eligible_failure(payload.status, payload.error_message)

    if payload.status == "completed":
        if not payload.affiliate_link:
            raise HTTPException(status_code=400, detail="affiliate_link required for completed job")
        job.status = "completed"
        job.affiliate_link = payload.affiliate_link
        job.error_message = None
        job.completed_at = datetime.now(timezone.utc)
    elif not_eligible:
        job.status = "not_eligible"
        job.error_message = payload.error_message or "Product not eligible for showcase"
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
            await push_messages(user.line_user_id, [_affiliate_flex(job.affiliate_link, job.product_id)])
        elif job.status == "not_eligible":
            await push_text(user.line_user_id, NOT_ELIGIBLE_MESSAGE)
        else:
            await push_text(user.line_user_id, "ขออภัยครับ สร้างลิงก์ไม่สำเร็จในรอบนี้ เดี๋ยวลองใหม่ให้อีกครั้ง")

    if job.status == "failed":
        with transaction(db):
            await notify_admin(
                db,
                f"Worker job #{job.id} failed: {job.error_message}",
                event_type="worker_error",
                payload={"job_id": job.id, "error": job.error_message},
            )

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
