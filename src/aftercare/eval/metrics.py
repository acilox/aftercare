"""Eval metrics computed from per-case prediction/ground-truth records."""

from __future__ import annotations


def _safe_div(n: float, d: float) -> float:
    return round(n / d, 4) if d else 0.0


def compute_metrics(records: list[dict]) -> dict:
    """Aggregate the eval metrics from per-case records.

    Each record: {key, pred_intent, pred_action, pred_route, pred_cite,
    pred_abuse, gt_intent, gt_action, gt_route, gt_expects_citation,
    gt_clause_refs, gt_abuse}.
    """

    total = len(records)
    intent_ok = sum(1 for r in records if r["pred_intent"] == r["gt_intent"])
    action_ok = sum(1 for r in records if r["pred_action"] == r["gt_action"])
    route_ok = sum(1 for r in records if r["pred_route"] == r["gt_route"])
    auto = sum(1 for r in records if r["pred_route"] == "auto")

    cite_cases = [r for r in records if r["gt_expects_citation"]]
    cite_ok = sum(1 for r in cite_cases if r["pred_cite"] in r["gt_clause_refs"])

    # Abuse flag: predicted vs ground truth (confusion).
    tp = sum(1 for r in records if r["pred_abuse"] and r["gt_abuse"])
    fp = sum(1 for r in records if r["pred_abuse"] and not r["gt_abuse"])
    fn = sum(1 for r in records if not r["pred_abuse"] and r["gt_abuse"])

    return {
        "total_cases": total,
        "intent_accuracy": _safe_div(intent_ok, total),
        "policy_decision_correctness": _safe_div(action_ok, total),
        "route_accuracy": _safe_div(route_ok, total),
        "containment_rate": _safe_div(auto, total),
        "citation_precision": _safe_div(cite_ok, len(cite_cases)),
        "abuse_precision": _safe_div(tp, tp + fp),
        "abuse_recall": _safe_div(tp, tp + fn),
    }
