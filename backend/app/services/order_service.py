from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.order import AffiliateOrder, OrderClaim
from app.models.user import User
from app.services.coin_service import apply_order_coin_transition


def _parse_dt(value) -> datetime | None:
    if not value:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    try:
        # Accept ISO strings
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        return None


def upsert_affiliate_order(db: Session, payload: dict) -> AffiliateOrder:
    """Create or update an order from worker sync payload. Idempotent by tiktok_order_id."""
    tiktok_order_id = str(payload.get("tiktok_order_id") or payload.get("order_id") or "").strip()
    if not tiktok_order_id:
        raise ValueError("tiktok_order_id is required")

    order = db.execute(
        select(AffiliateOrder).where(AffiliateOrder.tiktok_order_id == tiktok_order_id)
    ).scalar_one_or_none()

    status = str(payload.get("order_status") or payload.get("status") or "PAID").upper()
    commission = payload.get("commission_amount")
    order_amount = payload.get("order_amount")

    if order is None:
        order = AffiliateOrder(tiktok_order_id=tiktok_order_id)
        db.add(order)

    order.product_id = payload.get("product_id") or order.product_id
    order.product_name = payload.get("product_name") or order.product_name
    order.order_amount = Decimal(str(order_amount)) if order_amount is not None else order.order_amount
    order.commission_amount = Decimal(str(commission)) if commission is not None else order.commission_amount
    order.order_status = status
    order.order_time = _parse_dt(payload.get("order_time")) or order.order_time
    order.completed_time = _parse_dt(payload.get("completed_time")) or order.completed_time
    order.sub_id = payload.get("sub_id") or order.sub_id
    order.raw_payload = payload

    # Attribution by sub_id if it matches a LINE user id
    if not order.attributed_user_id and order.sub_id:
        user = db.execute(select(User).where(User.line_user_id == order.sub_id)).scalar_one_or_none()
        if user:
            order.attributed_user_id = user.id
            order.attribution_method = "sub_id"

    db.flush()  # ensure order.id exists
    apply_order_coin_transition(db, order)
    return order


def claim_order_by_id(db: Session, user: User, order_id_input: str) -> OrderClaim:
    """Attach an order to a user when the user submits an Order ID (fallback attribution)."""
    order_id_input = (order_id_input or "").strip()
    if not order_id_input:
        raise ValueError("order_id_input is required")

    existing = db.execute(
        select(OrderClaim).where(OrderClaim.user_id == user.id, OrderClaim.order_id_input == order_id_input)
    ).scalar_one_or_none()
    if existing:
        return existing

    claim = OrderClaim(user_id=user.id, order_id_input=order_id_input, status="pending")
    order = db.execute(select(AffiliateOrder).where(AffiliateOrder.tiktok_order_id == order_id_input)).scalar_one_or_none()
    if not order:
        claim.status = "pending"
        claim.note = "Order not found yet; will match when synced."
        db.add(claim)
        return claim

    if order.attributed_user_id and order.attributed_user_id != user.id:
        claim.status = "rejected"
        claim.matched_order_id = order.id
        claim.note = "Order already attributed to another user."
        db.add(claim)
        return claim

    # Match
    order.attributed_user_id = user.id
    order.attribution_method = "order_id_claim"
    claim.status = "matched"
    claim.matched_order_id = order.id
    claim.note = "Matched successfully."
    db.add(claim)
    db.flush()
    apply_order_coin_transition(db, order)
    return claim
