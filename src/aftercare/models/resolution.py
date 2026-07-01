"""Resolution outputs: the decision, save-the-sale offers, abuse signals, claims."""

from __future__ import annotations

import uuid

from sqlalchemy import Boolean, Float, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from aftercare.db.base import Base
from aftercare.models.enums import Actor
from aftercare.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class Resolution(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "resolutions"

    case_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("cases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    action: Mapped[str] = mapped_column(String(24), nullable=False)
    cited_clause_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("policy_clauses.id", ondelete="SET NULL"), nullable=True
    )
    order_fact: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    customer_reply: Mapped[str | None] = mapped_column(Text, nullable=True)
    refund_avoided_usd: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    actor: Mapped[str] = mapped_column(String(16), default=Actor.AGENT.value, nullable=False)
    detail: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)


class SaveOffer(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "save_offers"

    case_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("cases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    offer_type: Mapped[str] = mapped_column(String(24), nullable=False)
    value: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    accepted: Mapped[bool | None] = mapped_column(Boolean, nullable=True)


class AbuseSignal(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "abuse_signals"

    case_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("cases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    signal: Mapped[str] = mapped_column(String(255), nullable=False)
    score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    evidence: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)


class Claim(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "claims"

    case_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("cases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    carrier: Mapped[str] = mapped_column(String(32), nullable=False)
    claim_ref: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="opened", nullable=False)
