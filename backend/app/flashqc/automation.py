"""Scheduled analysis: budget alerts, recommendations, tracking checks, and
opt-in auto-pause.

Auto-pause only runs when ALL of these hold:
- the workspace owner turned it on (off by default),
- the server-wide off switch FLASHQC_AUTOPAUSE_DISABLED is not "1",
- tracking checks pass (the account is recording results at all),
- the campaign passed minimum spend, impressions and days of data,
- its cost per result is above the owner's chosen multiple of the typical one.
Every pause is written to the audit log. Budget increases are never automatic.
"""
import os
from datetime import timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

from app.flashqc import audit, metrics as M
from app.flashqc.billing.service import plan_for
from app.flashqc.models import AdConnection, CampaignDraft, DailyInsight, Recommendation, Workspace
from app.flashqc.providers import ProviderError
from app.flashqc.service import (account_today, ad_stats, creds_for, crm_stats, provider_for, settings_for,
                                 thresholds, workspace_goal)


def _upsert(db, ws_id, kind, title, reason, provider=None, campaign_id=None, ad_id=None, metrics=None):
    rec = db.query(Recommendation).filter(Recommendation.workspace_id == ws_id, Recommendation.kind == kind,
                                          Recommendation.campaign_id == campaign_id, Recommendation.ad_id == ad_id,
                                          Recommendation.status == "open").first()
    if rec is None:
        rec = Recommendation(workspace_id=ws_id, kind=kind, provider=provider, campaign_id=campaign_id, ad_id=ad_id,
                             title=title, reason=reason)
        db.add(rec)
    rec.title, rec.reason = title, reason
    rec.metrics = {k: (str(v) if isinstance(v, Decimal) else v) for k, v in (metrics or {}).items()}
    return rec


def tracking_ok(db: Session, conn: AdConnection, since, until) -> tuple[bool, str]:
    rows = db.query(DailyInsight).filter(DailyInsight.connection_id == conn.id, DailyInsight.level == "ad",
                                         DailyInsight.date >= since, DailyInsight.date <= until).all()
    t = M.totals({"spend": r.spend, "clicks": r.clicks, "leads": r.leads, "purchases": r.purchases} for r in rows)
    if not rows:
        return False, "No data synced yet."
    if conn.last_sync_at is None or conn.status != "connected":
        return False, "The account connection needs attention."
    if t["clicks"] >= 200 and t["leads"] + t["purchases"] == 0:
        return False, f"{t['clicks']} clicks but zero results recorded. Check that the lead form or conversion tracking works."
    return True, ""


async def analyze(db: Session, ws: Workspace) -> dict:
    s = settings_for(db, ws.id)
    conns = db.query(AdConnection).filter(AdConnection.workspace_id == ws.id, AdConnection.status == "connected").all()
    report = {"alerts": 0, "recommendations": 0, "paused": []}
    if not conns:
        return report
    today = account_today(conns[0])
    until = today - timedelta(days=1)
    since = until - timedelta(days=13)

    # Budget alert: yesterday's spend, per account (currencies never mixed).
    if s.daily_budget_alert:
        for c in conns:
            spent = sum(Decimal(r.spend) for r in db.query(DailyInsight).filter(
                DailyInsight.connection_id == c.id, DailyInsight.level == "ad", DailyInsight.date == until))
            if spent > Decimal(s.daily_budget_alert):
                _upsert(db, ws.id, "budget_alert", f"{c.account_name} spent {c.currency} {spent:,.2f} yesterday",
                        f"That's above your alert level of {c.currency} {Decimal(s.daily_budget_alert):,.2f} per day.",
                        provider=c.provider, campaign_id=f"acct:{c.external_account_id}:{until}")
                report["alerts"] += 1

    has_crm, _, _, by_ad = crm_stats(db, ws.id, since, until)
    goal = workspace_goal(db, ws.id, since, until)
    for c in conns:
        ok, why = tracking_ok(db, c, since, until)
        if not ok:
            _upsert(db, ws.id, "tracking", f"Check tracking on {c.account_name}", why, provider=c.provider)
            report["recommendations"] += 1
        ads = M.classify(ad_stats(db, ws.id, c.provider, since, until, by_ad), goal, has_crm, thresholds(s), c.currency or "")
        for a in ads:
            if a.status in ("Not working", "Working"):
                kind = "pause_candidate" if a.status == "Not working" else "scale_candidate"
                title = (f"Consider pausing \"{a.ad_name}\"" if kind == "pause_candidate"
                         else f"\"{a.ad_name}\" is doing well")
                _upsert(db, ws.id, kind, title, a.reason, provider=c.provider, campaign_id=a.campaign_id, ad_id=a.ad_id,
                        metrics={"spend": a.spend, "metric": a.metric_name, "value": a.metric_value})
                report["recommendations"] += 1
        if ok:
            report["paused"] += await _auto_pause(db, ws, c, ads, s, since, until)
    db.commit()
    return report


async def _auto_pause(db, ws, conn, ads, s, since, until) -> list:
    if not s.auto_pause_enabled or os.getenv("FLASHQC_AUTOPAUSE_DISABLED", "0") == "1":
        return []
    if "auto_pause" not in plan_for(db, ws.id).features:  # plan was downgraded
        return []
    days_with_data = db.query(DailyInsight.date).filter(DailyInsight.connection_id == conn.id,
                                                        DailyInsight.date >= since).distinct().count()
    if days_with_data < s.min_days:
        return []
    measurable = [a for a in ads if a.metric_value is not None and a.status != "Collecting data"]
    if len(measurable) < 2:
        return []
    lower_better = measurable[0].metric_name != "ROAS"
    bench = sorted(a.metric_value for a in measurable)[len(measurable) // 2]
    by_campaign: dict = {}
    for a in ads:
        by_campaign.setdefault(a.campaign_id, []).append(a)
    paused = []
    # Only campaigns FlashQC created and that are live.
    for d in db.query(CampaignDraft).filter(CampaignDraft.workspace_id == ws.id, CampaignDraft.provider == conn.provider,
                                            CampaignDraft.status == "active").all():
        cads = by_campaign.get(d.provider_campaign_id, [])
        if not cads or any(a.status != "Not working" for a in cads):
            continue
        spend = sum(a.spend for a in cads)
        imps = sum(a.impressions for a in cads)
        if spend < Decimal(s.min_spend) or imps < s.min_impressions:
            continue
        results = sum((Decimal(a.qualified_leads) if a.metric_name == "Cost per qualified lead" else
                       a.purchases if a.metric_name in ("ROAS", "Cost per purchase") else a.leads) for a in cads)
        mult = Decimal(s.pause_when_cost_above_multiple)
        if lower_better:
            cost = spend / results if results else None
            bad = cost is None and spend >= bench * mult or (cost is not None and cost > bench * mult)
        else:
            value = sum(a.purchase_value for a in cads) / spend
            bad = value < bench / mult
        if not bad:
            continue
        try:
            st = await provider_for(conn).set_campaign_status(creds_for(conn), d.provider_campaign_id, False)
        except ProviderError as exc:
            audit.record(db, ws.id, "campaign.auto_pause_failed", actor="automation", provider=conn.provider,
                         target_type="campaign", target_id=d.provider_campaign_id, detail={"error": exc.message})
            continue
        d.status, d.provider_status = "paused", st.get("status")
        audit.record(db, ws.id, "campaign.auto_paused", actor="automation", provider=conn.provider,
                     target_type="campaign", target_id=d.provider_campaign_id,
                     detail={"spend": str(spend), "benchmark": str(bench), "multiple": str(mult),
                             "rule": "all ads Not working and cost above multiple of typical"})
        paused.append(d.provider_campaign_id)
    return paused
