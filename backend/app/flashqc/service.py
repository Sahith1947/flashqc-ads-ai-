"""Shared workspace logic: credentials, syncing provider data, and building
the numbers the Overview, Reports and Automation screens show."""
import logging
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional
from zoneinfo import ZoneInfo

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.token_encryption import decrypt_token
from app.flashqc import metrics as M
from app.flashqc.audit import redact_text
from app.flashqc.models import AdConnection, AutomationSettings, DailyInsight, Lead, SyncRun, Workspace
from app.flashqc.providers import Credentials, ProviderError, get_provider

log = logging.getLogger("flashqc")


def provider_for(conn: AdConnection):
    return get_provider(conn.provider, demo=conn.is_demo)


def creds_for(conn: AdConnection) -> Credentials:
    return Credentials(
        access_token=decrypt_token(conn.encrypted_access_token) if conn.encrypted_access_token else None,
        refresh_token=decrypt_token(conn.encrypted_refresh_token) if conn.encrypted_refresh_token else None,
        account_id=conn.external_account_id,
        login_customer_id=conn.login_customer_id,
    )


def account_today(conn: AdConnection) -> date:
    """'Today' in the ad account's timezone, which is how providers bucket days."""
    try:
        return datetime.now(ZoneInfo(conn.timezone or "UTC")).date()
    except Exception:  # noqa: BLE001
        return datetime.now(timezone.utc).date()


def settings_for(db: Session, workspace_id: str) -> AutomationSettings:
    s = db.get(AutomationSettings, workspace_id)
    if s is None:
        s = AutomationSettings(workspace_id=workspace_id, reporting_sync_enabled=True, auto_pause_enabled=False,
                               min_spend=Decimal("50"), min_impressions=1000, min_days=3,
                               pause_when_cost_above_multiple=Decimal("2"))
        db.add(s)
        db.flush()
    return s


async def sync_connection(db: Session, conn: AdConnection, days: int = 30) -> SyncRun:
    run = SyncRun(workspace_id=conn.workspace_id, connection_id=conn.id, status="running")
    db.add(run)
    db.commit()
    until = account_today(conn)
    since = until - timedelta(days=days - 1)
    try:
        rows = await provider_for(conn).fetch_insights(creds_for(conn), since, until)
        # Replace the window: provider numbers for recent days keep changing
        # (late conversions), so the latest pull is the truth.
        db.query(DailyInsight).filter(DailyInsight.connection_id == conn.id,
                                      DailyInsight.date >= since, DailyInsight.date <= until).delete()
        for r in rows:
            db.add(DailyInsight(workspace_id=conn.workspace_id, connection_id=conn.id, provider=conn.provider,
                                currency=conn.currency, **r))
        conn.last_sync_at = datetime.now(timezone.utc)
        conn.last_error = None
        if conn.status in ("error",):
            conn.status = "connected"
        run.status, run.rows = "ok", len(rows)
    except ProviderError as exc:
        db.rollback()
        run = db.merge(run)
        conn = db.merge(conn)
        conn.last_error = redact_text(exc.message)
        conn.status = "needs_reconnect" if exc.reconnect else "error"
        run.status, run.error = "failed", redact_text(exc.message)
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        run = db.merge(run)
        conn = db.merge(conn)
        msg = redact_text(f"{type(exc).__name__}: {exc}")
        log.exception("sync failed for connection %s", conn.id)
        conn.last_error, conn.status = msg, "error"
        run.status, run.error = "failed", msg
    run.finished_at = datetime.now(timezone.utc)
    db.commit()
    return run


def _filtered(db: Session, workspace_id: str, provider: Optional[str], since: date, until: date,
              country: Optional[str] = None, campaign_id: Optional[str] = None):
    q = db.query(DailyInsight).filter(DailyInsight.workspace_id == workspace_id,
                                      DailyInsight.date >= since, DailyInsight.date <= until)
    if provider:
        q = q.filter(DailyInsight.provider == provider)
    if campaign_id:
        q = q.filter(DailyInsight.campaign_id == campaign_id)
    if country:
        # Meta rows carry country on ad rows; Google needs its campaign geo rows.
        q = q.filter(DailyInsight.country == country)
        return q.filter((DailyInsight.level == "ad") & (DailyInsight.provider == "meta")
                        | (DailyInsight.level == "campaign_country") & (DailyInsight.provider == "google"))
    return q.filter(DailyInsight.level == "ad")


def _row(i: DailyInsight) -> dict:
    return {"spend": i.spend, "impressions": i.impressions, "clicks": i.clicks, "leads": i.leads,
            "purchases": i.purchases, "purchase_value": i.purchase_value}


def crm_stats(db: Session, workspace_id: str, since: date, until: date):
    start = datetime.combine(since, datetime.min.time(), tzinfo=timezone.utc)
    end = datetime.combine(until + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc)
    from app.flashqc.models import Integration
    has_crm = db.query(Integration.id).filter(Integration.workspace_id == workspace_id).first() is not None
    qualified = db.query(Lead).filter(Lead.workspace_id == workspace_id, Lead.qualified.is_(True),
                                      Lead.qualified_at >= start, Lead.qualified_at < end).all()
    sales = db.query(func.coalesce(func.sum(Lead.sale_value), 0)).filter(
        Lead.workspace_id == workspace_id, Lead.sale_at >= start, Lead.sale_at < end).scalar()
    by_ad: dict = {}
    for l in qualified:
        if l.ad_id:
            by_ad[l.ad_id] = by_ad.get(l.ad_id, 0) + 1
    return has_crm, len(qualified), (Decimal(sales) if has_crm else None), by_ad


def ad_stats(db, workspace_id, provider, since, until, qualified_by_ad, country=None) -> list[M.AdStats]:
    rows = _filtered(db, workspace_id, provider, since, until, country).filter(DailyInsight.level == "ad").all()
    ads: dict = {}
    for r in rows:
        a = ads.get((r.provider, r.ad_id))
        if a is None:
            a = ads[(r.provider, r.ad_id)] = M.AdStats(r.provider, r.campaign_id, r.campaign_name or "", r.ad_id, r.ad_name or r.ad_id)
        a.spend += Decimal(r.spend)
        a.impressions += r.impressions
        a.clicks += r.clicks
        a.leads += Decimal(r.leads)
        a.purchases += Decimal(r.purchases)
        a.purchase_value += Decimal(r.purchase_value)
    for a in ads.values():
        a.qualified_leads = qualified_by_ad.get(a.ad_id, 0)
    return list(ads.values())


def workspace_goal(db: Session, workspace_id: str, since: date, until: date) -> str:
    t = M.totals(_row(i) for i in _filtered(db, workspace_id, None, since, until).all())
    return "sales" if t["purchases"] > t["leads"] / 4 and t["purchases"] > 0 else "leads"


def thresholds(s: AutomationSettings) -> M.Thresholds:
    return M.Thresholds(min_spend=Decimal(s.min_spend), min_impressions=s.min_impressions)


def _daily(rows, since: date, until: date) -> list[dict]:
    """Spend, clicks and leads per day (every day in range, zeros included) for charts."""
    by = {}
    for r in rows:
        d = by.setdefault(r.date, [0.0, 0, 0.0])
        d[0] += float(r.spend)
        d[1] += r.clicks
        d[2] += float(r.leads)
    out, d = [], since
    while d <= until:
        s, c, ld = by.get(d, (0.0, 0, 0.0))
        out.append({"date": d.isoformat(), "spend": round(s, 2), "clicks": c, "leads": ld})
        d += timedelta(days=1)
    return out


def _previous(db: Session, ws_id: str, provider, since: date, until: date, country) -> dict:
    """The same number of days just before the range, for "up/down vs before"."""
    span = (until - since).days + 1
    p_until = since - timedelta(days=1)
    p_since = p_until - timedelta(days=span - 1)
    t = M.totals(_row(r) for r in _filtered(db, ws_id, provider, p_since, p_until, country).all())
    sm = M.summary(t, None, None)
    return {"since": p_since, "until": p_until, **{k: sm[k] for k in ("spend", "leads", "cost_per_lead", "clicks", "cpc", "roas")}}


def overview(db: Session, ws: Workspace, since: date, until: date, provider: Optional[str] = None,
             country: Optional[str] = None, goal: Optional[str] = None) -> dict:
    conns = db.query(AdConnection).filter(AdConnection.workspace_id == ws.id).all()
    connected = [c for c in conns if c.status == "connected"]
    currencies = sorted({c.currency for c in connected if c.currency})
    rows = _filtered(db, ws.id, provider, since, until, country).all()
    t = M.totals(_row(r) for r in rows)
    has_crm, qualified, crm_sales, by_ad = crm_stats(db, ws.id, since, until)
    goal = goal or workspace_goal(db, ws.id, since, until)
    s = settings_for(db, ws.id)
    ads = M.classify(ad_stats(db, ws.id, provider, since, until, by_ad, country), goal, has_crm, thresholds(s),
                     currencies[0] if len(currencies) == 1 else "")
    return {
        "workspace": {"id": ws.id, "name": ws.name, "is_demo": ws.is_demo},
        "range": {"since": since, "until": until},
        "currency": currencies[0] if len(currencies) == 1 else None,
        "mixed_currencies": len(currencies) > 1,
        "connections": [{"provider": c.provider, "status": c.status, "account_name": c.account_name,
                         "currency": c.currency, "timezone": c.timezone, "last_sync_at": c.last_sync_at} for c in conns],
        "goal": goal,
        "has_crm": has_crm,
        # Never add up money in different currencies: show each platform alone.
        "summary": None if len(currencies) > 1 and not provider else M.summary(t, qualified if has_crm else None, crm_sales),
        "summary_by_provider": {
            p: M.summary(M.totals(_row(r) for r in rows if r.provider == p), None, None)
            for p in sorted({r.provider for r in rows})
        },
        "ads": [M.as_dict(a) for a in ads],
        "daily": _daily(rows, since, until) if len(currencies) <= 1 else None,
        "previous": _previous(db, ws.id, provider, since, until, country) if len(currencies) <= 1 else None,
        "next_steps": M.next_steps(ads, all(c.status == "connected" for c in conns) and bool(conns), has_crm),
    }
