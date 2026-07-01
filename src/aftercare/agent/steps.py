"""Agent steps: classify -> track -> retrieve_policy -> risk -> resolve.

Each step is a pure function over the AgentContext returning a typed fragment of
the CaseScope. Decisions are rule-grounded and cited; the LLM (when enabled) only
polishes the customer-facing wording.
"""

from __future__ import annotations

import datetime as _dt

from aftercare.agent.context import CaseContext
from aftercare.contracts.case_scope import OrderState, PolicyEval, ResolutionPlan, RiskAssessment, SaveOfferPlan
from aftercare.models.enums import CaseIntent, FulfillmentState, OfferType, ResolutionAction
from aftercare.providers.intent import classify_intent
from aftercare.retrieval.retriever import retrieve_policy_clause
from aftercare.scoring import abuse_score


def _now() -> _dt.datetime:
    return _dt.datetime.now(_dt.UTC)


def _days_since(ts: _dt.datetime | None) -> int | None:
    if ts is None:
        return None
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=_dt.UTC)
    return (_now() - ts).days


def _parse_iso(value: str | None) -> _dt.datetime | None:
    if not value:
        return None
    try:
        return _dt.datetime.fromisoformat(value)
    except ValueError:
        return None


# ---- step 1: classify -------------------------------------------------------


def step_classify(ctx: CaseContext) -> tuple[CaseIntent, float]:
    return classify_intent(ctx.message_text)


# ---- step 2: track ----------------------------------------------------------


def step_track(ctx: CaseContext) -> OrderState:
    o = ctx.order
    if o is None:
        return OrderState()
    state = OrderState(
        order_id=str(o.id),
        external_order_id=o.external_order_id,
        items=o.items or [],
        value=o.value,
        currency=o.currency,
        fulfillment_state=o.fulfillment_state,
        carrier=o.carrier,
        tracking_number=o.tracking_number,
    )
    if ctx.tracking:
        last = ctx.tracking[-1]
        state.last_scan = last.scan_status
        state.last_scan_at = last.scanned_at.isoformat()
        days = _days_since(last.scanned_at)
        state.days_since_last_scan = days
        delivered_ev = next((t for t in ctx.tracking if t.scan_status.lower() == "delivered"), None)
        if delivered_ev is not None:
            state.fulfillment_state = FulfillmentState.DELIVERED.value
            state.eta_pred = "delivered"
            state.delivered_at = delivered_ev.scanned_at.isoformat()
        elif days is not None and days >= ctx.settings.lost_parcel_no_scan_days:
            state.fulfillment_state = FulfillmentState.LOST.value
            state.eta_pred = "no movement — likely lost"
        else:
            state.fulfillment_state = FulfillmentState.IN_TRANSIT.value
            eta = last.scanned_at + _dt.timedelta(days=2)
            state.eta_pred = eta.date().isoformat()
    return state


# ---- step 3: retrieve governing policy clause -------------------------------


def _item_class(order_state: OrderState) -> str | None:
    if order_state.items:
        return order_state.items[0].get("item_class")
    return None


def step_retrieve_policy(ctx: CaseContext, intent: CaseIntent, order_state: OrderState) -> PolicyEval:
    reason = intent.value
    item_class = _item_class(order_state)
    clause, _score = retrieve_policy_clause(
        ctx.session,
        ctx.tenant_id,
        query_text=f"{intent.value} {ctx.message_text}",
        item_class=item_class,
        reason=reason,
    )
    if clause is None:
        return PolicyEval(reason="no governing policy clause found")

    applies = clause.applies_to or {}
    window_days = int(applies.get("window_days", 30))
    # The return/warranty window runs from DELIVERY, not order placement — a slow
    # transit must not eat the customer's window (policy text says "within N days
    # of delivery"). Fall back to placed_at only when there's no delivery scan.
    clock_start = _parse_iso(order_state.delivered_at) or (ctx.order.placed_at if ctx.order else None)
    days_since_delivery = _days_since(clock_start)
    within_window = days_since_delivery is not None and days_since_delivery <= window_days
    final_sale = bool(applies.get("final_sale", False))
    item_ok = (
        (item_class is None) or (not applies.get("item_classes")) or (item_class in applies.get("item_classes", []))
    )
    eligible = within_window and item_ok and not final_sale

    if final_sale:
        reason_text = f"{clause.clause_ref}: item is final sale — not eligible"
    elif not within_window:
        reason_text = (
            f"{clause.clause_ref}: outside the {window_days}-day window (delivered {days_since_delivery}d ago)"
        )
    elif not item_ok:
        reason_text = f"{clause.clause_ref}: item class not eligible"
    else:
        reason_text = f"{clause.clause_ref}: eligible — within {window_days}-day window"

    return PolicyEval(
        within_window=within_window,
        item_eligible=eligible,
        reason=reason_text,
        cited_clause_ref=clause.clause_ref,
        cited_clause_id=str(clause.id),
    )


# ---- step 4: risk (return abuse) -------------------------------------------


def step_risk(ctx: CaseContext) -> tuple[RiskAssessment, bool]:
    c = ctx.customer
    if c is None:
        return RiskAssessment(), False
    flag_count = ctx.settings.abuse_returns_flag_count
    window = ctx.settings.abuse_returns_window_days
    score = abuse_score(return_count=c.return_count, order_count=c.order_count, flag_count=flag_count)
    flagged = score >= ctx.settings.abuse_score_threshold
    return_rate = round(c.return_count / max(c.order_count, 1), 3)
    signals = []
    if flagged:
        signals.append(
            f"return_abuse (score {score}: {c.return_count} returns / {c.order_count} orders "
            f"= {int(return_rate * 100)}% return rate, {window}d window)"
        )
    return (
        RiskAssessment(
            abuse_score=score,
            signals=signals,
            evidence={
                "return_count": c.return_count,
                "order_count": c.order_count,
                "return_rate": return_rate,
                "flag_count": flag_count,
                "threshold": ctx.settings.abuse_score_threshold,
                "window_days": window,
            },
        ),
        flagged,
    )


# ---- step 5: resolve --------------------------------------------------------


def step_resolve(
    ctx: CaseContext,
    intent: CaseIntent,
    order_state: OrderState,
    policy_eval: PolicyEval,
    risk: RiskAssessment,
) -> ResolutionPlan:
    cite = policy_eval.cited_clause_ref
    cid = policy_eval.cited_clause_id

    # Proactive lost-parcel handling overrides WISMO/claim intent.
    if order_state.fulfillment_state == FulfillmentState.LOST.value:
        return ResolutionPlan(
            action=ResolutionAction.CLAIM,
            cited_clause_ref=cite,
            cited_clause_id=cid,
            order_fact={"days_since_last_scan": order_state.days_since_last_scan, "carrier": order_state.carrier},
            customer_reply=(
                f"Your package hasn't scanned in {order_state.days_since_last_scan} days, so I've opened a "
                f"carrier claim and am shipping a replacement today — you won't be charged again."
            ),
        )

    if intent == CaseIntent.WISMO:
        if order_state.eta_pred == "delivered":
            reply = "Good news — tracking shows your order was delivered. Want me to help locate it?"
        elif order_state.eta_pred:
            reply = f"Your order is in transit (last scan: {order_state.last_scan}) and is estimated to arrive {order_state.eta_pred}."
        else:
            reply = "Let me check on your order — I don't have a tracking scan yet; I'll follow up shortly."
        return ResolutionPlan(
            action=ResolutionAction.INFORM, order_fact={"eta": order_state.eta_pred}, customer_reply=reply
        )

    if intent == CaseIntent.DAMAGED:
        # A damaged/defective claim still has to be inside the reporting window
        # (§3.1: within 30 days of delivery) — a late report goes to a human.
        if not policy_eval.item_eligible:
            return _decline(policy_eval, order_state)
        return ResolutionPlan(
            action=ResolutionAction.REPLACE,
            cited_clause_ref=cite,
            cited_clause_id=cid,
            order_fact={"reason": "damaged on arrival"},
            customer_reply=f"So sorry it arrived damaged — under {cite or 'our policy'} I'm shipping a free replacement now.",
        )

    if intent == CaseIntent.EXCHANGE:
        if policy_eval.item_eligible:
            return ResolutionPlan(
                action=ResolutionAction.EXCHANGE,
                cited_clause_ref=cite,
                cited_clause_id=cid,
                order_fact={"refund_amount": 0.0},
                refund_avoided_usd=order_state.value,
                customer_reply=(
                    f"Happy to exchange that — under {cite or 'our policy'} it's within the window. I'll ship the "
                    f"replacement free today and email a prepaid return label. No refund needed."
                ),
            )
        return _decline(policy_eval, order_state)

    if intent == CaseIntent.RETURN:
        if policy_eval.item_eligible:
            credit = round(order_state.value * 1.1, 2)
            return ResolutionPlan(
                action=ResolutionAction.REFUND,
                cited_clause_ref=cite,
                cited_clause_id=cid,
                order_fact={"refund_amount": order_state.value},
                save_offer=SaveOfferPlan(
                    offer_type=OfferType.STORE_CREDIT,
                    value=credit,
                    message=f"Before you go — want ${credit:.2f} in store credit (10% extra) instead of the refund?",
                ),
                customer_reply=(
                    f"You're within our {cite or 'return'} window. I can refund you — or give you ${credit:.2f} in "
                    f"store credit (10% more) if you'd rather. Your call; either way I'll email a prepaid label."
                ),
            )
        return _decline(policy_eval, order_state)

    if intent == CaseIntent.CLAIM:
        # An explicit lost/stolen claim must map to a governing clause (§4.1). If no
        # eligible clause applies (e.g. final-sale item, or no policy found), a human
        # decides rather than auto-shipping a replacement.
        if not policy_eval.item_eligible:
            return _decline(policy_eval, order_state)
        return ResolutionPlan(
            action=ResolutionAction.CLAIM,
            cited_clause_ref=cite,
            cited_clause_id=cid,
            order_fact={"carrier": order_state.carrier},
            customer_reply="I've opened a carrier claim and am shipping a replacement today.",
        )

    return ResolutionPlan(
        action=ResolutionAction.ESCALATE,
        order_fact={"intent": intent.value},
        customer_reply="Thanks for reaching out — a teammate will follow up shortly.",
    )


def _decline(policy_eval: PolicyEval, order_state: OrderState) -> ResolutionPlan:
    return ResolutionPlan(
        action=ResolutionAction.ESCALATE,
        cited_clause_ref=policy_eval.cited_clause_ref,
        cited_clause_id=policy_eval.cited_clause_id,
        order_fact={"ineligible_reason": policy_eval.reason},
        customer_reply=f"I looked into this — {policy_eval.reason}. Let me get a teammate to see what we can do.",
    )
