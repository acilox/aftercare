"""Integration test: end-to-end resolution + eval against a real Postgres DB."""

import pytest
from sqlalchemy import select

from aftercare.agent.runner import execute_approved, resolve_case
from aftercare.config import get_settings
from aftercare.eval.harness import run_eval
from aftercare.models.case import Case
from aftercare.models.enums import CaseStatus
from aftercare.models.resolution import Resolution
from aftercare.models.tenant import Tenant


@pytest.mark.integration
def test_pipeline_resolves_and_routes(seeded_session):
    s = seeded_session
    settings = get_settings()
    tenant = s.scalars(select(Tenant).where(Tenant.slug == settings.demo_brand_slug)).first()
    assert tenant is not None

    cases = list(s.scalars(select(Case).where(Case.tenant_id == tenant.id, Case.status == "new")))
    assert cases, "demo cases should be seeded"

    routes: dict[str, str] = {}
    for c in cases:
        result = resolve_case(s, c.id)
        routes[c.scope_json["intent"] if c.scope_json else "?"] = result.route
        assert c.status in (CaseStatus.RESOLVED.value, CaseStatus.NEEDS_REVIEW.value)
    s.commit()

    # At least one auto-contained and one human-routed case exist.
    statuses = [c.status for c in s.scalars(select(Case).where(Case.tenant_id == tenant.id))]
    assert CaseStatus.RESOLVED.value in statuses
    assert CaseStatus.NEEDS_REVIEW.value in statuses


@pytest.mark.integration
def test_eval_metrics_meet_bar(seeded_session):
    s = seeded_session
    settings = get_settings()
    # resolve first so the store is realistic, then backtest (eval is independent/pure)
    metrics, records = run_eval(s, settings.demo_brand_slug)
    assert metrics["total_cases"] >= 6
    assert metrics["intent_accuracy"] >= 0.75
    assert metrics["policy_decision_correctness"] >= 0.75
    assert metrics["route_accuracy"] >= 0.75
    assert metrics["abuse_recall"] == 1.0  # never miss a planted abuser
    assert metrics["false_abuse_flags"] == 0  # never flag a legitimate customer
    assert metrics["abuse_separation_margin"] > 0  # abusers rank above legit customers


@pytest.mark.integration
def test_hitl_approval_executes_the_resolution(seeded_session):
    """Approving a HITL case must actually run the adapter actions, not just flip
    a status flag — the Resolution row gets real refs and is marked human-actioned."""
    s = seeded_session
    settings = get_settings()
    tenant = s.scalars(select(Tenant).where(Tenant.slug == settings.demo_brand_slug)).first()

    # Resolve everything, then find a case that routed to review.
    for c in list(s.scalars(select(Case).where(Case.tenant_id == tenant.id, Case.status == "new"))):
        resolve_case(s, c.id)
    s.flush()
    review_case = s.scalars(
        select(Case).where(Case.tenant_id == tenant.id, Case.status == CaseStatus.NEEDS_REVIEW.value)
    ).first()
    assert review_case is not None

    # Before approval: the proposal is recorded but not executed.
    res = s.scalars(select(Resolution).where(Resolution.case_id == review_case.id)).first()
    assert res.detail == {"proposed": True}

    refs = execute_approved(s, review_case.id)
    s.flush()
    assert refs, "approval should produce adapter action refs"
    res2 = s.scalars(select(Resolution).where(Resolution.case_id == review_case.id)).first()
    assert res2.actor == "human"
    assert res2.detail != {"proposed": True}
    assert review_case.status == CaseStatus.RESOLVED.value
