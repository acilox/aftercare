"""The agent loop: walk the steps, assemble a CaseScope. Pure (reads only)."""

from __future__ import annotations

from aftercare.agent.context import CaseContext
from aftercare.agent.steps import step_classify, step_resolve, step_retrieve_policy, step_risk, step_track
from aftercare.contracts.case_scope import CaseScope


def build_case_scope(ctx: CaseContext) -> tuple[CaseScope, bool]:
    """Run the agent loop and return ``(scope, abuse_flagged)``."""

    intent, intent_conf = step_classify(ctx)
    order_state = step_track(ctx)
    policy_eval = step_retrieve_policy(ctx, intent, order_state)
    risk, abuse_flagged = step_risk(ctx)
    resolution = step_resolve(ctx, intent, order_state, policy_eval, risk)

    has_clause = 1.0 if policy_eval.cited_clause_id else 0.0
    confidence = round(intent_conf * (0.7 + 0.3 * has_clause), 2)

    scope = CaseScope(
        case_id=str(ctx.case.id),
        intent=intent,
        order_state=order_state,
        policy_eval=policy_eval,
        resolution=resolution,
        risk=risk,
        confidence=confidence,
    )
    return scope, abuse_flagged
