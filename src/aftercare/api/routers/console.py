"""Operator console: dashboard, cases, the Resolution View, review, eval, sources, audit."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from aftercare.adapters import list_adapter_info
from aftercare.api.dependencies import get_session
from aftercare.api.templating import templates
from aftercare.config import get_settings
from aftercare.models.audit import AuditLog
from aftercare.models.case import Case, CaseMessage
from aftercare.models.enums import CaseStatus, ReviewStatus
from aftercare.models.evaluation import EvalCase, EvalRun
from aftercare.models.order import Order, TrackingEvent
from aftercare.models.policy_clause import PolicyClause
from aftercare.models.resolution import AbuseSignal, Resolution, SaveOffer
from aftercare.models.review import ReviewTask
from aftercare.models.tenant import Tenant
from aftercare.services.audit import verify_chain, write_audit

router = APIRouter()


def _tenant(session: Session) -> Tenant | None:
    slug = get_settings().demo_brand_slug
    return session.scalars(select(Tenant).where(Tenant.slug == slug)).first()


@router.get("/", response_class=HTMLResponse)
def dashboard(request: Request, session: Session = Depends(get_session)) -> HTMLResponse:
    tenant = _tenant(session)
    ctx: dict = {"request": request, "tenant": tenant}
    if tenant:
        total = session.scalar(select(func.count()).select_from(Case).where(Case.tenant_id == tenant.id)) or 0
        resolved = (
            session.scalar(
                select(func.count())
                .select_from(Case)
                .where(Case.tenant_id == tenant.id, Case.status == CaseStatus.RESOLVED.value)
            )
            or 0
        )
        review = (
            session.scalar(
                select(func.count())
                .select_from(Case)
                .where(Case.tenant_id == tenant.id, Case.status == CaseStatus.NEEDS_REVIEW.value)
            )
            or 0
        )
        wismo = (
            session.scalar(
                select(func.count()).select_from(Case).where(Case.tenant_id == tenant.id, Case.intent == "wismo")
            )
            or 0
        )
        refund_avoided = (
            session.scalar(
                select(func.coalesce(func.sum(Resolution.refund_avoided_usd), 0.0))
                .select_from(Resolution)
                .join(Case, Resolution.case_id == Case.id)
                .where(Case.tenant_id == tenant.id)
            )
            or 0.0
        )
        abuse = (
            session.scalar(
                select(func.count())
                .select_from(AbuseSignal)
                .join(Case, AbuseSignal.case_id == Case.id)
                .where(Case.tenant_id == tenant.id)
            )
            or 0
        )
        # Containment = cases the agent auto-resolved (actor "agent"), matching the
        # eval's auto/total definition — HITL-approved cases (actor "human") don't
        # count, so this dashboard number can't drift above what the backtest gates.
        auto_contained = (
            session.scalar(
                select(func.count())
                .select_from(Resolution)
                .join(Case, Resolution.case_id == Case.id)
                .where(
                    Case.tenant_id == tenant.id,
                    Case.status == CaseStatus.RESOLVED.value,
                    Resolution.actor == "agent",
                )
            )
            or 0
        )
        ctx.update(
            total=total,
            resolved=resolved,
            review=review,
            wismo=wismo,
            containment=round(100.0 * auto_contained / total, 1) if total else 0.0,
            wismo_share=round(100.0 * wismo / total, 1) if total else 0.0,
            refund_avoided=refund_avoided,
            abuse=abuse,
        )
    return templates.TemplateResponse(request, "console/dashboard.html", ctx)


@router.get("/cases", response_class=HTMLResponse)
def cases(request: Request, session: Session = Depends(get_session)) -> HTMLResponse:
    tenant = _tenant(session)
    rows = []
    if tenant:
        cs = list(session.scalars(select(Case).where(Case.tenant_id == tenant.id).order_by(desc(Case.created_at))))
        for c in cs:
            res = session.scalars(select(Resolution).where(Resolution.case_id == c.id)).first()
            order = session.get(Order, c.order_id) if c.order_id else None
            rows.append({"case": c, "res": res, "order": order})
    return templates.TemplateResponse(
        request, "console/cases.html", {"request": request, "tenant": tenant, "rows": rows}
    )


@router.get("/cases/{case_id}", response_class=HTMLResponse)
def case_detail(case_id: uuid.UUID, request: Request, session: Session = Depends(get_session)) -> HTMLResponse:
    case = session.get(Case, case_id)
    if case is None:
        return HTMLResponse("case not found", status_code=404)
    messages = list(
        session.scalars(select(CaseMessage).where(CaseMessage.case_id == case_id).order_by(CaseMessage.created_at))
    )
    res = session.scalars(select(Resolution).where(Resolution.case_id == case_id)).first()
    offer = session.scalars(select(SaveOffer).where(SaveOffer.case_id == case_id)).first()
    signals = list(session.scalars(select(AbuseSignal).where(AbuseSignal.case_id == case_id)))
    order = session.get(Order, case.order_id) if case.order_id else None
    tracking = []
    if order:
        tracking = list(
            session.scalars(
                select(TrackingEvent).where(TrackingEvent.order_id == order.id).order_by(TrackingEvent.scanned_at)
            )
        )
    clause = None
    if res and res.cited_clause_id:
        clause = session.get(PolicyClause, res.cited_clause_id)
    return templates.TemplateResponse(
        request,
        "console/case_detail.html",
        {
            "request": request,
            "case": case,
            "scope": case.scope_json or {},
            "messages": messages,
            "res": res,
            "offer": offer,
            "signals": signals,
            "order": order,
            "tracking": tracking,
            "clause": clause,
        },
    )


@router.get("/review", response_class=HTMLResponse)
def review(request: Request, session: Session = Depends(get_session)) -> HTMLResponse:
    tenant = _tenant(session)
    rows = []
    if tenant:
        tasks = list(
            session.scalars(
                select(ReviewTask)
                .join(Case, ReviewTask.case_id == Case.id)
                .where(Case.tenant_id == tenant.id, ReviewTask.status == ReviewStatus.OPEN.value)
                .order_by(ReviewTask.created_at)
            )
        )
        for t in tasks:
            c = session.get(Case, t.case_id)
            res = session.scalars(select(Resolution).where(Resolution.case_id == t.case_id)).first()
            rows.append({"task": t, "case": c, "res": res})
    return templates.TemplateResponse(request, "console/review.html", {"request": request, "rows": rows})


@router.post("/review/{task_id}/approve")
def review_approve(task_id: uuid.UUID, session: Session = Depends(get_session)) -> RedirectResponse:
    from aftercare.agent.runner import execute_approved

    task = session.get(ReviewTask, task_id)
    if task is not None and task.status == ReviewStatus.OPEN.value:
        task.status = ReviewStatus.APPROVED.value
        case = session.get(Case, task.case_id)
        if case is not None:
            # Actually run the proposed resolution's adapter actions — approval must
            # issue the refund/replacement/claim, not merely flip a status flag.
            refs = execute_approved(session, case.id)
            write_audit(
                session,
                tenant_id=case.tenant_id,
                case_id=case.id,
                action="review.approve",
                actor="human",
                before={"status": CaseStatus.NEEDS_REVIEW.value},
                after={"status": case.status, "refs": refs},
                meta={"task_id": str(task_id)},
            )
        session.commit()
    return RedirectResponse(url="/review", status_code=303)


@router.get("/eval", response_class=HTMLResponse)
def eval_view(request: Request, session: Session = Depends(get_session)) -> HTMLResponse:
    run = session.scalars(select(EvalRun).order_by(desc(EvalRun.created_at)).limit(1)).first()
    cases_ = []
    if run:
        cases_ = list(session.scalars(select(EvalCase).where(EvalCase.eval_run_id == run.id)))
    return templates.TemplateResponse(request, "console/eval.html", {"request": request, "run": run, "cases": cases_})


@router.get("/sources", response_class=HTMLResponse)
def sources(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request, "console/sources.html", {"request": request, "adapters": list_adapter_info()}
    )


@router.get("/audit", response_class=HTMLResponse)
def audit(request: Request, session: Session = Depends(get_session)) -> HTMLResponse:
    tenant = _tenant(session)
    rows, ok = [], True
    if tenant:
        rows = list(
            session.scalars(
                select(AuditLog).where(AuditLog.tenant_id == tenant.id).order_by(desc(AuditLog.created_at)).limit(100)
            )
        )
        ok = verify_chain(session, tenant.id)
    return templates.TemplateResponse(request, "console/audit.html", {"request": request, "rows": rows, "chain_ok": ok})
