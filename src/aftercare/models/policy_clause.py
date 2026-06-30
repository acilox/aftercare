"""PolicyClause — a chunk of the brand's return/exchange/warranty policy.

The embedding is stored as a JSON float array (not pgvector) so the demo runs
on any Postgres with no extension. Retrieval computes cosine in Python over the
small policy corpus; pgvector is the production swap behind the same interface.
"""

from __future__ import annotations

import uuid

from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from aftercare.db.base import Base
from aftercare.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class PolicyClause(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "policy_clauses"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    clause_ref: Mapped[str] = mapped_column(String(32), nullable=False)  # e.g. "§2.1"
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    applies_to: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    embedding: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
