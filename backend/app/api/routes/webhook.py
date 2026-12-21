import json
import logging

from fastapi import APIRouter, Header, HTTPException, Request
from sqlalchemy import select

from app.db import SessionLocal
from app.models.link_job import LinkJob
from app.models.user import User
from app.services.line_service import reply_text, verify_line_signature
from app.services.tiktok_link_service import extract_tiktok_url, is_tiktok_url, normalize_tiktok_link

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/webhook", tags=["webhook"])


def _get_or_create_user(db, line_user_id: str) -> User:
    user = db.execute(select(User).where(User.line_user_id == line_user_id)).scalar_one_or_none()
    if user:
        return user
    user = User(line_user_id=line_user_id)
    db.add(user)
    db.flush()
    return user


@router.post("/line")
async def line_webhook(request: Request, x_line_signature: str | None = Header(default=None)):
    body = await request.body()
    if not verify_line_signature(body, x_line_signature):
        raise HTTPException(status_code=400, detail="Invalid signature")

    try:
        payload = json.loads(body.decode("utf-8"))
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON")

    events = payload.get("events", [])
    for event in events:
        await _handle_event(event)

    return {"ok": True}


async def _handle_event(event: dict) -> None:
    event_type = event.get("type")
    if event_type != "message":
        return
    message = event.get("message", {})
    if message.get("type") != "text":
        return

    text = (message.get("text") or "").strip()
    reply_token = event.get("replyToken")
    source = event.get("source", {})
    line_user_id = source.get("userId")
    if not line_user_id or not reply_token:
        return

    url = extract_tiktok_url(text)
    if not url or not is_tiktok_url(url):
        # Not a TikTok link; ignore or give gentle hint. Keep silent to avoid spam.
        return

    normalized = await normalize_tiktok_link(url)

    db = SessionLocal()
    try:
        user = _get_or_create_user(db, line_user_id)
        job = LinkJob(
            user_id=user.id,
            original_url=normalized["original_url"],
            normalized_url=normalized["normalized_url"],
            product_id=normalized["product_id"],
            status="pending",
        )
        db.add(job)
        db.commit()
        job_id = job.id
    except Exception:
        db.rollback()
        logger.exception("Failed to create link job")
        await reply_text(reply_token, "ขออภัย ตอนนี้รับลิงก์ไม่ได้ชั่วคราว ลองส่งใหม่อีกครั้งนะคะ")
        return
    finally:
        db.close()

    product_note = f" (สินค้า {normalized['product_id']})" if normalized.get("product_id") else ""
    await reply_text(
        reply_token,
        f"รับลิงก์แล้วค่ะ{product_note} กำลังสร้างลิงก์แอฟฟิลิเอตให้ เดี๋ยวส่งกลับมาให้นะคะ (งาน #{job_id})",
    )
