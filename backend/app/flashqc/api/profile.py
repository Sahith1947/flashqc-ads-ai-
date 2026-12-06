"""Business profile (read from the client's website) and data insights."""
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, model_validator
from sqlalchemy.orm import Session

from app.core.deps import get_current_active_user
from app.database import get_db
from app.flashqc import audit, categories, insights
from app.flashqc.billing import service as billing
from app.flashqc import profile as P
from app.flashqc.access import WorkspaceContext, workspace_member
from app.flashqc.models import AdConnection, CategoryBenchmark
from app.flashqc.service import account_today

router = APIRouter()
SCAN_COOLDOWN = timedelta(seconds=20)


@router.get("/categories")
def list_categories(_user=Depends(get_current_active_user)):
    return categories.options()


@router.get("/workspaces/{workspace_id}/profile")
def get_profile(ctx: WorkspaceContext = Depends(workspace_member("viewer")), db: Session = Depends(get_db)):
    p = P.get_or_create(db, ctx.id)
    db.commit()
    return P.out(p)


class ScanIn(BaseModel):
    url: Optional[str] = Field(default=None, max_length=500)
    text: Optional[str] = Field(default=None, max_length=20000)

    @model_validator(mode="after")
    def _one(self):
        if not (self.url or "").strip() and len((self.text or "").strip()) < 40:
            raise ValueError("Give a website address, or paste at least a few sentences about the business.")
        return self


@router.post("/workspaces/{workspace_id}/profile/scan")
async def scan(body: ScanIn, ctx: WorkspaceContext = Depends(workspace_member("editor")), db: Session = Depends(get_db)):
    p = P.get_or_create(db, ctx.id)
    if p.scanned_at and datetime.now(timezone.utc) - p.scanned_at < SCAN_COOLDOWN:
        raise HTTPException(429, "We just read this site. Try again in a few seconds.")
    p = await P.scan(db, ctx.workspace, url=(body.url or "").strip() or None, pasted_text=body.text)
    audit.record(db, ctx.id, "profile.scan", user=ctx.user, target_type="profile",
                 detail={"url": p.website_url, "status": p.status, "source": p.analysis_source})
    db.commit()
    return P.out(p)


class ProfileIn(BaseModel):
    name: Optional[str] = Field(default=None, max_length=120)
    category: Optional[str] = None
    summary: Optional[str] = Field(default=None, max_length=400)
    services: Optional[List[str]] = Field(default=None, max_length=12)
    audiences: Optional[List[str]] = Field(default=None, max_length=6)
    offers: Optional[List[str]] = Field(default=None, max_length=6)
    locations: Optional[List[str]] = Field(default=None, max_length=8)
    keywords: Optional[List[str]] = Field(default=None, max_length=20)


@router.put("/workspaces/{workspace_id}/profile")
def update_profile(body: ProfileIn, ctx: WorkspaceContext = Depends(workspace_member("editor")),
                   db: Session = Depends(get_db)):
    p = P.get_or_create(db, ctx.id)
    data = body.model_dump(exclude_unset=True)
    if "category" in data:
        if data["category"] not in categories.BY_ID:
            raise HTTPException(400, "Unknown category")
        p.category, p.category_source, p.category_confidence = data.pop("category"), "user", 1
    for k, v in data.items():
        if isinstance(v, list):
            v = [" ".join(str(x).split())[:160] for x in v if str(x).strip()]
        setattr(p, k, v)
    if p.status == "empty":
        p.status = "ready"
    p.suggestions = P.suggest(db, ctx.workspace, p)
    audit.record(db, ctx.id, "profile.update", user=ctx.user, target_type="profile", detail={"fields": sorted(body.model_fields_set)})
    db.commit()
    return P.out(p)


@router.post("/workspaces/{workspace_id}/profile/suggestions")
def refresh_suggestions(ctx: WorkspaceContext = Depends(workspace_member("editor")), db: Session = Depends(get_db)):
    p = P.get_or_create(db, ctx.id)
    if p.status != "ready":
        raise HTTPException(400, "Add your website first.")
    p.suggestions = P.suggest(db, ctx.workspace, p)
    db.commit()
    return P.out(p)


@router.get("/workspaces/{workspace_id}/insights")
def get_insights(ctx: WorkspaceContext = Depends(workspace_member("viewer")), db: Session = Depends(get_db),
                 explain: bool = False):
    items = insights.workspace_insights(db, ctx.workspace)
    p = P.get_or_create(db, ctx.id)
    db.commit()
    benches = []
    if p.category:
        for b in db.query(CategoryBenchmark).filter_by(category=p.category, is_demo=bool(ctx.workspace.is_demo)):
            conn = db.query(AdConnection).filter_by(workspace_id=ctx.id, provider=b.provider, currency=b.currency,
                                                    status="connected").first()
            mine = insights._ws_metrics(db, conn, account_today(conn) - timedelta(days=1)) if conn else None
            benches.append({"provider": b.provider, "currency": b.currency, "workspaces": b.workspaces,
                            "window_days": b.window_days, "metrics": b.metrics,
                            "yours": {k: v for k, v in (mine or {}).items() if k in ("cpl", "ctr", "cpc")}})
    body = {"items": items, "benchmarks": benches, "category": p.category,
            "category_label": categories.get(p.category).label if p.category else None,
            "min_workspaces": insights.MIN_WORKSPACES}
    if explain:
        ok = bool(items) and billing.ai_allowed(db, ctx.workspace)
        body["summary"], body["summary_source"] = insights.summarise(items, ctx.workspace, ok)
        db.commit()
    return body
