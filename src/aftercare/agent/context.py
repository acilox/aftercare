"""AgentContext — everything a single case run needs, loaded once.

The agent reads only from this context (never from a live API), so every run is
deterministic and replayable from persisted state — which makes the backtest
harness trivial.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from aftercare.config import Settings, get_settings
from aftercare.models.case import Case, CaseMessage
from aftercare.models.order import Customer, Order, TrackingEvent


@dataclass
class CaseContext:
    session: Session
    case: Case
    message_text: str
    order: Order | None
    tracking: list[TrackingEvent] = field(default_factory=list)
    customer: Customer | None = None
    settings: Settings = field(default_factory=get_settings)

    @property
    def tenant_id(self) -> uuid.UUID:
        return self.case.tenant_id

    @classmethod
    def load(cls, session: Session, case_id: uuid.UUID) -> CaseContext:
        case = session.get(Case, case_id)
        if case is None:
            raise ValueError(f"case {case_id} not found")
        msg = session.scalars(
            select(CaseMessage)
            .where(CaseMessage.case_id == case_id, CaseMessage.role == "customer")
            .order_by(CaseMessage.created_at.desc())
        ).first()
        order = session.get(Order, case.order_id) if case.order_id else None
        tracking: list[TrackingEvent] = []
        if order is not None:
            tracking = list(
                session.scalars(
                    select(TrackingEvent).where(TrackingEvent.order_id == order.id).order_by(TrackingEvent.scanned_at)
                )
            )
        customer = session.get(Customer, case.customer_id) if case.customer_id else None
        return cls(
            session=session,
            case=case,
            message_text=msg.body if msg else "",
            order=order,
            tracking=tracking,
            customer=customer,
            settings=get_settings(),
        )
