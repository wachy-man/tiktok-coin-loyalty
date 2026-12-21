from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.coin_ledger import CoinLedger
from app.models.reward import Redemption, Reward, RewardCode
from app.models.user import User


class RewardError(ValueError):
    pass


def redeem_reward(
    db: Session,
    *,
    user: User,
    reward_id: int,
    shipping_name: str | None = None,
    shipping_phone: str | None = None,
    shipping_address: str | None = None,
) -> Redemption:
    """Redeem reward atomically: check balance, deduct AVAILABLE coins, reserve stock/code, create redemption.
    Caller must wrap in a transaction (single commit)."""
    reward = db.execute(select(Reward).where(Reward.id == reward_id).with_for_update()).scalar_one_or_none()
    if not reward or not reward.is_active:
        raise RewardError("Reward not found or inactive")

    # compute available balance (lock not applied to ledger rows in sqlite; acceptable for MVP, use tx in Postgres)
    available = db.execute(
        select(CoinLedger).where(CoinLedger.user_id == user.id, CoinLedger.bucket == "AVAILABLE")
    ).scalars().all()
    available_balance = sum(e.delta_coins for e in available)
    if available_balance < reward.cost_coins:
        raise RewardError("Insufficient available coins")

    redemption = Redemption(
        user_id=user.id,
        reward_id=reward.id,
        coin_cost=reward.cost_coins,
        status="requested",
        shipping_name=shipping_name,
        shipping_phone=shipping_phone,
        shipping_address=shipping_address,
    )
    db.add(redemption)
    db.flush()

    if reward.type == "DIGITAL":
        code = (
            db.execute(
                select(RewardCode)
                .where(RewardCode.reward_id == reward.id, RewardCode.status == "available")
                .limit(1)
                .with_for_update()
            )
            .scalars()
            .first()
        )
        if not code:
            raise RewardError("No digital codes available")
        code.status = "assigned"
        code.assigned_redemption_id = redemption.id
        redemption.digital_code_id = code.id
        redemption.status = "fulfilled"
    elif reward.type == "PHYSICAL":
        if reward.stock <= 0:
            raise RewardError("Reward out of stock")
        if not (shipping_name and shipping_phone and shipping_address):
            raise RewardError("Shipping name/phone/address required for physical reward")
        reward.stock -= 1
        redemption.status = "requested"  # admin will fulfill/ship
    else:
        raise RewardError("Invalid reward type")

    # Deduct coins (ledger entry) - atomic in same tx
    entry = CoinLedger(
        user_id=user.id,
        order_id=None,
        delta_coins=-reward.cost_coins,
        bucket="AVAILABLE",
        entry_type="REDEEM",
        ref_type="redemption",
        ref_id=str(redemption.id),
        idempotency_key=f"redeem:{redemption.id}",
        note=f"Redeem reward #{reward.id}",
    )
    db.add(entry)
    return redemption
