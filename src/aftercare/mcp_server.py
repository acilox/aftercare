"""Aftercare over the Model Context Protocol — read-only resolution tools for a host.

Exposes the post-purchase resolution engine as MCP tools so another agent (or an
MCP-aware IDE) can pull a case's full CaseScope, look up the governing policy
clause, check a customer's return-abuse score, or read an order's tracking — without
touching the database or re-implementing the loop. It is deliberately **read-only**:
nothing here issues a refund, files a claim, or resolves a case. Those stay
policy-gated actions in the runner/console.

Optional — requires the ``[mcp]`` extra (``pip install -e '.[mcp]'``). Nothing in
the core demo / eval / console path imports this module, so the base install,
tests, and CI never depend on the MCP package.
"""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP
from sqlalchemy import select

from aftercare.agent.context import CaseContext
from aftercare.agent.loop import build_case_scope
from aftercare.config import get_settings
from aftercare.db.session import session_scope
from aftercare.models.case import Case
from aftercare.models.order import Customer, Order, TrackingEvent
from aftercare.models.policy_clause import PolicyClause
from aftercare.models.tenant import Tenant
from aftercare.scoring import abuse_score

mcp = FastMCP("aftercare")


def _tenant(session):
    slug = get_settings().demo_brand_slug
    return session.scalars(select(Tenant).where(Tenant.slug == slug)).first()


@mcp.tool()
def list_cases() -> list[dict]:
    """List every case with its intent, resolution action, confidence, and status."""

    with session_scope() as s:
        tenant = _tenant(s)
        if tenant is None:
            return []
        rows = []
        for c in s.scalars(select(Case).where(Case.tenant_id == tenant.id).order_by(Case.created_at)):
            sc = c.scope_json or {}
            rows.append(
                {
                    "case_id": str(c.id),
                    "intent": c.intent,
                    "action": (sc.get("resolution") or {}).get("action"),
                    "confidence": c.confidence,
                    "status": c.status,
                }
            )
        return rows


@mcp.tool()
def get_case(case_id: str) -> dict:
    """Return the full CaseScope (intent, order state, policy eval, resolution, risk) for one case.

    Recomputed from the agent loop so the trace is always consistent with the
    current policy + scoring — never a stale snapshot.
    """

    with session_scope() as s:
        import uuid

        try:
            cid = uuid.UUID(case_id)
        except ValueError:
            return {"error": f"bad case id '{case_id}'"}
        case = s.get(Case, cid)
        if case is None:
            return {"error": f"case {case_id} not found"}
        scope, abuse_flagged = build_case_scope(CaseContext.load(s, case.id))
        out = scope.model_dump_json_safe()
        out["abuse_flagged"] = abuse_flagged
        return out


@mcp.tool()
def get_policy_clause(query: str) -> list[dict]:
    """Search the brand's return/warranty policy clauses by keyword."""

    with session_scope() as s:
        tenant = _tenant(s)
        if tenant is None:
            return []
        q = query.lower()
        rows = []
        for cl in s.scalars(select(PolicyClause).where(PolicyClause.tenant_id == tenant.id)):
            if q in cl.title.lower() or q in cl.text.lower() or q in cl.clause_ref.lower():
                rows.append(
                    {"clause_ref": cl.clause_ref, "title": cl.title, "text": cl.text, "applies_to": cl.applies_to}
                )
        return rows


@mcp.tool()
def check_abuse(customer_email: str) -> dict:
    """Return a customer's continuous return-abuse score and whether it crosses the flag line."""

    with session_scope() as s:
        tenant = _tenant(s)
        if tenant is None:
            return {"error": "demo brand not seeded — run `aftercare demo` first"}
        cust = s.scalars(
            select(Customer).where(Customer.tenant_id == tenant.id, Customer.email == customer_email)
        ).first()
        if cust is None:
            return {"error": f"customer {customer_email} not found"}
        settings = get_settings()
        score = abuse_score(
            return_count=cust.return_count,
            order_count=cust.order_count,
            flag_count=settings.abuse_returns_flag_count,
        )
        return {
            "email": customer_email,
            "return_count": cust.return_count,
            "order_count": cust.order_count,
            "abuse_score": score,
            "threshold": settings.abuse_score_threshold,
            "flagged": score >= settings.abuse_score_threshold,
        }


@mcp.tool()
def track_order(external_order_id: str) -> dict:
    """Return an order's tracking timeline and current fulfillment state."""

    with session_scope() as s:
        tenant = _tenant(s)
        if tenant is None:
            return {"error": "demo brand not seeded — run `aftercare demo` first"}
        order = s.scalars(
            select(Order).where(Order.tenant_id == tenant.id, Order.external_order_id == external_order_id)
        ).first()
        if order is None:
            return {"error": f"order {external_order_id} not found"}
        events = s.scalars(
            select(TrackingEvent).where(TrackingEvent.order_id == order.id).order_by(TrackingEvent.scanned_at)
        )
        return {
            "external_order_id": order.external_order_id,
            "carrier": order.carrier,
            "tracking_number": order.tracking_number,
            "fulfillment_state": order.fulfillment_state,
            "events": [
                {"status": e.scan_status, "location": e.location, "scanned_at": e.scanned_at.isoformat()}
                for e in events
            ],
        }


if __name__ == "__main__":
    mcp.run()
