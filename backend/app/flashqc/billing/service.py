"""Which plan a workspace is on, what it may do, and keeping that in step
with the payment provider."""
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.flashqc import ai
from app.flashqc.billing import plans
from app.flashqc.billing.plans import FEATURE_PLAN, Plan
from app.flashqc.models import (AiUsage, CampaignDraft, Payment, Subscription, Workspace, WorkspaceInvite,
                                WorkspaceMember)

LIVE_STATUSES = ("trialing", "active", "past_due")  # past_due: Stripe is still retrying the card


def subscription(db: Session, ws_id: str) -> Subscription | None:
    return db.query(Subscription).filter(Subscription.workspace_id == ws_id).first()


def plan_for(db: Session, ws_id: str) -> Plan:
    s = subscription(db, ws_id)
    if s and s.status in LIVE_STATUSES:
        return plans.get(s.plan)
    return plans.PLANS["free"]


def upgrade_error(feature: str, message: str) -> HTTPException:
    need = plans.get(FEATURE_PLAN.get(feature, "growth")).name
    return HTTPException(402, f"{message} Available on the {need} plan: see Plan & billing.")


def require_feature(db: Session, ws_id: str, feature: str, message: str) -> None:
    p = plan_for(db, ws_id)
    ok = (feature in p.providers) if feature == "google" else (feature in p.features)
    if not ok:
        raise upgrade_error(feature, message)


def seats_used(db: Session, ws_id: str) -> int:
    members = db.query(WorkspaceMember).filter(WorkspaceMember.workspace_id == ws_id).count()
    pending = db.query(WorkspaceInvite).filter(
        WorkspaceInvite.workspace_id == ws_id, WorkspaceInvite.accepted_at.is_(None),
        WorkspaceInvite.revoked_at.is_(None), WorkspaceInvite.expires_at > datetime.now(timezone.utc)).count()
    return members + pending


def require_seat(db: Session, ws_id: str) -> None:
    p = plan_for(db, ws_id)
    if seats_used(db, ws_id) >= p.seats:
        nxt = "Growth" if p.id == "free" else "Pro"
        raise HTTPException(402, f"Your {p.name} plan includes {p.seats} team members. Upgrade to {nxt} on Plan & billing for more.")


def live_campaigns(db: Session, ws_id: str) -> int:
    return db.query(CampaignDraft).filter(CampaignDraft.workspace_id == ws_id,
                                          CampaignDraft.provider_campaign_id.isnot(None)).count()


def require_campaign_slot(db: Session, ws_id: str) -> None:
    p = plan_for(db, ws_id)
    if live_campaigns(db, ws_id) >= p.live_campaigns:
        raise HTTPException(402, f"Your {p.name} plan includes {p.live_campaigns} live campaign"
                                 f"{'s' if p.live_campaigns != 1 else ''}. Upgrade on Plan & billing to add more.")


def _month() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m")


def ai_used(db: Session, ws_id: str) -> int:
    u = db.query(AiUsage).filter_by(workspace_id=ws_id, month=_month()).first()
    return u.requests if u else 0


def ai_allowed(db: Session, ws: Workspace) -> bool:
    """True if this workspace may make one more AI request now; counts it.
    Callers fall back to rules when this is False, so running out never
    breaks a flow, it just makes the drafts plainer."""
    if not ai.available(ws.is_demo):
        return False
    p = plan_for(db, ws.id)
    u = db.query(AiUsage).filter_by(workspace_id=ws.id, month=_month()).first()
    if u is None:
        u = AiUsage(workspace_id=ws.id, month=_month(), requests=0)
        db.add(u)
    if u.requests >= p.ai_requests:
        return False
    u.requests += 1
    db.flush()
    return True


def usage(db: Session, ws_id: str) -> dict:
    p = plan_for(db, ws_id)
    return {"seats": {"used": seats_used(db, ws_id), "limit": p.seats},
            "live_campaigns": {"used": live_campaigns(db, ws_id),
                               "limit": None if p.live_campaigns >= plans.UNLIMITED else p.live_campaigns},
            "ai_requests": {"used": ai_used(db, ws_id), "limit": p.ai_requests, "month": _month()}}


def history_floor_days(db: Session, ws_id: str) -> int:
    return plan_for(db, ws_id).history_days


# ---------------------------------------------------------- state changes

def set_plan(db: Session, ws_id: str, plan: str, *, interval="month", status="active", source="manual",
             note: str | None = None, period_end=None) -> Subscription:
    s = subscription(db, ws_id) or Subscription(workspace_id=ws_id)
    if s.id is None:
        db.add(s)
    was_live = s.status in LIVE_STATUSES and s.plan != "free"
    s.plan, s.interval, s.status, s.source = plan, interval, status, source
    s.current_period_end = period_end
    s.cancel_at_period_end = False
    if note is not None:
        s.note = note[:500]
    if status == "trialing":
        s.trial_used = True
    if plan != "free" and status in LIVE_STATUSES and not was_live:
        s.started_at = datetime.now(timezone.utc)
        s.canceled_at = None
    db.flush()
    return s


def apply_stripe_subscription(db: Session, obj: dict) -> Subscription | None:
    """Mirror a Stripe subscription object onto our row."""
    from app.flashqc.billing.stripe import plan_for_price
    s = db.query(Subscription).filter(Subscription.stripe_subscription_id == obj["id"]).first()
    if s is None:
        ws_id = (obj.get("metadata") or {}).get("workspace_id")
        s = subscription(db, ws_id) if ws_id else None
        if s is None and obj.get("customer"):
            s = db.query(Subscription).filter(Subscription.stripe_customer_id == obj["customer"]).first()
        if s is None:
            if not ws_id or not db.get(Workspace, ws_id):
                return None
            s = Subscription(workspace_id=ws_id)
            db.add(s)
    item = ((obj.get("items") or {}).get("data") or [{}])[0]
    mapped = plan_for_price((item.get("price") or {}).get("id"))
    if mapped:
        s.plan, s.interval = mapped
    s.source = "stripe"
    s.stripe_subscription_id = obj["id"]
    s.stripe_customer_id = obj.get("customer") or s.stripe_customer_id
    status = obj.get("status")
    s.status = {"incomplete": "past_due", "unpaid": "past_due", "incomplete_expired": "canceled",
                "paused": "canceled"}.get(status, status)
    end = item.get("current_period_end") or obj.get("current_period_end")  # moved onto items in newer API versions
    s.current_period_end = datetime.fromtimestamp(end, timezone.utc) if end else None
    s.cancel_at_period_end = bool(obj.get("cancel_at_period_end"))
    if s.status == "trialing":
        s.trial_used = True
    if s.status == "canceled" and not s.canceled_at:
        s.canceled_at = datetime.now(timezone.utc)
    db.flush()
    return s


def record_invoice(db: Session, inv: dict, status: str) -> Payment | None:
    s = db.query(Subscription).filter(Subscription.stripe_customer_id == inv.get("customer")).first()
    if not s:
        return None
    p = db.query(Payment).filter(Payment.provider_invoice_id == inv["id"]).first() or Payment(
        provider_invoice_id=inv["id"], workspace_id=s.workspace_id)
    if p.id is None:
        db.add(p)
    cents = inv.get("amount_paid") if status == "paid" else inv.get("amount_due")
    p.amount = (cents or 0) / 100  # USD/EUR-style prices; set plans in a 2-decimal currency
    p.currency = (inv.get("currency") or "usd").upper()
    p.status, p.number, p.hosted_url, p.plan = status, inv.get("number"), inv.get("hosted_invoice_url"), s.plan
    paid = (inv.get("status_transitions") or {}).get("paid_at")
    p.paid_at = datetime.fromtimestamp(paid, timezone.utc) if paid else None
    db.flush()
    return p
