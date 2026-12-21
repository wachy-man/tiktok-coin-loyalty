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
    if url and is_tiktok_url(url):
        await _handle_tiktok_link(reply_token, line_user_id, url)
        return

    # Simple rich-menu text commands
    if text == "ส่งลิงก์ TikTok":
        await reply_text(reply_token, "ส่งลิงก์สินค้า TikTok มาได้เลยค่ะ เดี๋ยวระบบจะสร้างลิงก์แอฟฟิลิเอตให้")
        return
    if text == "เช็กแต้ม":
        await _handle_check_points(reply_token, line_user_id)
        return
    if text == "เคลมออเดอร์":
        await reply_text(reply_token, "พิมพ์เลข Order ID (ตัวอย่าง: 1234567890) เพื่อเคลมแต้มได้เลยค่ะ")
        return
    if text == "แลกของรางวัล":
        await reply_text(reply_token, "เมนูแลกของรางวัลกำลังเตรียมเปิดใช้งานเร็วๆ นี้ค่ะ ตอนนี้ยังสะสมแต้มได้ต่อเนื่อง")
        return

    # If user sends an order-id-like number, try to claim
    if text.isdigit() and 8 <= len(text) <= 30:
        await _handle_claim_order(reply_token, line_user_id, text)
        return

    # Otherwise keep silent to avoid spam.


async def _handle_tiktok_link(reply_token: str, line_user_id: str, url: str) -> None:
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


async def _handle_check_points(reply_token: str, line_user_id: str) -> None:
    from app.services.coin_service import get_balance

    db = SessionLocal()
    try:
        user = _get_or_create_user(db, line_user_id)
        balance = get_balance(db, user.id)
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("Failed to check points")
        await reply_text(reply_token, "ขออภัย เช็กแต้มไม่สำเร็จชั่วคราว ลองใหม่อีกครั้งนะคะ")
        return
    finally:
        db.close()

    await reply_text(
        reply_token,
        f"ยอดแต้มของคุณ\n- ใช้ได้แล้ว: {balance['available_coins']} แต้ม\n- รอยืนยัน: {balance['pending_coins']} แต้ม",
    )


async def _handle_claim_order(reply_token: str, line_user_id: str, order_id: str) -> None:
    from app.services.order_service import claim_order_by_id

    db = SessionLocal()
    try:
        user = _get_or_create_user(db, line_user_id)
        claim = claim_order_by_id(db, user, order_id)
        db.commit()
        status = claim.status
        note = claim.note or ""
    except Exception:
        db.rollback()
        logger.exception("Failed to claim order")
        await reply_text(reply_token, "ขออภัย เคลมออเดอร์ไม่สำเร็จชั่วคราว ลองใหม่อีกครั้งนะคะ")
        return
    finally:
        db.close()

    if status == "matched":
        msg = f"เคลมออเดอร์ {order_id} สำเร็จแล้วค่ะ ระบบจะคำนวณแต้มให้"
    elif status == "pending":
        msg = f"รับคำขอเคลมออเดอร์ {order_id} แล้วค่ะ ถ้าพบออเดอร์ในระบบจะจับคู่ให้อัตโนมัติ"
    elif status == "duplicate":
        msg = f"ออเดอร์ {order_id} นี้ถูกเคลมไว้แล้วค่ะ"
    else:
        msg = f"เคลมออเดอร์ {order_id} ไม่สำเร็จค่ะ {note}".strip()
    await reply_text(reply_token, msg)
