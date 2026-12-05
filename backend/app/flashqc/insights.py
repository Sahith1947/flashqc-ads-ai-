"""Insights computed in code from the synced data we store.

1. Category benchmarks: every workspace's last-30-day cost per lead, CTR and
   CPC, grouped by business category, platform and currency. A benchmark is
   only stored when MIN_WORKSPACES or more workspaces contribute, so nobody
   can read another client's figures out of it. Demo and real data are kept
   apart.
2. Per-workspace insights: how this client compares with its category,
   week-over-week change, ads losing click-through (creative fatigue), the
   best and worst country, unusual spend days and CRM lead quality.

All of this is plain statistics (medians, quartiles, z-scores). The language
model only writes the optional plain-English summary.
"""
import statistics
from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.flashqc import ai, categories
from app.flashqc.models import AdConnection, BusinessProfile, CategoryBenchmark, DailyInsight, Lead, Workspace
from app.flashqc.service import account_today

MIN_WORKSPACES = 3
WINDOW = 30
MIN_LEADS = 3


def _quartiles(xs: list[float]) -> dict:
    xs = sorted(xs)
    if len(xs) == 1:
        return {"p25": xs[0], "median": xs[0], "p75": xs[0]}
    q = statistics.quantiles(xs, n=4, method="inclusive")
    return {"p25": round(q[0], 4), "median": round(q[1], 4), "p75": round(q[2], 4)}


def _ws_metrics(db: Session, conn: AdConnection, until: date, days: int = WINDOW) -> dict | None:
    since = until - timedelta(days=days - 1)
    r = db.query(func.sum(DailyInsight.spend), func.sum(DailyInsight.impressions), func.sum(DailyInsight.clicks),
                 func.sum(DailyInsight.leads)).filter(
        DailyInsight.connection_id == conn.id, DailyInsight.level == "ad",
        DailyInsight.date >= since, DailyInsight.date <= until).one()
    spend, imp, clicks, leads = (float(x or 0) for x in r)
    if imp < 1000 or spend <= 0:
        return None
    m = {"ctr": clicks / imp, "spend": spend}
    if clicks:
        m["cpc"] = spend / clicks
    if leads >= MIN_LEADS:
        m["cpl"] = spend / leads
    return m


def refresh_benchmarks(db: Session) -> int:
    """Rebuild every category benchmark. Returns how many were stored."""
    groups: dict[tuple, list[dict]] = defaultdict(list)
    rows = (db.query(AdConnection, BusinessProfile.category, Workspace.is_demo)
            .join(BusinessProfile, BusinessProfile.workspace_id == AdConnection.workspace_id)
            .join(Workspace, Workspace.id == AdConnection.workspace_id)
            .filter(AdConnection.status == "connected", BusinessProfile.category.isnot(None)).all())
    for conn, cat, is_demo in rows:
        if not conn.currency:
            continue
        m = _ws_metrics(db, conn, account_today(conn) - timedelta(days=1))
        if m:
            groups[(cat, conn.provider, conn.currency, bool(is_demo))].append(m)
    db.query(CategoryBenchmark).delete()
    stored = 0
    for (cat, provider, currency, is_demo), ms in groups.items():
        if len(ms) < MIN_WORKSPACES:
            continue
        metrics = {}
        for key in ("cpl", "ctr", "cpc"):
            vals = [m[key] for m in ms if key in m]
            if len(vals) >= MIN_WORKSPACES:
                metrics[key] = _quartiles(vals) | {"n": len(vals)}
        if metrics:
            db.add(CategoryBenchmark(category=cat, provider=provider, currency=currency, is_demo=is_demo,
                                     workspaces=len(ms), window_days=WINDOW, metrics=metrics))
            stored += 1
    db.commit()
    return stored


# ------------------------------------------------------------ per workspace

def _money(v: float, cur: str) -> str:
    return f"{cur} {v:,.0f}" if v >= 1000 else f"{cur} {v:,.2f}"


def _pct(a: float, b: float) -> float:
    return (a - b) / b * 100 if b else 0.0


def _sums(rows) -> dict:
    s = {"spend": 0.0, "impressions": 0, "clicks": 0, "leads": 0.0}
    for r in rows:
        s["spend"] += float(r.spend)
        s["impressions"] += r.impressions
        s["clicks"] += r.clicks
        s["leads"] += float(r.leads)
    return s


def workspace_insights(db: Session, ws: Workspace) -> list[dict]:
    prof = db.query(BusinessProfile).filter(BusinessProfile.workspace_id == ws.id).first()
    cat = categories.get(prof.category if prof else None)
    out: list[dict] = []
    for conn in db.query(AdConnection).filter(AdConnection.workspace_id == ws.id, AdConnection.status == "connected"):
        cur = conn.currency or ""
        pname = "Meta" if conn.provider == "meta" else "Google Ads"
        until = account_today(conn) - timedelta(days=1)
        base = db.query(DailyInsight).filter(DailyInsight.connection_id == conn.id)
        rows = base.filter(DailyInsight.level == "ad", DailyInsight.date > until - timedelta(days=WINDOW),
                           DailyInsight.date <= until).all()
        if not rows:
            continue

        # 1. against the category
        mine = _ws_metrics(db, conn, until)
        bench = (db.query(CategoryBenchmark).filter_by(category=prof.category, provider=conn.provider, currency=cur,
                                                       is_demo=bool(ws.is_demo)).first() if prof and prof.category else None)
        if mine and bench:
            for key, label, lower_better in (("cpl", "cost per lead", True), ("ctr", "click-through rate", False),
                                             ("cpc", "cost per click", True)):
                if key not in mine or key not in bench.metrics:
                    continue
                b = bench.metrics[key]
                v = mine[key]
                fmt = (lambda x: f"{x * 100:.2f}%") if key == "ctr" else (lambda x: _money(x, cur))
                if b["p75"] <= b["p25"]:
                    continue  # no spread to compare against
                better = v < b["p25"] if lower_better else v > b["p75"]
                worse = v > b["p75"] if lower_better else v < b["p25"]
                if better or worse:
                    out.append({
                        "kind": "benchmark", "provider": conn.provider, "metric": key,
                        "severity": "good" if better else "warn",
                        "title": f"Your {pname} {label} is {'better' if better else 'worse'} than most {cat.label.lower()} accounts",
                        "detail": f"Yours: {fmt(v)}. Similar accounts: {fmt(b['p25'])} to {fmt(b['p75'])} "
                                  f"(middle half of {bench.workspaces} accounts, last {bench.window_days} days).",
                        "value": v, "benchmark": b})

        # 2. week over week
        this_w = _sums(r for r in rows if r.date > until - timedelta(days=7))
        last_w = _sums(r for r in rows if until - timedelta(days=14) < r.date <= until - timedelta(days=7))
        if last_w["spend"] > 0 and this_w["spend"] > 0 and this_w["leads"] >= MIN_LEADS and last_w["leads"] >= MIN_LEADS:
            c1, c0 = this_w["spend"] / this_w["leads"], last_w["spend"] / last_w["leads"]
            ch = _pct(c1, c0)
            if abs(ch) >= 20:
                out.append({"kind": "trend", "provider": conn.provider, "metric": "cpl",
                            "severity": "good" if ch < 0 else "warn",
                            "title": f"{pname} cost per lead {'fell' if ch < 0 else 'rose'} {abs(ch):.0f}% this week",
                            "detail": f"{_money(c1, cur)} in the last 7 days vs {_money(c0, cur)} the week before "
                                      f"({this_w['leads']:.0f} vs {last_w['leads']:.0f} leads)."})

        # 3. creative fatigue: CTR last 7 days well below the 14 days before
        by_ad: dict[str, list] = defaultdict(list)
        for r in rows:
            by_ad[r.ad_id].append(r)
        for ad_rows in by_ad.values():
            recent = _sums(r for r in ad_rows if r.date > until - timedelta(days=7))
            before = _sums(r for r in ad_rows if until - timedelta(days=21) < r.date <= until - timedelta(days=7))
            if recent["impressions"] >= 1000 and before["impressions"] >= 1000 and before["clicks"] >= 10:
                ctr1, ctr0 = recent["clicks"] / recent["impressions"], before["clicks"] / before["impressions"]
                if ctr1 < 0.7 * ctr0:
                    name = ad_rows[0].ad_name or ad_rows[0].ad_id
                    out.append({"kind": "fatigue", "provider": conn.provider, "severity": "warn",
                                "title": f'"{name}" is getting fewer clicks',
                                "detail": f"Click-through fell from {ctr0 * 100:.2f}% to {ctr1 * 100:.2f}% over the last "
                                          "week. People may have seen it too often; try a new image or headline."})

        # 4. countries (Meta rows carry country; Google has a separate breakdown)
        level = "ad" if conn.provider == "meta" else "campaign_country"
        geo = base.filter(DailyInsight.level == level, DailyInsight.country != "",
                          DailyInsight.date > until - timedelta(days=WINDOW), DailyInsight.date <= until).all()
        by_c: dict[str, list] = defaultdict(list)
        for r in geo:
            by_c[r.country].append(r)
        cpl_c = {c: s["spend"] / s["leads"] for c, s in ((c, _sums(rs)) for c, rs in by_c.items()) if s["leads"] >= MIN_LEADS}
        if len(cpl_c) >= 2:
            best, worst = min(cpl_c, key=cpl_c.get), max(cpl_c, key=cpl_c.get)
            if cpl_c[worst] >= 1.5 * cpl_c[best]:
                out.append({"kind": "country", "provider": conn.provider, "severity": "info",
                            "title": f"{pname} leads cost least in {best}",
                            "detail": f"{best}: {_money(cpl_c[best], cur)} per lead. {worst}: {_money(cpl_c[worst], cur)}. "
                                      "Consider moving budget toward the cheaper market."})

        # 5. unusual spend yesterday (more than 3 standard deviations above the prior 14 days)
        daily = defaultdict(float)
        for r in rows:
            daily[r.date] += float(r.spend)
        prior = [daily.get(until - timedelta(days=i), 0.0) for i in range(1, 15)]
        if len([x for x in prior if x > 0]) >= 7:
            mu, sd = statistics.mean(prior), statistics.pstdev(prior)
            y = daily.get(until, 0.0)
            if sd > 0 and (y - mu) / sd > 3:
                out.append({"kind": "anomaly", "provider": conn.provider, "severity": "warn",
                            "title": f"{pname} spent more than usual yesterday",
                            "detail": f"{_money(y, cur)} vs a typical {_money(mu, cur)} a day. Check for budget changes."})

    # 6. lead quality from the CRM, by campaign
    since = date.today() - timedelta(days=WINDOW)
    leads = db.query(Lead).filter(Lead.workspace_id == ws.id, Lead.created_at >= since, Lead.campaign_id.isnot(None)).all()
    by_camp: dict[str, list] = defaultdict(list)
    for lead in leads:
        by_camp[lead.campaign_id].append(lead)
    rates = {c: sum(1 for x in ls if x.qualified) / len(ls) for c, ls in by_camp.items() if len(ls) >= 10}
    if len(rates) >= 2:
        best, worst = max(rates, key=rates.get), min(rates, key=rates.get)
        if rates[best] - rates[worst] >= 0.2:
            names = dict(db.query(DailyInsight.campaign_id, DailyInsight.campaign_name)
                         .filter(DailyInsight.workspace_id == ws.id, DailyInsight.campaign_id.in_([best, worst])).distinct().all())
            out.append({"kind": "quality", "provider": None, "severity": "info",
                        "title": "Lead quality differs a lot between campaigns",
                        "detail": f'{rates[best] * 100:.0f}% of leads from "{names.get(best, best)}" qualified in your CRM, '
                                  f'vs {rates[worst] * 100:.0f}% from "{names.get(worst, worst)}".'})
    order = {"warn": 0, "good": 1, "info": 2}
    return sorted(out, key=lambda i: order[i["severity"]])


def summarise(items: list[dict], ws: Workspace, ai_ok: bool = False) -> tuple[str, str]:
    """Plain-English paragraph for a beginner. AI writes it when available;
    otherwise a rules version. The AI only sees numbers already computed."""
    if not items:
        return ("Nothing stands out yet. Insights appear once your ads have about a week of results.", "rules")
    data = ai.json_call(
        "Explain these ad account findings to a small-business owner who is new to ads, in at most 4 short "
        "sentences. Use only the facts given; don't add numbers. End with the single most useful next step. "
        'Return JSON {"summary": "..."}.\n' + "\n".join(f"- {i['title']}: {i['detail']}" for i in items[:8]),
        not ai_ok)
    if data and isinstance(data.get("summary"), str):
        return data["summary"][:800], "ai"
    warn = [i for i in items if i["severity"] == "warn"]
    good = [i for i in items if i["severity"] == "good"]
    parts = []
    if good:
        parts.append(good[0]["title"] + ".")
    if warn:
        parts.append(f"{len(warn)} thing{'s' if len(warn) > 1 else ''} need{'s' if len(warn) == 1 else ''} attention, "
                     f"starting with this one. {warn[0]['title']}.")
    else:
        parts.append("Nothing needs urgent attention.")
    return " ".join(parts), "rules"
