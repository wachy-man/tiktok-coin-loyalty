from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.models.coin_ledger import CoinLedger
from app.models.order import AffiliateOrder


def calculate_coins(commission_amount: float | Decimal | None) -> int:
    if commission_amount is None:
        return 0
    commission = Decimal(str(commission_amount))
    rate = Decimal(str(settings.coin_rate))
    pct = Decimal(str(settings.cashback_percentage))
    coins = (commission * pct * rate).quantize(Decimal("1"))
    return max(int(coins), 0)


def get_balance(db: Session, user_id: int) -> dict:
    pending = db.execute(
        select(func.coalesce(func.sum(CoinLedger.delta_coins), 0)).where(
            CoinLedger.user_id == user_id, CoinLedger.bucket == "PENDING"
        )
    ).scalar_one()
    available = db.execute(
        select(func.coalesce(func.sum(CoinLedger.delta_coins), 0)).where(
            CoinLedger.user_id == user_id, CoinLedger.bucket == "AVAILABLE"
        )
    ).scalar_one()
    return {
        "pending_coins": int(pending or 0),
        "available_coins": int(available or 0),
        "total_coins": int((pending or 0) + (available or 0)),
    }


def _has_ledger_entry(db: Session, idempotency_key: str) -> bool:
    return (
        db.execute(select(CoinLedger.id).where(CoinLedger.idempotency_key == idempotency_key)).scalar_one_or_none()
        is not None
    )


def award_pending_for_order(db: Session, order: AffiliateOrder) -> CoinLedger | None:
    """Create PENDING coin when order is attributed and paid/shipped. Idempotent."""
    if not order.attributed_user_id:
        return None
    if order.order_status not in {"PAID", "SHIPPED", "COMPLETED"}:
        return None
    key = f"earn_pending:{order.tiktok_order_id}"
    if _has_ledger_entry(db, key):
        return None
    coins = calculate_coins(order.commission_amount)
    if coins <= 0:
        return None
    entry = CoinLedger(
        user_id=order.attributed_user_id,
        order_id=order.id,
        delta_coins=coins,
        bucket="PENDING",
        entry_type="EARN_PENDING",
        ref_type="affiliate_order",
        ref_id=order.tiktok_order_id,
        idempotency_key=key,
        note="Coins pending from attributed order",
    )
    db.add(entry)
    return entry


def void_pending_for_order(db: Session, order: AffiliateOrder) -> CoinLedger | None:
    """Void pending coins when order cancelled/refunded. Idempotent."""
    if not order.attributed_user_id:
        return None
    if order.order_status not in {"CANCELLED", "REFUNDED"}:
        return None
    key = f"void_pending:{order.tiktok_order_id}"
    if _has_ledger_entry(db, key):
        return None
    # Sum pending earned for this order
    earned = db.execute(
        select(func.coalesce(func.sum(CoinLedger.delta_coins), 0)).where(
            CoinLedger.order_id == order.id,
            CoinLedger.user_id == order.attributed_user_id,
            CoinLedger.bucket == "PENDING",
        )
    ).scalar_one()
    earned = int(earned or 0)
    if earned <= 0:
        return None
    entry = CoinLedger(
        user_id=order.attributed_user_id,
        order_id=order.id,
        delta_coins=-earned,
        bucket="PENDING",
        entry_type="VOID_PENDING",
        ref_type="affiliate_order",
        ref_id=order.tiktok_order_id,
        idempotency_key=key,
        note="Voided pending coins due to cancel/refund",
    )
    db.add(entry)
    return entry


def promote_pending_to_available_for_order(db: Session, order: AffiliateOrder, now: datetime | None = None) -> list[CoinLedger]:
    """Move PENDING -> AVAILABLE when COMPLETED and return window passed. Idempotent."""
    if not order.attributed_user_id:
        return []
    if order.order_status != "COMPLETED":
        return []
    now = now or datetime.now(timezone.utc)
    completed_time = order.completed_time or order.updated_at or now
    if completed_time.tzinfo is None:
        completed_time = completed_time.replace(tzinfo=timezone.utc)
    if now < completed_time + timedelta(days=settings.return_window_days):
        return []

    key_out = f"pending_to_available_out:{order.tiktok_order_id}"
    key_in = f"pending_to_available_in:{order.tiktok_order_id}"
    if _has_ledger_entry(db, key_out) or _has_ledger_entry(db, key_in):
        return []

    pending_amount = db.execute(
        select(func.coalesce(func.sum(CoinLedger.delta_coins), 0)).where(
            CoinLedger.order_id == order.id,
            CoinLedger.user_id == order.attributed_user_id,
            CoinLedger.bucket == "PENDING",
        )
    ).scalar_one()
    pending_amount = int(pending_amount or 0)
    if pending_amount <= 0:
        return []

    out_entry = CoinLedger(
        user_id=order.attributed_user_id,
        order_id=order.id,
        delta_coins=-pending_amount,
        bucket="PENDING",
        entry_type="PENDING_TO_AVAILABLE",
        ref_type="affiliate_order",
        ref_id=order.tiktok_order_id,
        idempotency_key=key_out,
        note="Move pending to available (out)",
    )
    in_entry = CoinLedger(
        user_id=order.attributed_user_id,
        order_id=order.id,
        delta_coins=pending_amount,
        bucket="AVAILABLE",
        entry_type="PENDING_TO_AVAILABLE",
        ref_type="affiliate_order",
        ref_id=order.tiktok_order_id,
        idempotency_key=key_in,
        note="Move pending to available (in)",
    )
    db.add(out_entry)
    db.add(in_entry)
    return [out_entry, in_entry]


def apply_order_coin_transition(db: Session, order: AffiliateOrder) -> None:
    """Apply the correct coin transition for the order's current state. Call inside a transaction."""
    if not order.attributed_user_id:
        return
    # Ensure pending exists for paid/shipped/completed orders
    award_pending_for_order(db, order)
    # Void if cancelled/refunded
    void_pending_for_order(db, order)
    # Promote if completed past return window
    promote_pending_to_available_for_order(db, order)
