import json
import logging

from fastapi import APIRouter, Header, HTTPException, Request
from sqlalchemy import select

from app.config import settings
from app.db import SessionLocal
from app.models.link_job import LinkJob
from app.models.user import User
from app.services.line_service import reply_messages, reply_text, verify_line_signature
from app.services.openbot_trigger_service import trigger_showcase_worker
from app.services.tiktok_link_service import build_affiliate_link, extract_any_url, extract_tiktok_url, is_tiktok_url, normalize_tiktok_link

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/webhook", tags=["webhook"])

NOT_TIKTOK_PRODUCT_MSG = (
    "ลิงก์นี้ไม่ใช่ลิงก์สินค้าของ TikTok ครับ รบกวนกดแชร์สินค้าจากแอป TikTok "
    "(TikTok Shop) แล้วคัดลอกลิงก์มาส่งใหม่อีกครั้งนะครับ"
)


def _get_or_create_user(db, line_user_id: str) -> User:
    user = db.execute(select(User).where(User.line_user_id == line_user_id)).scalar_one_or_none()
    if user:
        return user
    user = User(line_user_id=line_user_id)
    db.add(user)
    db.flush()
    return user


def _build_liff_flex(title: str, subtitle: str, button_label: str, liff_url: str, accent: str = "#10B981") -> dict:
    return {
        "type": "flex",
        "altText": f"{title} - {subtitle}",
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
                    {"type": "text", "text": title, "weight": "bold", "size": "lg", "color": "#FFFFFF"},
                ],
            },
            "body": {
                "type": "box",
                "layout": "vertical",
                "spacing": "sm",
                "contents": [
                    {"type": "text", "text": subtitle, "wrap": True, "size": "sm", "color": "#CBD5E1"},
                ],
            },
            "footer": {
                "type": "box",
                "layout": "vertical",
                "contents": [
                    {
                        "type": "button",
                        "style": "primary",
                        "color": accent,
                        "action": {"type": "uri", "label": button_label, "uri": liff_url},
                    }
                ],
            },
        },
    }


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
    if not url and extract_any_url(text):
        await reply_text(reply_token, NOT_TIKTOK_PRODUCT_MSG)
        return

    # Rich-menu text commands
    if text in ("ส่งลิงก์ TikTok", "ส่งลิงก์"):
        await reply_text(
            reply_token,
            "วิธีรับลิงก์ซื้อสินค้า TikTok (รับ Coin)\n"
            "1) กดแชร์สินค้าที่ต้องการซื้อจาก TikTok หรือ คัดลอกลิงก์สินค้าจาก TikTok แล้ววางส่งมาในแชทนี้\n"
            "2) ระบบจะส่งลิงก์สำหรับกดซื้อกลับให้คุณ\n"
            "3) ซื้อผ่านลิงก์นั้น แล้วกดเมนู “เคลม Order ID” เพื่อส่งเลขคำสั่งซื้อ\n"
            "4) เมื่อออเดอร์สำเร็จและพ้นช่วงคืนสินค้า แต้ม Coin จะพร้อมใช้สามารถแลกของรางวัลตามที่ต้องการได้",
        )
        return
    if text in ("เช็คแต้ม", "เช็คยอดแต้ม", "เช็กแต้ม", "เช็กยอดแต้ม"):
        await _handle_check_points(reply_token, line_user_id)
        return
    if text in ("เคลมออเดอร์", "เคลม Order ID"):
        await reply_text(reply_token, "พิมพ์เลข Order ID (ตัวเลข 8-30 หลัก) ส่งมาในแชทนี้ หรือกรอกผ่านหน้า LIFF เพื่อเคลมแต้มได้เลยครับ")
        return
    if text == "แลกของรางวัล":
        liff_url = settings.resolved_liff_url
        flex = _build_liff_flex(
            "แลกของรางวัล Coin",
            "ดูยอดแต้ม เคลม Order ID และเลือกแลกของรางวัลได้เลย (แต้มใช้แลกของรางวัลเท่านั้น ไม่สามารถแลกเป็นเงินสดได้)",
            "เปิดหน้าแลกของรางวัล",
            liff_url,
            accent="#10B981",
        )
        await reply_messages(reply_token, [flex])
        return

    # If user sends an order-id-like number, try to claim
    if text.isdigit() and 8 <= len(text) <= 30:
        await _handle_claim_order(reply_token, line_user_id, text)
        return


def _affiliate_link_flex(affiliate_link: str, product_id: str | None) -> dict:
    subtitle = (
        f"รหัสสินค้า: {product_id}\nกดปุ่มด้านล่างเพื่อไปหน้าสินค้า แล้วนำ Order ID มาเคลมรับ Coin ได้เลยครับ"
        if product_id
        else "กดปุ่มด้านล่างเพื่อไปหน้าสินค้า แล้วนำ Order ID มาเคลมรับ Coin ได้เลยครับ"
    )
    return {
        "type": "flex",
        "altText": f"ลิงก์สินค้าพร้อมแล้ว: {affiliate_link}",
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
                        "action": {"type": "uri", "label": "เปิดลิงก์สินค้า TikTok", "uri": affiliate_link},
                    }
                ],
            },
        },
    }


def _find_existing_showcase_link(db, normalized: dict) -> str | None:
    """Return an existing affiliate link if this product is already in Showcase."""
    product_id = (normalized.get("product_id") or "").strip() or None
    normalized_url = (normalized.get("normalized_url") or "").strip() or None

    conditions = []
    if product_id:
        conditions.append(LinkJob.product_id == product_id)
    if normalized_url:
        conditions.append(LinkJob.normalized_url == normalized_url)
    if not conditions:
        return None

    from sqlalchemy import or_

    job = (
        db.execute(
            select(LinkJob)
            .where(LinkJob.status == "completed")
            .where(LinkJob.affiliate_link.is_not(None))
            .where(or_(*conditions))
            .order_by(LinkJob.completed_at.desc().nullslast(), LinkJob.id.desc())
            .limit(1)
        )
        .scalars()
        .first()
    )
    if job and job.affiliate_link:
        return job.affiliate_link
    return None


async def _handle_tiktok_link(reply_token: str, line_user_id: str, url: str) -> None:
    normalized = await normalize_tiktok_link(url)
    if not normalized.get("is_product"):
        await reply_text(reply_token, NOT_TIKTOK_PRODUCT_MSG)
        return

    db = SessionLocal()
    try:
        user = _get_or_create_user(db, line_user_id)

        # If this product is already in Showcase, reuse the existing affiliate link immediately.
        existing_link = _find_existing_showcase_link(db, normalized)
        if existing_link:
            db.commit()
            product_id = (normalized.get("product_id") or "").strip() or None
            await reply_messages(reply_token, [_affiliate_link_flex(existing_link, product_id)])
            return

        job = LinkJob(
            user_id=user.id,
            original_url=normalized["original_url"],
            normalized_url=normalized["normalized_url"],
            product_id=normalized["product_id"],
            status="pending",
        )
        db.add(job)
        db.flush()

        affiliate_link = None
        if settings.auto_complete_link_jobs:
            affiliate_link = build_affiliate_link(
                normalized_url=normalized["normalized_url"],
                original_url=normalized["original_url"],
                product_id=normalized.get("product_id"),
                template=settings.affiliate_link_template,
            )
            job.status = "completed"
            job.affiliate_link = affiliate_link
            from datetime import datetime, timezone
            job.completed_at = datetime.now(timezone.utc)
            job.locked_by = "system-auto"
            job.locked_at = datetime.now(timezone.utc)

        db.commit()
        job_id = job.id
        product_id = normalized.get("product_id")
    except Exception:
        db.rollback()
        logger.exception("Failed to create link job")
        await reply_text(reply_token, "ขออภัย ตอนนี้รับลิงก์ไม่ได้ชั่วคราว ลองส่งใหม่อีกครั้งนะครับ")
        return
    finally:
        db.close()

    if affiliate_link:
        await reply_messages(reply_token, [_affiliate_link_flex(affiliate_link, product_id)])
        return

    product_note = f" (สินค้า {product_id})" if product_id else ""
    await reply_text(
        reply_token,
        f"รับลิงก์แล้วครับ{product_note} กำลังเพิ่มสินค้าไว้ใน Showcase และสร้างลิงก์ให้ เดี๋ยวส่งลิงก์กลับมาให้นะครับ",
    )

    # Wake the OpenBot Showcase-Linker worker right away (best-effort, never blocks the reply above)
    await trigger_showcase_worker(
        job_id=job_id,
        product_id=product_id,
        original_url=normalized["original_url"],
        normalized_url=normalized["normalized_url"],
    )


async def _handle_check_points(reply_token: str, line_user_id: str) -> None:
    from app.services.coin_service import get_balance

    db = SessionLocal()
    try:
        user = _get_or_create_user(db, line_user_id)
        db.commit()
        bal = get_balance(db, user.id)
    finally:
        db.close()

    liff_url = settings.resolved_liff_url
    flex = _build_liff_flex(
        "ยอดแต้ม Coin ของคุณ",
        f"แต้มพร้อมใช้: {bal['available_coins']:,} Coin\nแต้มรอยืนยัน: {bal['pending_coins']:,} Coin",
        "ดูประวัติ & แลกของรางวัล",
        liff_url,
        accent="#2563EB",
    )
    await reply_messages(reply_token, [flex])


async def _handle_claim_order(reply_token: str, line_user_id: str, order_id: str) -> None:
    from app.services.order_service import claim_order_by_id

    db = SessionLocal()
    try:
        user = _get_or_create_user(db, line_user_id)
        claim = claim_order_by_id(db, user, order_id)
        db.commit()
        status_text = claim.status
        note = claim.note or ""
    except Exception:
        db.rollback()
        logger.exception("Failed to claim order")
        await reply_text(reply_token, "ขออภัย ตอนนี้เคลมออเดอร์ไม่ได้ชั่วคราว ลองใหม่อีกครั้งนะครับ")
        return
    finally:
        db.close()

    if status_text == "matched":
        await reply_text(reply_token, f"จับคู่ออเดอร์ {order_id} สำเร็จแล้วครับ แต้มจะเข้าสถานะรอยืนยัน (Pending) ให้อัตโนมัติ")
    elif status_text == "duplicate":
        await reply_text(reply_token, f"ออเดอร์ {order_id} เคยถูกเคลมไปแล้วครับ")
    else:
        msg = f"รับเลข Order ID {order_id} ไว้แล้วครับ ระบบจะจับคู่ให้ทันทีเมื่อซิงก์รายการสั่งซื้อรอบถัดไป"
        if note:
            msg += f"\n({note})"
        await reply_text(reply_token, msg)
