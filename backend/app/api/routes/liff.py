from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user_from_line_id
from app.db import get_db, transaction
from app.models.coin_ledger import CoinLedger
from app.models.reward import Redemption, Reward
from app.models.user import User
from app.services.coin_service import get_balance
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
    with transaction(db):
        claim = claim_order_by_id(db, user, payload.order_id)
        return {"ok": True, "claim_id": claim.id, "status": claim.status, "note": claim.note}


@router.get("/rewards")
def list_rewards(db: Session = Depends(get_db)):
    rewards = db.execute(select(Reward).where(Reward.is_active == True).order_by(Reward.cost_coins.asc())).scalars().all()  # noqa: E712
    return {
        "items": [
            {
                "id": r.id,
                "name": r.name,
                "description": r.description,
                "type": r.type,
                "cost_coins": r.cost_coins,
                "stock": r.stock,
                "image_url": r.image_url,
            }
            for r in rewards
        ]
    }


@router.post("/redeem")
def redeem(payload: RedeemPayload, user: User = Depends(get_current_user_from_line_id), db: Session = Depends(get_db)):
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
            result = {"ok": True, "redemption_id": redemption.id, "status": redemption.status}
        return result
    except RewardError as e:
        raise HTTPException(status_code=400, detail=str(e))
