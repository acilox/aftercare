"""`CaseScope` — the single typed artifact the agent produces per case.

Intake produces it; the policy engine routes on it; the console renders it; the
eval harness scores it. Everything downstream reads this contract.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from aftercare.models.enums import CaseIntent, OfferType, ResolutionAction


class OrderState(BaseModel):
    order_id: str | None = None
    external_order_id: str | None = None
    items: list[dict] = Field(default_factory=list)
    value: float = 0.0
    currency: str = "USD"
    fulfillment_state: str = "unfulfilled"
    carrier: str | None = None
    tracking_number: str | None = None
    last_scan: str | None = None
    last_scan_at: str | None = None
    delivered_at: str | None = None  # ISO ts of the delivered scan — the return window's clock start
    days_since_last_scan: int | None = None
    eta_pred: str | None = None


class PolicyEval(BaseModel):
    within_window: bool = False
    item_eligible: bool = False
    reason: str = ""
    cited_clause_ref: str | None = None
    cited_clause_id: str | None = None


class SaveOfferPlan(BaseModel):
    offer_type: OfferType
    value: float
    message: str


class ResolutionPlan(BaseModel):
    action: ResolutionAction
    cited_clause_ref: str | None = None
    cited_clause_id: str | None = None
    order_fact: dict = Field(default_factory=dict)
    save_offer: SaveOfferPlan | None = None
    refund_avoided_usd: float = 0.0
    claim_ref: str | None = None
    customer_reply: str = ""


class RiskAssessment(BaseModel):
    abuse_score: float = 0.0
    signals: list[str] = Field(default_factory=list)
    evidence: dict = Field(default_factory=dict)


class CaseScope(BaseModel):
    case_id: str
    intent: CaseIntent = CaseIntent.OTHER
    order_state: OrderState = Field(default_factory=OrderState)
    policy_eval: PolicyEval = Field(default_factory=PolicyEval)
    resolution: ResolutionPlan | None = None
    risk: RiskAssessment = Field(default_factory=RiskAssessment)
    confidence: float = 0.0
    escalation_reason: str | None = None

    def model_dump_json_safe(self) -> dict:
        """JSONB-safe dict for persistence on ``Case.scope_json``."""

        return self.model_dump(mode="json")
