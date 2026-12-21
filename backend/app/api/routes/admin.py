from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require_worker_api_key
from app.db import get_db, transaction
from app.models.reward import Redemption, Reward, RewardCode
from app.models.system import SystemEvent

router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(require_worker_api_key)])


class CreateRewardPayload(BaseModel):
    name: str
    description: str | None = None
    type: str = "DIGITAL"  # DIGITAL or PHYSICAL
    cost_coins: int
    stock: int = 0
    image_url: str | None = None
    codes: list[str] = []


class AddCodesPayload(BaseModel):
    codes: list[str]


class UpdateRedemptionPayload(BaseModel):
    status: str  # requested | fulfilled | shipped | cancelled


@router.get("/events")
def list_events(db: Session = Depends(get_db)):
    rows = db.execute(select(SystemEvent).order_by(SystemEvent.created_at.desc()).limit(100)).scalars().all()
    return {
        "items": [
            {"id": e.id, "type": e.event_type, "level": e.level, "message": e.message, "created_at": e.created_at.isoformat()}
            for e in rows
        ]
    }


@router.post("/rewards")
def create_reward(payload: CreateRewardPayload, db: Session = Depends(get_db)):
    rtype = payload.type.upper()
    if rtype not in ("DIGITAL", "PHYSICAL"):
        raise HTTPException(status_code=400, detail="type must be DIGITAL or PHYSICAL")
    if payload.cost_coins <= 0:
        raise HTTPException(status_code=400, detail="cost_coins must be > 0")
    with transaction(db):
        reward = Reward(
            name=payload.name,
            description=payload.description,
            type=rtype,
            cost_coins=payload.cost_coins,
            stock=payload.stock if rtype == "PHYSICAL" else len(payload.codes),
            image_url=payload.image_url,
            is_active=True,
        )
        db.add(reward)
        db.flush()
        for c in payload.codes:
            cv = c.strip()
            if cv:
                db.add(RewardCode(reward_id=reward.id, code_value=cv, status="available"))
        return {"ok": True, "reward_id": reward.id}


@router.post("/rewards/{reward_id}/codes")
def add_reward_codes(reward_id: int, payload: AddCodesPayload, db: Session = Depends(get_db)):
    with transaction(db):
        reward = db.execute(select(Reward).where(Reward.id == reward_id)).scalar_one_or_none()
        if not reward or reward.type != "DIGITAL":
            raise HTTPException(status_code=404, detail="Digital reward not found")
        added = 0
        for c in payload.codes:
            cv = c.strip()
            if cv:
                db.add(RewardCode(reward_id=reward.id, code_value=cv, status="available"))
                added += 1
        return {"ok": True, "added": added}


@router.get("/redemptions")
def list_all_redemptions(db: Session = Depends(get_db)):
    rows = db.execute(select(Redemption).order_by(Redemption.created_at.desc()).limit(100)).scalars().all()
    return {
        "items": [
            {
                "id": r.id,
                "user_id": r.user_id,
                "reward_id": r.reward_id,
                "coin_cost": r.coin_cost,
                "status": r.status,
                "shipping_name": r.shipping_name,
                "shipping_phone": r.shipping_phone,
                "shipping_address": r.shipping_address,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ]
    }


@router.post("/redemptions/{redemption_id}/status")
def update_redemption_status(redemption_id: int, payload: UpdateRedemptionPayload, db: Session = Depends(get_db)):
    with transaction(db):
        r = db.execute(select(Redemption).where(Redemption.id == redemption_id)).scalar_one_or_none()
        if not r:
            raise HTTPException(status_code=404, detail="Redemption not found")
        r.status = payload.status
        return {"ok": True, "redemption_id": r.id, "status": r.status}


@router.post("/seed-demo")
def seed_demo_rewards(db: Session = Depends(get_db)):
    """Seed sample closed-loop rewards (non-cash) if catalog is empty."""
    existing = db.execute(select(Reward)).scalars().first()
    if existing:
        return {"ok": True, "seeded": False, "message": "Rewards already exist"}
    with transaction(db):
        r1 = Reward(
            name="คูปองส่วนลดร้านค้า 50 บาท",
            description="โค้ดส่วนลดดิจิทัล แจกอัตโนมัติทันทีหลังแลก (ใช้แลกของรางวัลเท่านั้น)",
            type="DIGITAL",
            cost_coins=50,
            stock=3,
            is_active=True,
        )
        r2 = Reward(
            name="แก้วน้ำเก็บความเย็น จักรวาลนายแว่น",
            description="ของพรีเมียมจัดส่งถึงบ้าน ฟรีค่าส่ง",
            type="PHYSICAL",
            cost_coins=200,
            stock=10,
            is_active=True,
        )
        db.add_all([r1, r2])
        db.flush()
        for code in ["VOUCHER-50-001", "VOUCHER-50-002", "VOUCHER-50-003"]:
            db.add(RewardCode(reward_id=r1.id, code_value=code, status="available"))
    return {"ok": True, "seeded": True}
