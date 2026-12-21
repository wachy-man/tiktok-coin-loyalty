from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, JSON, Numeric, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class AffiliateOrder(Base):
    __tablename__ = "affiliate_orders"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    tiktok_order_id: Mapped[str] = mapped_column(String(128), unique=True, index=True, nullable=False)

    product_id: Mapped[str | None] = mapped_column(String(128), index=True, nullable=True)
    product_name: Mapped[str | None] = mapped_column(String(512), nullable=True)

    order_amount: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True)
    commission_amount: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True)

    order_status: Mapped[str] = mapped_column(String(32), index=True, nullable=False, default="PAID")
    # PAID | SHIPPED | COMPLETED | CANCELLED | REFUNDED

    order_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    attributed_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True, nullable=True)
    attribution_method: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # sub_id | order_id_claim | manual

    sub_id: Mapped[str | None] = mapped_column(String(128), index=True, nullable=True)
    raw_payload: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    attributed_user = relationship("User", foreign_keys=[attributed_user_id])
    coin_ledger_entries = relationship("CoinLedger", back_populates="order")
    claims = relationship("OrderClaim", back_populates="matched_order")


class OrderClaim(Base):
    __tablename__ = "order_claims"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True, nullable=False)
    order_id_input: Mapped[str] = mapped_column(String(128), index=True, nullable=False)

    matched_order_id: Mapped[int | None] = mapped_column(ForeignKey("affiliate_orders.id"), index=True, nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    # pending | matched | rejected | duplicate
    note: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    user = relationship("User")
    matched_order = relationship("AffiliateOrder", back_populates="claims")
