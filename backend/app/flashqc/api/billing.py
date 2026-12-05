"""Plans, client billing and the admin revenue view."""
import json
import os
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database import get_db
from app.flashqc import audit
from app.flashqc.access import WorkspaceContext, require_agency_admin, workspace_member
from app.flashqc.billing import plans, service, stripe
from app.flashqc.models import BillingEvent, Payment, Subscription, Workspace, WorkspaceMember
from app.flashqc.providers import demo_mode
from app.models import User

router = APIRouter()


@router.get("/plans")
def list_plans():
    """Public: the pricing page uses this too."""
    return {"plans": [plans.public(plans.PLANS[p]) for p in plans.ORDER], "currency": "USD",
            "payments_enabled": stripe.configured() or demo_mode()}


def _sub_out(s: Optional[Subscription]) -> dict:
    if not s:
        return {"plan": "free", "status": "active", "interval": None, "source": None, "current_period_end": None,
                "cancel_at_period_end": False, "trial_used": False}
    return {"plan": s.plan if s.status in service.LIVE_STATUSES else "free", "paid_plan": s.plan, "status": s.status,
            "interval": s.interval, "source": s.source, "current_period_end": s.current_period_end,
            "cancel_at_period_end": s.cancel_at_period_end, "trial_used": s.trial_used}


@router.get("/workspaces/{workspace_id}/billing")
def get_billing(ctx: WorkspaceContext = Depends(workspace_member("viewer")), db: Session = Depends(get_db)):
    s = service.subscription(db, ctx.id)
    out = {"subscription": _sub_out(s), "plan": plans.public(service.plan_for(db, ctx.id)),
           "usage": service.usage(db, ctx.id), "can_manage": ctx.role == "owner",
           "demo": bool(ctx.workspace.is_demo or (demo_mode() and not stripe.configured()))}
    if ctx.role == "owner":
        out["invoices"] = [{"id": p.id, "number": p.number, "amount": float(p.amount), "currency": p.currency,
                            "status": p.status, "plan": p.plan, "url": p.hosted_url, "date": p.paid_at or p.created_at}
                           for p in db.query(Payment).filter(Payment.workspace_id == ctx.id)
                           .order_by(Payment.created_at.desc()).limit(24)]
    return out


class CheckoutIn(BaseModel):
    plan: Literal["free", "growth", "pro"]
    interval: Literal["month", "year"] = "month"


def _demo_checkout(db: Session, ctx: WorkspaceContext, body: CheckoutIn) -> dict:
    s = service.subscription(db, ctx.id)
    if body.plan == "free":
        if s:
            s.status, s.canceled_at, s.plan = "canceled", datetime.now(timezone.utc), s.plan
    else:
        p = plans.get(body.plan)
        trial = p.trial_days and not (s and s.trial_used)
        end = datetime.now(timezone.utc) + timedelta(days=p.trial_days if trial else (365 if body.interval == "year" else 30))
        s = service.set_plan(db, ctx.id, body.plan, interval=body.interval, status="trialing" if trial else "active",
                             source="demo", period_end=end)
        if not trial:
            db.add(Payment(workspace_id=ctx.id, provider_invoice_id=f"demo_{os.urandom(6).hex()}", number="DEMO",
                           amount=p.yearly_usd if body.interval == "year" else p.monthly_usd, currency="USD",
                           status="paid", plan=body.plan, paid_at=datetime.now(timezone.utc)))
    audit.record(db, ctx.id, "billing.plan_change", user=ctx.user, detail={"plan": body.plan, "interval": body.interval, "demo": True})
    db.commit()
    return {"done": True}


@router.post("/workspaces/{workspace_id}/billing/checkout")
async def checkout(body: CheckoutIn, ctx: WorkspaceContext = Depends(workspace_member("owner")), db: Session = Depends(get_db)):
    """Paid plans: returns a Stripe Checkout URL to open. Demo: changes the plan
    at once with a simulated payment, so the flow can be tried safely."""
    if ctx.workspace.is_demo or (demo_mode() and not stripe.configured()):
        return _demo_checkout(db, ctx, body)
    if not stripe.configured():
        raise HTTPException(503, "Payments aren't set up yet. Ask your agency.")
    if body.plan == "free":
        raise HTTPException(400, "To move to Free, cancel your plan in the billing portal.")
    price = stripe.price_id(body.plan, body.interval)
    if not price:
        raise HTTPException(503, "This plan isn't available for purchase yet.")
    s = service.subscription(db, ctx.id)
    if s and s.stripe_subscription_id and s.status in service.LIVE_STATUSES:
        raise HTTPException(409, "You already have a paid plan. Change it in the billing portal.")
    front = settings.FRONTEND_URL.rstrip("/")
    try:
        if not (s and s.stripe_customer_id):
            cust = await stripe.call("POST", "customers", {"email": ctx.user.email, "name": ctx.workspace.name,
                                                           "metadata": {"workspace_id": ctx.id}},
                                     idempotency_key=f"cust-{ctx.id}")
            s = s or service.set_plan(db, ctx.id, "free", status="active", source="stripe")
            s.stripe_customer_id = cust["id"]
            db.commit()
        p = plans.get(body.plan)
        sub_data = {"metadata": {"workspace_id": ctx.id}}
        if p.trial_days and not s.trial_used:
            sub_data["trial_period_days"] = p.trial_days
        session = await stripe.call("POST", "checkout/sessions", {
            "mode": "subscription", "customer": s.stripe_customer_id, "client_reference_id": ctx.id,
            "line_items": [{"price": price, "quantity": 1}], "subscription_data": sub_data,
            "allow_promotion_codes": True,
            "success_url": f"{front}/w/{ctx.id}/billing?checkout=success",
            "cancel_url": f"{front}/w/{ctx.id}/billing?checkout=cancelled"})
    except stripe.StripeError as exc:
        raise HTTPException(502, f"Payment provider error: {exc}")
    audit.record(db, ctx.id, "billing.checkout_started", user=ctx.user, detail={"plan": body.plan, "interval": body.interval})
    db.commit()
    return {"url": session["url"]}


@router.post("/workspaces/{workspace_id}/billing/portal")
async def portal(ctx: WorkspaceContext = Depends(workspace_member("owner")), db: Session = Depends(get_db)):
    """Stripe-hosted page to change card, plan, see invoices or cancel."""
    s = service.subscription(db, ctx.id)
    if not (stripe.configured() and s and s.stripe_customer_id):
        raise HTTPException(400, "There's no billing account yet. Choose a plan first.")
    try:
        r = await stripe.call("POST", "billing_portal/sessions", {
            "customer": s.stripe_customer_id, "return_url": f"{settings.FRONTEND_URL.rstrip('/')}/w/{ctx.id}/billing"})
    except stripe.StripeError as exc:
        raise HTTPException(502, f"Payment provider error: {exc}")
    return {"url": r["url"]}


@router.post("/webhooks/stripe")
async def stripe_webhook(request: Request, db: Session = Depends(get_db)):
    secret = os.getenv("STRIPE_WEBHOOK_SECRET")
    payload = await request.body()
    if not secret or not stripe.verify(payload, request.headers.get("stripe-signature", ""), secret):
        raise HTTPException(400, "Bad signature")
    event = json.loads(payload)
    if db.get(BillingEvent, event["id"]):
        return {"ok": True, "duplicate": True}
    obj, kind = event["data"]["object"], event["type"]
    if kind == "checkout.session.completed" and obj.get("subscription"):
        sub = await stripe.call("GET", f"subscriptions/{obj['subscription']}")
        sub.setdefault("metadata", {}).setdefault("workspace_id", obj.get("client_reference_id"))
        s = service.apply_stripe_subscription(db, sub)
    elif kind.startswith("customer.subscription."):
        s = service.apply_stripe_subscription(db, obj)
    elif kind in ("invoice.paid", "invoice.payment_succeeded"):
        service.record_invoice(db, obj, "paid")
        s = None
    elif kind == "invoice.payment_failed":
        service.record_invoice(db, obj, "failed")
        s = None
    else:
        s = None
    if s is not None:
        audit.record(db, s.workspace_id, "billing.subscription_sync", actor="stripe",
                     detail={"event": kind, "plan": s.plan, "status": s.status})
    db.add(BillingEvent(id=event["id"], type=kind))
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ admin

@router.get("/admin/billing")
def admin_billing(user: User = Depends(require_agency_admin), db: Session = Depends(get_db)):
    """Revenue and plan mix across clients. In demo mode it shows the demo
    workspaces; otherwise only real ones."""
    demo = demo_mode()
    now = datetime.now(timezone.utc)
    wss = {w.id: w for w in db.query(Workspace).filter(Workspace.is_demo == demo)}
    subs = {s.workspace_id: s for s in db.query(Subscription).filter(Subscription.workspace_id.in_(wss))}
    owners = dict(db.query(WorkspaceMember.workspace_id, User.email).join(User, User.id == WorkspaceMember.user_id)
                  .filter(WorkspaceMember.role == "owner", WorkspaceMember.workspace_id.in_(wss)).all())
    by_plan = {p: 0 for p in plans.ORDER}
    rows, mrr, paying, trialing, past_due = [], 0.0, 0, 0, 0
    for ws_id, w in wss.items():
        s = subs.get(ws_id)
        live = s is not None and s.status in service.LIVE_STATUSES and s.plan != "free"
        plan = s.plan if live else "free"
        by_plan[plan] += 1
        value = plans.monthly_value(plan, s.interval) if live and s.status in ("active", "past_due") and s.source != "manual" else 0.0
        mrr += value
        paying += value > 0
        trialing += bool(live and s.status == "trialing")
        past_due += bool(live and s.status == "past_due")
        rows.append({"workspace_id": ws_id, "name": w.name, "owner": owners.get(ws_id), "plan": plan,
                     "status": s.status if s else "active", "interval": s.interval if live else None,
                     "source": s.source if s else None, "mrr": value, "renews_at": s.current_period_end if live else None,
                     "cancel_at_period_end": bool(s and s.cancel_at_period_end), "since": s.started_at if live else w.created_at,
                     "note": s.note if s else None})
    month_ago = now - timedelta(days=30)
    new_paid = sum(1 for s in subs.values() if s.plan != "free" and s.started_at and s.started_at >= month_ago
                   and s.status in ("active", "past_due"))
    churned = sum(1 for s in subs.values() if s.canceled_at and s.canceled_at >= month_ago)
    pays = db.query(Payment).filter(Payment.workspace_id.in_(wss)).order_by(Payment.created_at.desc()).all()
    revenue = defaultdict(float)
    for p in pays:
        if p.status == "paid" and p.paid_at and p.paid_at >= now - timedelta(days=190):
            revenue[(p.paid_at.strftime("%Y-%m"), p.currency)] += float(p.amount)
    months = []
    y, m = now.year, now.month
    for _ in range(6):
        months.insert(0, f"{y}-{m:02d}")
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    currencies = sorted({c for _, c in revenue}) or ["USD"]
    return {
        "demo": demo,
        "totals": {"clients": len(wss), "paying": paying, "trialing": trialing, "past_due": past_due,
                   "mrr": round(mrr, 2), "arr": round(mrr * 12, 2), "arpa": round(mrr / paying, 2) if paying else None,
                   "new_paid_30d": new_paid, "churned_30d": churned, "currency": "USD"},
        "by_plan": [{"plan": p, "name": plans.PLANS[p].name, "clients": by_plan[p]} for p in plans.ORDER],
        "revenue": [{"month": m, **{c: round(revenue.get((m, c), 0.0), 2) for c in currencies}} for m in months],
        "revenue_currencies": currencies,
        "clients": sorted(rows, key=lambda r: (-r["mrr"], r["name"])),
        "payments": [{"id": p.id, "client": wss[p.workspace_id].name, "workspace_id": p.workspace_id, "amount": float(p.amount),
                      "currency": p.currency, "status": p.status, "plan": p.plan, "number": p.number, "url": p.hosted_url,
                      "date": p.paid_at or p.created_at} for p in pays[:50]],
    }


class AdminPlanIn(BaseModel):
    plan: Literal["free", "growth", "pro"]
    note: str = Field(default="", max_length=500)


@router.post("/admin/workspaces/{workspace_id}/plan")
def admin_set_plan(workspace_id: str, body: AdminPlanIn, user: User = Depends(require_agency_admin),
                   db: Session = Depends(get_db)):
    """Give a client a plan without payment (agency-managed or comped
    accounts). Doesn't touch a Stripe subscription; cancel that in Stripe."""
    if not db.get(Workspace, workspace_id):
        raise HTTPException(404, "Client not found")
    s = service.subscription(db, workspace_id)
    if s and s.source == "stripe" and s.status in service.LIVE_STATUSES and s.plan != "free":
        raise HTTPException(409, "This client pays through Stripe. Change or cancel it in Stripe first.")
    service.set_plan(db, workspace_id, body.plan, status="active", source="manual", note=body.note or None)
    audit.record(db, workspace_id, "billing.plan_set_by_admin", user=user, detail={"plan": body.plan, "note": body.note})
    db.commit()
    return {"ok": True}
