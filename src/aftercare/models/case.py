"""Case + CaseMessage — an inbound post-purchase contact and its thread."""

from __future__ import annotations

import uuid

from sqlalchemy import Float, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from aftercare.db.base import Base
from aftercare.models.enums import CaseStatus
from aftercare.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class Case(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "cases"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    order_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("orders.id", ondelete="SET NULL"), nullable=True, index=True
    )
    customer_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("customers.id", ondelete="SET NULL"), nullable=True
    )
    channel: Mapped[str] = mapped_column(String(32), default="email", nullable=False)
    intent: Mapped[str | None] = mapped_column(String(24), nullable=True)
    status: Mapped[str] = mapped_column(String(24), default=CaseStatus.NEW.value, nullable=False)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    escalation_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    scope_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)  # CaseScope snapshot


class CaseMessage(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "case_messages"

    case_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("cases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    role: Mapped[str] = mapped_column(String(16), nullable=False)  # customer | agent
    body: Mapped[str] = mapped_column(Text, nullable=False)
