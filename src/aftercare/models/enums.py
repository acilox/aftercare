"""JSON-stable string enums shared across the API + DB + agent layers."""

from __future__ import annotations

from enum import Enum


class CaseIntent(str, Enum):
    WISMO = "wismo"
    RETURN = "return"
    EXCHANGE = "exchange"
    DAMAGED = "damaged"
    CLAIM = "claim"
    OTHER = "other"


class CaseStatus(str, Enum):
    NEW = "new"
    RESOLVED = "resolved"
    NEEDS_REVIEW = "needs_review"
    CLOSED = "closed"


class FulfillmentState(str, Enum):
    UNFULFILLED = "unfulfilled"
    FULFILLED = "fulfilled"
    IN_TRANSIT = "in_transit"
    DELIVERED = "delivered"
    LOST = "lost"


class ResolutionAction(str, Enum):
    INFORM = "inform"
    REFUND = "refund"
    EXCHANGE = "exchange"
    STORE_CREDIT = "store_credit"
    REPLACE = "replace"
    CLAIM = "claim"
    ESCALATE = "escalate"


class OfferType(str, Enum):
    EXCHANGE = "exchange"
    STORE_CREDIT = "store_credit"


class ReviewStatus(str, Enum):
    OPEN = "open"
    APPROVED = "approved"
    REJECTED = "rejected"
    EDITED = "edited"


class Actor(str, Enum):
    AGENT = "agent"
    HUMAN = "human"
