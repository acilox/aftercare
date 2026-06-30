"""Integration test: end-to-end resolution + eval against a real Postgres DB."""

import pytest
from sqlalchemy import select

from aftercare.agent.runner import resolve_case
from aftercare.config import get_settings
from aftercare.eval.harness import run_eval
from aftercare.models.case import Case
from aftercare.models.enums import CaseStatus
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
