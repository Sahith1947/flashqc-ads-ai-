from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.flashqc.billing import service as billing
from app.flashqc import audit
from app.flashqc.access import WorkspaceContext, workspace_member
from app.flashqc.automation import analyze
from app.flashqc.models import AdConnection, ApprovalRequest, CampaignDraft, Recommendation
from app.flashqc.providers import ProviderError
from app.flashqc.service import creds_for, provider_for, settings_for

router = APIRouter()


class SettingsIn(BaseModel):
    reporting_sync_enabled: Optional[bool] = None
    daily_budget_alert: Optional[Decimal] = Field(default=None, ge=0)
    auto_pause_enabled: Optional[bool] = None
    min_spend: Optional[Decimal] = Field(default=None, ge=10)
    min_impressions: Optional[int] = Field(default=None, ge=500)
    min_days: Optional[int] = Field(default=None, ge=3, le=30)
    pause_when_cost_above_multiple: Optional[Decimal] = Field(default=None, ge=Decimal("1.5"), le=10)


def _settings_out(s):
    return {c: getattr(s, c) for c in ("reporting_sync_enabled", "daily_budget_alert", "auto_pause_enabled", "min_spend",
                                        "min_impressions", "min_days", "pause_when_cost_above_multiple")}


@router.get("/workspaces/{workspace_id}/automation")
def get_settings(ctx: WorkspaceContext = Depends(workspace_member("viewer")), db: Session = Depends(get_db)):
    s = settings_for(db, ctx.id)
    db.commit()
    import os
    return {**_settings_out(s), "server_off_switch": os.getenv("FLASHQC_AUTOPAUSE_DISABLED", "0") == "1"}


@router.put("/workspaces/{workspace_id}/automation")
def put_settings(body: SettingsIn, ctx: WorkspaceContext = Depends(workspace_member("editor")), db: Session = Depends(get_db)):
    s = settings_for(db, ctx.id)
    changes = body.model_dump(exclude_none=True)
    # Thresholds that decide auto-pause are owner-only too.
    owner_only = {"auto_pause_enabled", "min_spend", "min_impressions", "min_days", "pause_when_cost_above_multiple"}
    if owner_only & changes.keys() and ctx.role != "owner":
        raise HTTPException(403, "Only the workspace owner can change auto-pause.")
    if changes.get("auto_pause_enabled"):
        billing.require_feature(db, ctx.id, "auto_pause", "Automatic pausing is a Pro feature.")
    before = _settings_out(s)
    for k, v in changes.items():
        setattr(s, k, v)
    audit.record(db, ctx.id, "automation.settings_changed", user=ctx.user,
                 detail={k: {"from": str(before[k]), "to": str(v)} for k, v in changes.items()})
    db.commit()
    return _settings_out(s)


@router.get("/workspaces/{workspace_id}/recommendations")
def recommendations(ctx: WorkspaceContext = Depends(workspace_member("viewer")), db: Session = Depends(get_db)):
    rows = (db.query(Recommendation).filter(Recommendation.workspace_id == ctx.id, Recommendation.status == "open")
            .order_by(Recommendation.created_at.desc()).all())
    return [{"id": r.id, "kind": r.kind, "provider": r.provider, "title": r.title, "reason": r.reason,
             "metrics": r.metrics, "created_at": r.created_at} for r in rows]


@router.post("/workspaces/{workspace_id}/recommendations/{rec_id}/dismiss")
def dismiss(rec_id: str, ctx: WorkspaceContext = Depends(workspace_member("editor")), db: Session = Depends(get_db)):
    r = db.query(Recommendation).filter(Recommendation.id == rec_id, Recommendation.workspace_id == ctx.id).first()
    if not r:
        raise HTTPException(404, "Not found")
    r.status = "dismissed"
    db.commit()
    return {"ok": True}


@router.post("/workspaces/{workspace_id}/automation/run")
async def run_now(ctx: WorkspaceContext = Depends(workspace_member("editor")), db: Session = Depends(get_db)):
    billing.require_feature(db, ctx.id, "alerts", "Alerts and recommendations are a paid feature.")
    return await analyze(db, ctx.workspace)


@router.get("/workspaces/{workspace_id}/approvals")
def approvals(ctx: WorkspaceContext = Depends(workspace_member("viewer")), db: Session = Depends(get_db)):
    rows = (db.query(ApprovalRequest).filter(ApprovalRequest.workspace_id == ctx.id)
            .order_by(ApprovalRequest.created_at.desc()).limit(50).all())
    return [{"id": a.id, "kind": a.kind, "provider": a.provider, "campaign_id": a.campaign_id, "payload": a.payload,
             "status": a.status, "requested_by": a.requested_by, "created_at": a.created_at, "error": a.error} for a in rows]


class DecisionIn(BaseModel):
    approve: bool


@router.post("/workspaces/{workspace_id}/approvals/{approval_id}")
async def decide(approval_id: str, body: DecisionIn, ctx: WorkspaceContext = Depends(workspace_member("owner")),
                 db: Session = Depends(get_db)):
    a = (db.query(ApprovalRequest).filter(ApprovalRequest.id == approval_id, ApprovalRequest.workspace_id == ctx.id,
                                          ApprovalRequest.status == "pending").with_for_update().first())
    if not a:
        raise HTTPException(404, "No pending request with that id")
    a.decided_by_user_id, a.decided_at = ctx.user.id, datetime.now(timezone.utc)
    if not body.approve:
        a.status = "rejected"
        audit.record(db, ctx.id, "budget.increase_rejected", user=ctx.user, provider=a.provider,
                     target_type="campaign", target_id=a.campaign_id, detail=a.payload)
        db.commit()
        return {"status": a.status}
    conn = db.query(AdConnection).filter(AdConnection.workspace_id == ctx.id, AdConnection.provider == a.provider).first()
    draft = db.query(CampaignDraft).filter(CampaignDraft.id == a.payload.get("draft_id"),
                                           CampaignDraft.workspace_id == ctx.id).first()
    if not conn or not draft:
        a.status, a.error = "failed", "The account or campaign no longer exists."
        db.commit()
        return {"status": a.status, "error": a.error}
    try:
        await provider_for(conn).set_daily_budget(creds_for(conn), a.campaign_id, float(a.payload["to"]), conn.currency)
        a.status = "approved"
        draft.spec = {**draft.spec, "daily_budget": a.payload["to"]}
        audit.record(db, ctx.id, "budget.increased", user=ctx.user, provider=a.provider, target_type="campaign",
                     target_id=a.campaign_id, detail={**a.payload, "approval_id": a.id})
    except ProviderError as exc:
        a.status, a.error = "failed", exc.message
    db.commit()
    return {"status": a.status, "error": a.error}
