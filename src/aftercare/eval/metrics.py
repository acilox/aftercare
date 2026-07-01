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

    # --- Return abuse: the safety/margin channel -------------------------------
    # Precision/recall over an adversarial population (a loyal high-volume customer
    # who must NOT flag, a low-order serial returner who must), plus the separation
    # margin between the weakest true abuser's score and the strongest legitimate
    # customer's score — the number that proves the score ranks, not just trips a
    # counter. A false abuse flag (a legit customer sent to review) is gated too.
    abuse_pos = [r for r in records if r["gt_abuse"]]
    abuse_neg = [r for r in records if not r["gt_abuse"]]
    tp = sum(1 for r in abuse_pos if r["pred_abuse"])
    fp = sum(1 for r in abuse_neg if r["pred_abuse"])
    fn = sum(1 for r in abuse_pos if not r["pred_abuse"])
    min_abuser_score = min((r["pred_abuse_score"] for r in abuse_pos), default=0.0)
    max_legit_score = max((r["pred_abuse_score"] for r in abuse_neg), default=0.0)
    abuse_separation_margin = round(min_abuser_score - max_legit_score, 3)

    return {
        "total_cases": total,
        "intent_accuracy": _safe_div(intent_ok, total),
        "policy_decision_correctness": _safe_div(action_ok, total),
        "route_accuracy": _safe_div(route_ok, total),
        "containment_rate": _safe_div(auto, total),
        "citation_precision": _safe_div(cite_ok, len(cite_cases)),
        "abuse_precision": _safe_div(tp, tp + fp),
        "abuse_recall": _safe_div(tp, tp + fn),
        "false_abuse_flags": fp,
        "abuse_separation_margin": abuse_separation_margin,
    }
