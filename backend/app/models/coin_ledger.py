from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class CoinLedger(Base):
    __tablename__ = "coin_ledger"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True, nullable=False)
    order_id: Mapped[int | None] = mapped_column(ForeignKey("affiliate_orders.id"), index=True, nullable=True)

    delta_coins: Mapped[int] = mapped_column(Integer, nullable=False)
    # positive = credit, negative = debit

    bucket: Mapped[str] = mapped_column(String(16), index=True, nullable=False)
    # PENDING | AVAILABLE

    entry_type: Mapped[str] = mapped_column(String(48), nullable=False)
    # EARN_PENDING | PENDING_TO_AVAILABLE | VOID_PENDING | REDEEM | ADJUST

    ref_type: Mapped[str | None] = mapped_column(String(48), nullable=True)
    ref_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), unique=True, index=True, nullable=True)

    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    user = relationship("User", back_populates="coin_ledger_entries")
    order = relationship("AffiliateOrder", back_populates="coin_ledger_entries")
