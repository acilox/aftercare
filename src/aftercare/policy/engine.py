"""Evaluate a CaseScope against routing rules. First match wins.

Supported conditions in a rule's ``when`` block:
  - ``intent``: exact match on the case intent
  - ``action``: exact match on the planned resolution action
  - ``refund_above``: planned refund amount strictly greater than N
  - ``abuse_flag``: True/False — whether the abuse score crossed the flag line
  - ``confidence_below``: agent confidence strictly less than N
An empty ``when`` always matches (use it for the default rule, listed last).
"""

from __future__ import annotations

from dataclasses import dataclass

from aftercare.contracts.case_scope import CaseScope
from aftercare.models.enums import ResolutionAction


@dataclass(frozen=True)
class PolicyDecision:
    route: str  # auto | hitl
    matched_rule_id: str
    reason: str


def _refund_amount(scope: CaseScope) -> float:
    res = scope.resolution
    if res and res.action in (ResolutionAction.REFUND,):
        return float(res.order_fact.get("refund_amount", scope.order_state.value))
    return 0.0


def _matches(when: dict, scope: CaseScope, *, abuse_flagged: bool) -> bool:
    if not when:
        return True
    res = scope.resolution
    if "intent" in when and scope.intent.value != when["intent"]:
        return False
    if "action" in when and (res is None or res.action.value != when["action"]):
        return False
    if "refund_above" in when and not (_refund_amount(scope) > float(when["refund_above"])):
        return False
    if "abuse_flag" in when and bool(when["abuse_flag"]) != abuse_flagged:
        return False
    if "confidence_below" in when and not (scope.confidence < float(when["confidence_below"])):
        return False
    return True


def evaluate_routing(rules: list[dict], scope: CaseScope, *, abuse_flagged: bool) -> PolicyDecision:
    for rule in rules:
        if _matches(rule.get("when", {}), scope, abuse_flagged=abuse_flagged):
            return PolicyDecision(
                route=rule["route"], matched_rule_id=rule["id"], reason=rule.get("reason", rule["id"])
            )
    # No rule matched (no default present): fail safe to human review.
    return PolicyDecision(route="hitl", matched_rule_id="__no_match__", reason="no routing rule matched")
