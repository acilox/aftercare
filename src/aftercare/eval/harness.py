"""Run the backtest: replay the agent over seeded cases, score vs ground truth.

Eval is read-only over the agent (it builds the scope + routing decision without
executing actions), so it is deterministic and side-effect free apart from
persisting the EvalRun + EvalCase rows.
"""

from __future__ import annotations

import datetime as _dt

from sqlalchemy import select
from sqlalchemy.orm import Session

from aftercare.agent.context import CaseContext
from aftercare.agent.loop import build_case_scope
from aftercare.agent.runner import _load_rules
from aftercare.eval.metrics import compute_metrics
from aftercare.models.case import Case
from aftercare.models.evaluation import EvalCase, EvalRun
from aftercare.models.order import Customer
from aftercare.models.tenant import Tenant
from aftercare.policy.engine import evaluate_routing
from aftercare.synthetic.generator import CASE_SPECS


def run_eval(session: Session, tenant_slug: str) -> tuple[dict, list[dict]]:
    tenant = session.scalars(select(Tenant).where(Tenant.slug == tenant_slug)).first()
    if tenant is None:
        raise ValueError(f"tenant {tenant_slug} not seeded — run `aftercare demo` first")
    rules = _load_rules(session, tenant.id)

    records: list[dict] = []
    for spec in CASE_SPECS:
        cust = session.scalars(
            select(Customer).where(Customer.tenant_id == tenant.id, Customer.email == spec["customer"]["email"])
        ).first()
        if cust is None:
            continue
        case = session.scalars(select(Case).where(Case.customer_id == cust.id)).first()
        if case is None:
            continue

        ctx = CaseContext.load(session, case.id)
        scope, abuse_flagged = build_case_scope(ctx)
        decision = evaluate_routing(rules, scope, abuse_flagged=abuse_flagged)
        gt = spec["ground_truth"]
        records.append(
            {
                "key": spec["key"],
                "pred_intent": scope.intent.value,
                "pred_action": scope.resolution.action.value if scope.resolution else "escalate",
                "pred_route": decision.route,
                "pred_cite": scope.resolution.cited_clause_ref if scope.resolution else None,
                "pred_abuse": abuse_flagged,
                "pred_abuse_score": scope.risk.abuse_score,
                "gt_intent": gt["intent"],
                "gt_action": gt["action"],
                "gt_route": gt["route"],
                "gt_expects_citation": gt["expects_citation"],
                "gt_clause_refs": gt["clause_refs"],
                "gt_abuse": bool(gt.get("abuse", False)),
            }
        )

    metrics = compute_metrics(records)
    run = EvalRun(started_at=_dt.datetime.now(_dt.UTC), dataset_name="synthetic-v1", metrics=metrics)
    session.add(run)
    session.flush()
    for r in records:
        session.add(
            EvalCase(
                eval_run_id=run.id,
                case_ref=r["key"],
                predictions={k: r[k] for k in ("pred_intent", "pred_action", "pred_route", "pred_cite", "pred_abuse")},
                ground_truth={
                    k: r[k]
                    for k in ("gt_intent", "gt_action", "gt_route", "gt_expects_citation", "gt_clause_refs", "gt_abuse")
                },
                scores={
                    "intent_ok": r["pred_intent"] == r["gt_intent"],
                    "action_ok": r["pred_action"] == r["gt_action"],
                    "route_ok": r["pred_route"] == r["gt_route"],
                },
            )
        )
    session.flush()
    return metrics, records
