"""ORM models. Importing this package registers every table on ``Base.metadata``."""

from aftercare.models.audit import AuditLog
from aftercare.models.case import Case, CaseMessage
from aftercare.models.connector_account import ConnectorAccount
from aftercare.models.enums import (
    Actor,
    CaseIntent,
    CaseStatus,
    FulfillmentState,
    OfferType,
    ResolutionAction,
    ReviewStatus,
)
from aftercare.models.evaluation import EvalCase, EvalRun
from aftercare.models.order import Customer, Order, TrackingEvent
from aftercare.models.policy import PolicyDefinition, PolicyVersion
from aftercare.models.policy_clause import PolicyClause
from aftercare.models.resolution import AbuseSignal, Claim, Resolution, SaveOffer
from aftercare.models.review import ReviewAction, ReviewTask
from aftercare.models.tenant import Tenant
from aftercare.models.user import User

__all__ = [
    "AuditLog",
    "Case",
    "CaseMessage",
    "ConnectorAccount",
    "Customer",
    "Order",
    "TrackingEvent",
    "PolicyClause",
    "PolicyDefinition",
    "PolicyVersion",
    "Resolution",
    "SaveOffer",
    "AbuseSignal",
    "Claim",
    "ReviewTask",
    "ReviewAction",
    "EvalRun",
    "EvalCase",
    "Tenant",
    "User",
    # enums
    "Actor",
    "CaseIntent",
    "CaseStatus",
    "FulfillmentState",
    "OfferType",
    "ResolutionAction",
    "ReviewStatus",
]
