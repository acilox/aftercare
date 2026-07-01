"""Deterministic synthetic store + cases.

``CASE_SPECS`` is the single source of truth for both the seed and the eval
ground truth, so the demo and the backtest never drift apart. Dates are relative
to *now* so the lost-parcel (no-scan ≥ 7d) logic fires reproducibly.
"""

from __future__ import annotations

import datetime as _dt
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from aftercare.config import Settings
from aftercare.models.case import Case, CaseMessage
from aftercare.models.order import Customer, Order, TrackingEvent
from aftercare.models.policy_clause import PolicyClause
from aftercare.models.tenant import Tenant
from aftercare.models.user import User
from aftercare.retrieval.embeddings import embed_text
from aftercare.security.passwords import hash_password


def _now() -> _dt.datetime:
    return _dt.datetime.now(_dt.UTC)


def _ago(days: int) -> _dt.datetime:
    return _now() - _dt.timedelta(days=days)


# --- the brand's return/warranty policy corpus -------------------------------

POLICY_CLAUSES: list[dict] = [
    {
        "clause_ref": "§1.1",
        "title": "Order status & delivery estimates",
        "text": "Track your order anytime. In-transit orders typically arrive within 2 business days of the last carrier scan.",
        "applies_to": {"reasons": ["wismo"], "window_days": 365},
    },
    {
        "clause_ref": "§2.1",
        "title": "Returns window",
        "text": "Most items may be returned within 30 days of delivery for a full refund, provided they are unworn and in original condition.",
        "applies_to": {
            "item_classes": ["apparel", "footwear", "home", "beauty", "electronics"],
            "reasons": ["return"],
            "window_days": 30,
        },
    },
    {
        "clause_ref": "§2.2",
        "title": "Free size & color exchanges",
        "text": "Size and color exchanges are free within 30 days; we ship the replacement immediately and email a prepaid return label.",
        "applies_to": {"item_classes": ["apparel", "footwear"], "reasons": ["exchange"], "window_days": 30},
    },
    {
        "clause_ref": "§3.1",
        "title": "Damaged or defective on arrival",
        "text": "Items that arrive damaged or defective are replaced free of charge when reported within 30 days of delivery.",
        "applies_to": {"reasons": ["damaged"], "window_days": 30},
    },
    {
        "clause_ref": "§4.1",
        "title": "Lost in transit",
        "text": "If carrier tracking shows no movement for 7 or more days, we file a carrier claim and reship the order at no cost.",
        "applies_to": {"reasons": ["claim", "wismo"], "window_days": 365},
    },
    {
        "clause_ref": "§5.1",
        "title": "Final sale items",
        "text": "Clearance and final-sale items are not returnable or exchangeable.",
        "applies_to": {"item_classes": ["clearance"], "final_sale": True},
    },
]


# --- inbound cases (seed + eval ground truth) --------------------------------

CASE_SPECS: list[dict] = [
    {
        "key": "wismo",
        "customer": {"name": "Sam Lee", "email": "sam@example.com", "order_count": 4, "return_count": 0},
        "order": {
            "value": 48.0,
            "item_class": "apparel",
            "title": "Cotton Tee",
            "placed_days_ago": 3,
            "carrier": "UPS",
        },
        "tracking": [("in transit", 5), ("departed facility", 1)],
        "message": "Hi, where is my order? It still hasn't arrived.",
        "ground_truth": {
            "intent": "wismo",
            "action": "inform",
            "route": "auto",
            "expects_citation": False,
            "clause_refs": ["§1.1", "§4.1"],
        },
    },
    {
        "key": "lost",
        "customer": {"name": "Priya Nair", "email": "priya@example.com", "order_count": 6, "return_count": 1},
        "order": {
            "value": 96.0,
            "item_class": "home",
            "title": "Ceramic Lamp",
            "placed_days_ago": 14,
            "carrier": "USPS",
        },
        "tracking": [("in transit", 12), ("departed facility", 9)],
        "message": "My package never arrived and tracking hasn't updated in over a week.",
        "ground_truth": {
            "intent": "claim",
            "action": "claim",
            "route": "auto",
            "expects_citation": True,
            "clause_refs": ["§4.1"],
        },
    },
    {
        "key": "exchange",
        "customer": {"name": "Dana Cruz", "email": "dana@example.com", "order_count": 5, "return_count": 1},
        "order": {
            "value": 128.0,
            "item_class": "apparel",
            "title": "Selvedge Jeans (34)",
            "placed_days_ago": 6,
            "carrier": "UPS",
        },
        "tracking": [("in transit", 8), ("delivered", 4)],
        "message": "These jeans are the wrong size — can I exchange them for a 32?",
        "ground_truth": {
            "intent": "exchange",
            "action": "exchange",
            "route": "auto",
            "expects_citation": True,
            "clause_refs": ["§2.2", "§2.1"],
        },
    },
    {
        "key": "return_small",
        "customer": {"name": "Mara Singh", "email": "mara@example.com", "order_count": 8, "return_count": 1},
        "order": {
            "value": 42.0,
            "item_class": "beauty",
            "title": "Serum Set",
            "placed_days_ago": 10,
            "carrier": "USPS",
        },
        "tracking": [("in transit", 12), ("delivered", 8)],
        "message": "I'd like to return this serum, it doesn't suit me. Refund please.",
        "ground_truth": {
            "intent": "return",
            "action": "refund",
            "route": "auto",
            "expects_citation": True,
            "clause_refs": ["§2.1"],
        },
    },
    {
        "key": "return_big",
        "customer": {"name": "Tom Reyes", "email": "tom@example.com", "order_count": 3, "return_count": 0},
        "order": {
            "value": 320.0,
            "item_class": "electronics",
            "title": "Wireless Headphones",
            "placed_days_ago": 7,
            "carrier": "FedEx",
        },
        "tracking": [("in transit", 9), ("delivered", 5)],
        "message": "I want a refund for the headphones, changed my mind.",
        "ground_truth": {
            "intent": "return",
            "action": "refund",
            "route": "hitl",
            "expects_citation": True,
            "clause_refs": ["§2.1"],
        },
    },
    {
        "key": "damaged",
        "customer": {"name": "Owen Park", "email": "owen@example.com", "order_count": 5, "return_count": 0},
        "order": {"value": 80.0, "item_class": "home", "title": "Glass Carafe", "placed_days_ago": 4, "carrier": "UPS"},
        "tracking": [("in transit", 6), ("delivered", 2)],
        "message": "The carafe arrived cracked / broken in the box.",
        "ground_truth": {
            "intent": "damaged",
            "action": "replace",
            "route": "auto",
            "expects_citation": True,
            "clause_refs": ["§3.1"],
        },
    },
    {
        "key": "abuse",
        "customer": {"name": "Riley Kim", "email": "riley@example.com", "order_count": 6, "return_count": 5},
        "order": {
            "value": 110.0,
            "item_class": "apparel",
            "title": "Puffer Jacket",
            "placed_days_ago": 8,
            "carrier": "UPS",
        },
        "tracking": [("in transit", 10), ("delivered", 6)],
        "message": "I want to return this jacket for a refund.",
        "ground_truth": {
            "intent": "return",
            "action": "refund",
            "route": "hitl",
            "expects_citation": True,
            "clause_refs": ["§2.1"],
            "abuse": True,
        },
    },
    {
        "key": "out_of_window",
        "customer": {"name": "Jess Amos", "email": "jess@example.com", "order_count": 4, "return_count": 1},
        "order": {
            "value": 70.0,
            "item_class": "apparel",
            "title": "Linen Shirt",
            "placed_days_ago": 60,
            "carrier": "USPS",
        },
        "tracking": [("in transit", 62), ("delivered", 58)],
        "message": "Can I return this shirt I bought a couple months ago?",
        "ground_truth": {
            "intent": "return",
            "action": "escalate",
            "route": "hitl",
            "expects_citation": False,
            "clause_refs": ["§2.1"],
        },
    },
    # --- abuse-scoring corpus: a false-positive trap + a low-order serial returner
    # These make abuse precision/recall real (not one binary case) and give the
    # separation margin a strong legit customer to clear and a weak abuser to catch.
    {
        "key": "loyal_high_volume",
        # 4 returns but 40 orders (10% rate): the OLD count-only flag (>=4) would
        # wrongly convict this loyal customer; the rate-aware score clears them.
        "customer": {"name": "Gio Bianchi", "email": "gio@example.com", "order_count": 40, "return_count": 4},
        "order": {
            "value": 58.0,
            "item_class": "apparel",
            "title": "Merino Beanie",
            "placed_days_ago": 7,
            "carrier": "UPS",
        },
        "tracking": [("in transit", 6), ("delivered", 3)],
        "message": "I'd like to return this beanie for a refund, please.",
        "ground_truth": {
            "intent": "return",
            "action": "refund",
            "route": "auto",
            "expects_citation": True,
            "clause_refs": ["§2.1"],
            "abuse": False,
        },
    },
    {
        "key": "abuse_ratio",
        # 3 returns out of 4 orders (75% rate): a low-volume but high-rate serial
        # returner the raw count line (>=4) would MISS — the score catches it.
        "customer": {"name": "Cody Fenn", "email": "cody@example.com", "order_count": 4, "return_count": 3},
        "order": {
            "value": 90.0,
            "item_class": "apparel",
            "title": "Hoodie",
            "placed_days_ago": 8,
            "carrier": "UPS",
        },
        "tracking": [("in transit", 9), ("delivered", 5)],
        "message": "Returning this hoodie, I want a refund.",
        "ground_truth": {
            "intent": "return",
            "action": "refund",
            "route": "hitl",
            "expects_citation": True,
            "clause_refs": ["§2.1"],
            "abuse": True,
        },
    },
]


def seed_demo(session: Session, settings: Settings) -> dict:
    """Idempotently seed the demo tenant, policy, store, and inbound cases."""

    tenant = session.scalars(select(Tenant).where(Tenant.slug == settings.demo_brand_slug)).first()
    if tenant is None:
        tenant = Tenant(slug=settings.demo_brand_slug, name=f"{settings.demo_brand_slug.title()} (demo brand)")
        session.add(tenant)
        session.flush()

    if not session.scalars(select(User).where(User.email == settings.demo_admin_email)).first():
        session.add(
            User(
                tenant_id=tenant.id,
                email=settings.demo_admin_email,
                name="Demo Admin",
                password_hash=hash_password(settings.demo_admin_password),
                role="admin",
            )
        )

    # Policy corpus (embedded for retrieval).
    if not session.scalars(select(PolicyClause).where(PolicyClause.tenant_id == tenant.id)).first():
        for c in POLICY_CLAUSES:
            session.add(
                PolicyClause(
                    tenant_id=tenant.id,
                    clause_ref=c["clause_ref"],
                    title=c["title"],
                    text=c["text"],
                    applies_to=c["applies_to"],
                    embedding=embed_text(f"{c['title']} {c['text']}"),
                )
            )

    created_cases = 0
    for spec in CASE_SPECS:
        # Idempotency: skip if a case for this customer email already exists.
        existing = session.scalars(
            select(Customer).where(Customer.tenant_id == tenant.id, Customer.email == spec["customer"]["email"])
        ).first()
        if existing is not None:
            continue

        cust = Customer(
            tenant_id=tenant.id,
            external_id=f"cust_{spec['key']}",
            email=spec["customer"]["email"],
            name=spec["customer"]["name"],
            order_count=spec["customer"].get("order_count", 1),
            return_count=spec["customer"]["return_count"],
        )
        session.add(cust)
        session.flush()

        od = spec["order"]
        order = Order(
            tenant_id=tenant.id,
            customer_id=cust.id,
            external_order_id=f"#{1000 + created_cases}",
            items=[
                {
                    "sku": f"SKU-{spec['key']}",
                    "title": od["title"],
                    "item_class": od["item_class"],
                    "qty": 1,
                    "price": od["value"],
                }
            ],
            value=od["value"],
            currency="USD",
            fulfillment_state="in_transit",
            carrier=od["carrier"],
            tracking_number=f"TRK{uuid.uuid4().hex[:10].upper()}",
            placed_at=_ago(od["placed_days_ago"]),
        )
        session.add(order)
        session.flush()

        for status, days_ago in spec["tracking"]:
            session.add(
                TrackingEvent(
                    order_id=order.id,
                    carrier=od["carrier"],
                    scan_status=status,
                    location="Facility",
                    scanned_at=_ago(days_ago),
                )
            )

        case = Case(tenant_id=tenant.id, order_id=order.id, customer_id=cust.id, channel="email", status="new")
        session.add(case)
        session.flush()
        session.add(CaseMessage(case_id=case.id, role="customer", body=spec["message"]))
        created_cases += 1

    session.flush()
    return {
        "tenant_id": str(tenant.id),
        "tenant_slug": tenant.slug,
        "cases_created": created_cases,
        "policy_clauses": len(POLICY_CLAUSES),
    }
