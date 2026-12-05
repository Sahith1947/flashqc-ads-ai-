"""Overview and Reports. Numbers come from synced provider rows and are
computed in app.flashqc.metrics."""
import csv
import io
import os
from datetime import date, timedelta
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import get_db
from app.flashqc.billing import service as billing
from app.flashqc import metrics as M
from app.flashqc.access import WorkspaceContext, workspace_member
from app.flashqc.models import AdConnection, DailyInsight
from app.flashqc.service import _filtered, account_today, crm_stats, overview

router = APIRouter()


def _range(db, ws_id, days: int, since: Optional[date], until: Optional[date]):
    conn = db.query(AdConnection).filter(AdConnection.workspace_id == ws_id, AdConnection.status == "connected").first()
    today = account_today(conn) if conn else date.today()
    if since and until:
        if since > until or (until - since).days > 400:
            raise HTTPException(400, "Pick a range of up to 400 days.")
    else:
        until = today - timedelta(days=1)  # yesterday: today is still incomplete
        since = until - timedelta(days=days - 1)
    keep = billing.history_floor_days(db, ws_id)
    if since < today - timedelta(days=keep):
        raise HTTPException(402, f"Your plan shows the last {keep} days of results. "
                                 "Upgrade to Growth on Plan & billing to see further back.")
    return since, until


@router.get("/workspaces/{workspace_id}/overview")
def get_overview(ctx: WorkspaceContext = Depends(workspace_member("viewer")), db: Session = Depends(get_db),
                 days: int = Query(30, ge=1, le=365), since: Optional[date] = None, until: Optional[date] = None,
                 provider: Optional[str] = None, country: Optional[str] = None, goal: Optional[str] = None):
    s, u = _range(db, ctx.id, days, since, until)
    return overview(db, ctx.workspace, s, u, provider, country, goal)


GROUPS = {"campaign": ("campaign_id", "campaign_name"), "ad": ("ad_id", "ad_name"),
          "country": ("country", "country"), "day": ("date", "date")}


def _report(db, ws_id, provider, since, until, country, group):
    if group not in GROUPS:
        raise HTTPException(400, "group must be campaign, ad, country or day")
    if group == "ad" and provider == "google" and country:
        raise HTTPException(400, "Google reports countries per campaign, not per ad.")
    q = _filtered(db, ws_id, provider, since, until, country)
    if group == "country" and provider == "google":
        q = (db.query(DailyInsight).filter(DailyInsight.workspace_id == ws_id, DailyInsight.provider == "google",
                                           DailyInsight.level == "campaign_country",
                                           DailyInsight.date >= since, DailyInsight.date <= until))
    key, label = GROUPS[group]
    col_k, col_l = getattr(DailyInsight, key), getattr(DailyInsight, label)
    rows = (q.with_entities(col_k, func.max(col_l), func.max(DailyInsight.currency),
                            func.sum(DailyInsight.spend), func.sum(DailyInsight.impressions),
                            func.sum(DailyInsight.clicks), func.sum(DailyInsight.leads),
                            func.sum(DailyInsight.purchases), func.sum(DailyInsight.purchase_value))
            .group_by(col_k).order_by(func.sum(DailyInsight.spend).desc()).all())
    out = []
    for k, name, cur, spend, imp, clicks, leads, purch, value in rows:
        t = {"spend": Decimal(spend or 0), "impressions": int(imp or 0), "clicks": int(clicks or 0),
             "leads": Decimal(leads or 0), "purchases": Decimal(purch or 0), "purchase_value": Decimal(value or 0)}
        sm = M.summary(t, None, None)
        out.append({"key": str(k), "name": str(name or k or "Unknown"), "currency": cur, **{
            f: sm[f] for f in ("spend", "impressions", "clicks", "cpc", "ctr", "leads", "cost_per_lead",
                               "purchases", "cost_per_purchase", "purchase_value", "roas")}})
    return out


@router.get("/workspaces/{workspace_id}/reports")
def report(ctx: WorkspaceContext = Depends(workspace_member("viewer")), db: Session = Depends(get_db),
           provider: str = Query(..., pattern="^(meta|google)$"), group: str = "campaign",
           days: int = Query(30, ge=1, le=365), since: Optional[date] = None, until: Optional[date] = None,
           country: Optional[str] = None):
    s, u = _range(db, ctx.id, days, since, until)
    conn = db.query(AdConnection).filter(AdConnection.workspace_id == ctx.id, AdConnection.provider == provider).first()
    rows = _report(db, ctx.id, provider, s, u, country, group)
    has_crm, qualified, crm_sales, _ = crm_stats(db, ctx.id, s, u)
    countries = [c for (c,) in db.query(DailyInsight.country).filter(
        DailyInsight.workspace_id == ctx.id, DailyInsight.provider == provider, DailyInsight.country != "").distinct()]
    return {"range": {"since": s, "until": u}, "provider": provider,
            "account": {"name": conn.account_name, "currency": conn.currency, "timezone": conn.timezone} if conn else None,
            "countries": sorted(countries), "rows": rows,
            "notes": (["Google conversions by country include all primary conversion actions."]
                      if provider == "google" and (country or group == "country") else []),
            # CRM figures are shown next to, never mixed into, platform results.
            "crm": {"connected": has_crm, "qualified_leads": qualified if has_crm else None,
                    "sales_value": crm_sales}}


@router.get("/workspaces/{workspace_id}/reports.csv")
def report_csv(ctx: WorkspaceContext = Depends(workspace_member("viewer")), db: Session = Depends(get_db),
               provider: str = Query(..., pattern="^(meta|google)$"), group: str = "campaign",
               days: int = Query(30, ge=1, le=365), since: Optional[date] = None, until: Optional[date] = None,
               country: Optional[str] = None):
    billing.require_feature(db, ctx.id, "csv", "CSV export is a paid feature.")
    s, u = _range(db, ctx.id, days, since, until)
    rows = _report(db, ctx.id, provider, s, u, country, group)
    buf = io.StringIO()
    cols = ["name", "currency", "spend", "impressions", "clicks", "cpc", "ctr", "leads", "cost_per_lead",
            "purchases", "cost_per_purchase", "purchase_value", "roas"]
    w = csv.writer(buf)
    w.writerow([group] + cols[1:])
    for r in rows:
        # Prefix values that a spreadsheet would treat as formulas.
        name = r["name"]
        if name[:1] in ("=", "+", "-", "@"):
            name = "'" + name
        w.writerow([name] + ["" if r[c] is None else r[c] for c in cols[1:]])
    fname = f"flashqc-{provider}-{group}-{s}-{u}.csv"
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="{fname}"'})


class RoiIn(BaseModel):
    since: date
    until: date
    other_costs: Optional[Decimal] = None  # product cost, fees, staff time for the period


@router.post("/workspaces/{workspace_id}/roi")
def roi(body: RoiIn, ctx: WorkspaceContext = Depends(workspace_member("viewer")), db: Session = Depends(get_db)):
    """ROI uses CRM sales (real revenue) and all costs. If either is missing
    we say so instead of guessing."""
    conns = db.query(AdConnection).filter(AdConnection.workspace_id == ctx.id, AdConnection.status == "connected").all()
    if len({c.currency for c in conns}) > 1:
        return {"roi": None, "reason": "Your ad accounts use different currencies, so we can't add the spend together."}
    has_crm, _, revenue, _ = crm_stats(db, ctx.id, body.since, body.until)
    spend = M.totals({"spend": r.spend} for r in _filtered(db, ctx.id, None, body.since, body.until).all())["spend"]
    if not has_crm:
        return {"roi": None, "reason": "Connect your CRM so we know your real sales."}
    if body.other_costs is None:
        return {"roi": None, "reason": "Add your other costs (product, fees) for this period."}
    return {"roi": M.roi(revenue, spend, body.other_costs), "revenue": revenue, "ad_spend": spend,
            "other_costs": body.other_costs, "reason": None}


@router.post("/workspaces/{workspace_id}/explain")
def explain(ctx: WorkspaceContext = Depends(workspace_member("viewer")), db: Session = Depends(get_db),
            days: int = Query(30, ge=1, le=365)):
    """Plain-language explanation of numbers already computed in code. The AI
    gets the computed figures and is told not to invent any."""
    s, u = _range(db, ctx.id, days, None, None)
    data = overview(db, ctx.workspace, s, u)
    facts = [f"{a['ad_name']}: {a['status']}. {a['reason']}" for a in data["ads"][:8]]
    fallback = " ".join(facts[:3]) or "No ads have results yet."
    key = os.getenv("GEMINI_API_KEY")
    if not key or ctx.workspace.is_demo or not billing.ai_allowed(db, ctx.workspace):
        db.commit()
        return {"text": fallback, "source": "rules"}
    db.commit()
    try:
        import google.generativeai as genai
        genai.configure(api_key=key)
        prompt = ("Explain these ad results to a small-business owner in 3 short sentences. Use only these "
                  "facts and numbers; do not add any number that is not here.\n" + "\n".join(facts) +
                  "\nNext steps: " + "; ".join(data["next_steps"]))
        text = genai.GenerativeModel(os.getenv("GEMINI_MODEL", "gemini-2.5-flash")).generate_content(prompt).text
        return {"text": text.strip(), "source": "ai"}
    except Exception:  # noqa: BLE001
        return {"text": fallback, "source": "rules"}
