"""Runner: build the scope, route it, act (or queue for a human), and audit.

This is where the loop meets the world. On the ``auto`` route the agent executes
the resolution through the adapter bundle and closes the case; on ``hitl`` it
records the proposal and opens a review task. Every outcome writes a hash-chained
audit row.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from aftercare.adapters import build_adapters
from aftercare.agent.context import CaseContext
from aftercare.agent.loop import build_case_scope
from aftercare.config import get_settings
from aftercare.contracts.case_scope import CaseScope
from aftercare.models.case import CaseMessage
from aftercare.models.enums import CaseStatus, ResolutionAction, ReviewStatus
from aftercare.models.policy import PolicyDefinition, PolicyVersion
from aftercare.models.resolution import AbuseSignal, Claim, Resolution, SaveOffer
from aftercare.models.review import ReviewTask
from aftercare.policy.engine import evaluate_routing
from aftercare.services.audit import write_audit


def _default_rules() -> list[dict]:
    """Built-in routing, with the auto-approve refund line read from settings
    (``REFUND_AUTO_THRESHOLD_USD``) rather than a hardcoded literal. Mirrors
    policies/routing.yaml. First match wins."""

    threshold = get_settings().refund_auto_threshold_usd
    return [
        {"id": "abuse-to-human", "when": {"abuse_flag": True}, "route": "hitl", "reason": "return abuse flagged"},
        {
            "id": "escalations-to-human",
            "when": {"action": "escalate"},
            "route": "hitl",
            "reason": "policy exception / ineligible",
        },
        {
            "id": "big-refund-to-human",
            "when": {"action": "refund", "refund_above": threshold},
            "route": "hitl",
            "reason": "refund over auto-approve threshold",
        },
        {
            "id": "low-confidence-to-human",
            "when": {"confidence_below": 0.55},
            "route": "hitl",
            "reason": "low confidence",
        },
        {"id": "default-auto", "when": {}, "route": "auto", "reason": "within policy — auto-resolved"},
    ]


# Back-compat alias: the shipped default rule set (evaluated with current settings).
DEFAULT_RULES: list[dict] = _default_rules()


@dataclass
class ResolveResult:
    scope: CaseScope
    route: str
    matched_rule_id: str
    reason: str
    action_refs: dict = field(default_factory=dict)


def _load_rules(session: Session, tenant_id: uuid.UUID) -> list[dict]:
    pd = session.scalars(select(PolicyDefinition).where(PolicyDefinition.tenant_id == tenant_id)).first()
    if pd is None:
        return _default_rules()
    pv = session.scalars(
        select(PolicyVersion).where(PolicyVersion.policy_id == pd.id, PolicyVersion.version == pd.active_version)
    ).first()
    return pv.rules if pv and pv.rules else _default_rules()


def _execute(scope: CaseScope, ctx: CaseContext) -> dict:
    """Run the resolution's external actions through the adapter bundle."""

    adapters = build_adapters(ctx.settings)
    res = scope.resolution
    refs: dict = {}
    if res is None:
        return refs
    order_ref = scope.order_state.external_order_id or "unknown"
    cust_ref = ctx.customer.external_id if ctx.customer else "unknown"

    if res.action == ResolutionAction.REFUND:
        refs["refund_ref"] = adapters.commerce.issue_refund(
            order_ref, float(res.order_fact.get("refund_amount", scope.order_state.value))
        )
        refs["label_ref"] = adapters.commerce.issue_return_label(order_ref)
    elif res.action == ResolutionAction.EXCHANGE:
        refs["exchange_ref"] = adapters.commerce.create_exchange(order_ref, {"reason": "exchange"})
        refs["label_ref"] = adapters.commerce.issue_return_label(order_ref)
    elif res.action == ResolutionAction.STORE_CREDIT:
        refs["credit_ref"] = adapters.commerce.issue_store_credit(cust_ref, scope.order_state.value)
    elif res.action == ResolutionAction.REPLACE:
        refs["replace_ref"] = adapters.commerce.create_exchange(order_ref, {"replace": True})
    elif res.action == ResolutionAction.CLAIM:
        refs["claim_ref"] = adapters.tracking.open_claim(
            scope.order_state.carrier or "carrier", scope.order_state.tracking_number or "unknown"
        )
        refs["replace_ref"] = adapters.commerce.create_exchange(order_ref, {"replace": True})

    if res.customer_reply:
        refs["reply_ref"] = adapters.helpdesk.send_reply(str(ctx.case.id), res.customer_reply)
    return refs


def resolve_case(session: Session, case_id: uuid.UUID) -> ResolveResult:
    ctx = CaseContext.load(session, case_id)
    scope, abuse_flagged = build_case_scope(ctx)
    rules = _load_rules(session, ctx.tenant_id)
    decision = evaluate_routing(rules, scope, abuse_flagged=abuse_flagged)

    # Persist scope snapshot + classification on the case.
    case = ctx.case
    case.intent = scope.intent.value
    case.confidence = scope.confidence
    scope.escalation_reason = decision.reason if decision.route == "hitl" else None
    case.escalation_reason = scope.escalation_reason
    case.scope_json = scope.model_dump_json_safe()

    # Persist risk signals + save offer (proposal) regardless of route.
    for sig in scope.risk.signals:
        session.add(
            AbuseSignal(case_id=case.id, signal=sig, score=scope.risk.abuse_score, evidence=scope.risk.evidence)
        )
    if scope.resolution and scope.resolution.save_offer:
        so = scope.resolution.save_offer
        session.add(SaveOffer(case_id=case.id, offer_type=so.offer_type.value, value=so.value, accepted=None))

    action_refs: dict = {}
    if decision.route == "auto":
        action_refs = _execute(scope, ctx)
        if scope.resolution and scope.resolution.action == ResolutionAction.CLAIM and action_refs.get("claim_ref"):
            session.add(
                Claim(
                    case_id=case.id,
                    carrier=scope.order_state.carrier or "carrier",
                    claim_ref=action_refs["claim_ref"],
                    status="opened",
                )
            )
        res = scope.resolution
        session.add(
            Resolution(
                case_id=case.id,
                action=res.action.value if res else ResolutionAction.ESCALATE.value,
                cited_clause_id=uuid.UUID(res.cited_clause_id) if res and res.cited_clause_id else None,
                order_fact=res.order_fact if res else {},
                customer_reply=res.customer_reply if res else "",
                refund_avoided_usd=res.refund_avoided_usd if res else 0.0,
                actor="agent",
                detail=action_refs,
            )
        )
        if res and res.customer_reply:
            session.add(CaseMessage(case_id=case.id, role="agent", body=res.customer_reply))
        case.status = CaseStatus.RESOLVED.value
    else:
        # Record the proposal (not executed) and open a review task.
        res = scope.resolution
        session.add(
            Resolution(
                case_id=case.id,
                action=res.action.value if res else ResolutionAction.ESCALATE.value,
                cited_clause_id=uuid.UUID(res.cited_clause_id) if res and res.cited_clause_id else None,
                order_fact=res.order_fact if res else {},
                customer_reply=res.customer_reply if res else "",
                refund_avoided_usd=0.0,
                actor="agent",
                detail={"proposed": True},
            )
        )
        session.add(ReviewTask(case_id=case.id, status=ReviewStatus.OPEN.value, reason=decision.reason))
        case.status = CaseStatus.NEEDS_REVIEW.value

    write_audit(
        session,
        tenant_id=ctx.tenant_id,
        case_id=case.id,
        action=f"case.{decision.route}",
        actor="agent",
        after={
            "intent": scope.intent.value,
            "action": scope.resolution.action.value if scope.resolution else None,
            "route": decision.route,
            "rule": decision.matched_rule_id,
            "confidence": scope.confidence,
            "refs": action_refs,
        },
        meta={"reason": decision.reason},
    )
    session.flush()
    return ResolveResult(
        scope=scope,
        route=decision.route,
        matched_rule_id=decision.matched_rule_id,
        reason=decision.reason,
        action_refs=action_refs,
    )


def execute_approved(session: Session, case_id: uuid.UUID) -> dict:
    """Execute a HITL-approved case: actually run the proposed resolution's adapter
    actions, record the refs on the existing Resolution, and resolve the case.

    Without this, a human clicking "approve" only flipped a status flag — the
    refund/replacement/claim was never issued and the customer never heard back.
    """

    ctx = CaseContext.load(session, case_id)
    scope, _abuse = build_case_scope(ctx)
    refs = _execute(scope, ctx)

    res = session.scalars(select(Resolution).where(Resolution.case_id == case_id)).first()
    if res is not None:
        res.actor = "human"
        res.detail = refs
        if scope.resolution:
            res.refund_avoided_usd = scope.resolution.refund_avoided_usd
    if (
        scope.resolution
        and scope.resolution.action == ResolutionAction.CLAIM
        and refs.get("claim_ref")
        and not session.scalars(select(Claim).where(Claim.case_id == case_id)).first()
    ):
        session.add(
            Claim(
                case_id=case_id,
                carrier=scope.order_state.carrier or "carrier",
                claim_ref=refs["claim_ref"],
                status="opened",
            )
        )
    if scope.resolution and scope.resolution.customer_reply:
        session.add(CaseMessage(case_id=case_id, role="agent", body=scope.resolution.customer_reply))
    ctx.case.status = CaseStatus.RESOLVED.value

    write_audit(
        session,
        tenant_id=ctx.tenant_id,
        case_id=case_id,
        action="case.execute_approved",
        actor="human",
        after={"action": scope.resolution.action.value if scope.resolution else None, "refs": refs},
        meta={"reason": "human approved the proposed resolution"},
    )
    session.flush()
    return refs
