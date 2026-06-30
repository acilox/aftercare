"""Unit tests for embeddings + the policy engine + encryption (no DB)."""

import pytest

from aftercare.contracts.case_scope import CaseScope, OrderState, ResolutionPlan
from aftercare.models.enums import CaseIntent, ResolutionAction
from aftercare.policy.engine import evaluate_routing
from aftercare.policy.loader import load_rules_from_yaml
from aftercare.retrieval.embeddings import cosine, embed_text
from aftercare.security.encryption import decrypt_value, encrypt_value, mask_secret

RULES_YAML = """
rules:
  - id: abuse
    when: { abuse_flag: true }
    route: hitl
    reason: abuse
  - id: big-refund
    when: { action: refund, refund_above: 150 }
    route: hitl
    reason: big refund
  - id: default
    when: {}
    route: auto
    reason: ok
"""


@pytest.mark.unit
def test_embeddings_deterministic_and_normalized():
    a = embed_text("returns within 30 days")
    b = embed_text("returns within 30 days")
    assert a == b  # deterministic across calls
    assert cosine(a, b) == pytest.approx(1.0, abs=1e-6)
    assert cosine(a, embed_text("lost in transit carrier claim")) < 0.99


@pytest.mark.unit
def test_encryption_roundtrip_and_mask():
    token = encrypt_value("shpat_supersecret")
    assert decrypt_value(token) == "shpat_supersecret"
    assert mask_secret("shpat_supersecret").endswith("cret")


def _scope(action, *, refund=0.0, conf=0.9):
    return CaseScope(
        case_id="x",
        intent=CaseIntent.RETURN,
        order_state=OrderState(value=refund),
        resolution=ResolutionPlan(action=action, order_fact={"refund_amount": refund}),
        confidence=conf,
    )


@pytest.mark.unit
def test_policy_routing_first_match_wins():
    rules, sha = load_rules_from_yaml(RULES_YAML)
    assert len(sha) == 64

    # abuse always wins
    d = evaluate_routing(rules, _scope(ResolutionAction.REFUND, refund=10), abuse_flagged=True)
    assert d.route == "hitl" and d.matched_rule_id == "abuse"

    # big refund -> hitl
    d = evaluate_routing(rules, _scope(ResolutionAction.REFUND, refund=320), abuse_flagged=False)
    assert d.route == "hitl" and d.matched_rule_id == "big-refund"

    # small refund -> auto (default)
    d = evaluate_routing(rules, _scope(ResolutionAction.REFUND, refund=40), abuse_flagged=False)
    assert d.route == "auto" and d.matched_rule_id == "default"
