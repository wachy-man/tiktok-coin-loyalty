from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user_from_line_id
from app.config import settings
from app.db import get_db, transaction
from app.models.coin_ledger import CoinLedger
from app.models.reward import Redemption, Reward, RewardCode
from app.models.user import User
from app.services.coin_service import get_balance
from app.services.notification_service import notify_admin
from app.services.order_service import claim_order_by_id
from app.services.reward_service import RewardError, redeem_reward

router = APIRouter(prefix="/api/liff", tags=["liff"])


class ClaimPayload(BaseModel):
    order_id: str


class RedeemPayload(BaseModel):
    reward_id: int
    shipping_name: str | None = None
    shipping_phone: str | None = None
    shipping_address: str | None = None


@router.get("/config")
def liff_config():
    return {
        "app_name": settings.app_name,
        "liff_id": settings.liff_id,
        "liff_url": settings.resolved_liff_url,
    }


@router.get("/me")
def me(user: User = Depends(get_current_user_from_line_id), db: Session = Depends(get_db)):
    balance = get_balance(db, user.id)
    return {
        "user": {"id": user.id, "line_user_id": user.line_user_id, "display_name": user.display_name},
        "balance": balance,
    }


@router.get("/ledger")
def ledger(user: User = Depends(get_current_user_from_line_id), db: Session = Depends(get_db)):
    rows = (
        db.execute(select(CoinLedger).where(CoinLedger.user_id == user.id).order_by(CoinLedger.created_at.desc()).limit(100))
        .scalars()
        .all()
    )
    return {
        "items": [
            {
                "id": r.id,
                "delta_coins": r.delta_coins,
                "bucket": r.bucket,
                "entry_type": r.entry_type,
                "note": r.note,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ]
    }


@router.post("/claim-order")
def claim_order(payload: ClaimPayload, user: User = Depends(get_current_user_from_line_id), db: Session = Depends(get_db)):
    order_id = (payload.order_id or "").strip()
    if not order_id:
        raise HTTPException(status_code=400, detail="กรุณากรอกเลข Order ID")
    with transaction(db):
        claim = claim_order_by_id(db, user, order_id)
        return {"ok": True, "claim_id": claim.id, "status": claim.status, "note": claim.note}


@router.get("/rewards")
def list_rewards(db: Session = Depends(get_db)):
    rewards = db.execute(select(Reward).where(Reward.is_active == True).order_by(Reward.cost_coins.asc())).scalars().all()  # noqa: E712
    items = []
    for r in rewards:
        if r.type == "DIGITAL":
            stock = db.execute(
                select(func.count(RewardCode.id)).where(RewardCode.reward_id == r.id, RewardCode.status == "available")
            ).scalar_one()
        else:
            stock = r.stock
        items.append(
            {
                "id": r.id,
                "name": r.name,
                "description": r.description,
                "type": r.type,
                "cost_coins": r.cost_coins,
                "stock": int(stock or 0),
                "image_url": r.image_url,
            }
        )
    return {"items": items}


@router.get("/redemptions")
def list_redemptions(user: User = Depends(get_current_user_from_line_id), db: Session = Depends(get_db)):
    rows = (
        db.execute(
            select(Redemption).where(Redemption.user_id == user.id).order_by(Redemption.created_at.desc()).limit(50)
        )
        .scalars()
        .all()
    )
    items = []
    for r in rows:
        reward = db.execute(select(Reward).where(Reward.id == r.reward_id)).scalar_one_or_none()
        code_val = None
        if r.digital_code_id:
            code_obj = db.execute(select(RewardCode).where(RewardCode.id == r.digital_code_id)).scalar_one_or_none()
            if code_obj:
                code_val = code_obj.code_value
        items.append(
            {
                "id": r.id,
                "reward_id": r.reward_id,
                "reward_name": reward.name if reward else f"Reward #{r.reward_id}",
                "reward_type": reward.type if reward else None,
                "coin_cost": r.coin_cost,
                "status": r.status,
                "digital_code": code_val,
                "shipping_name": r.shipping_name,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
        )
    return {"items": items}


@router.post("/redeem")
async def redeem(payload: RedeemPayload, user: User = Depends(get_current_user_from_line_id), db: Session = Depends(get_db)):
    digital_code_val = None
    notify_msg = None
    notify_payload = None
    try:
        with transaction(db):
            redemption = redeem_reward(
                db,
                user=user,
                reward_id=payload.reward_id,
                shipping_name=payload.shipping_name,
                shipping_phone=payload.shipping_phone,
                shipping_address=payload.shipping_address,
            )
            reward = db.execute(select(Reward).where(Reward.id == redemption.reward_id)).scalar_one_or_none()
            if redemption.digital_code_id:
                code_obj = db.execute(select(RewardCode).where(RewardCode.id == redemption.digital_code_id)).scalar_one_or_none()
                if code_obj:
                    digital_code_val = code_obj.code_value
            if reward and reward.type == "PHYSICAL":
                notify_msg = (
                    f"มีรายการแลกของรางวัลแบบจัดส่ง #{redemption.id}: {reward.name} "
                    f"ผู้รับ: {redemption.shipping_name} ({redemption.shipping_phone})"
                )
                notify_payload = {"redemption_id": redemption.id, "reward_id": reward.id, "user_id": user.id}
            result = {
                "ok": True,
                "redemption_id": redemption.id,
                "status": redemption.status,
                "digital_code": digital_code_val,
            }
    except RewardError as e:
        raise HTTPException(status_code=400, detail=str(e))

    if notify_msg:
        with transaction(db):
            await notify_admin(db, notify_msg, event_type="physical_redemption", payload=notify_payload)

    return result
