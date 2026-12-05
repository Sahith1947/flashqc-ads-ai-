"""All performance maths lives here, in plain code. AI may explain these
numbers but never computes them.

Ranking rules
- Lead ads: cost per qualified lead (CPQL) when CRM qualification data exists
  for the workspace, otherwise cost per lead.
- Sales ads: ROAS when purchase value is reported, otherwise cost per purchase.
- An ad is "Collecting data" until it passes minimum spend, impressions and
  result thresholds; we never label an ad from a tiny sample.
"""
from dataclasses import dataclass, field, asdict
from decimal import Decimal
from statistics import median
from typing import Iterable, Optional

ZERO = Decimal("0")


@dataclass
class Thresholds:
    min_spend: Decimal = Decimal("50")
    min_impressions: int = 1000
    min_results: int = 3
    margin: Decimal = Decimal("0.15")  # +/-15% around the benchmark is "Steady"


@dataclass
class AdStats:
    provider: str
    campaign_id: str
    campaign_name: str
    ad_id: str
    ad_name: str
    spend: Decimal = ZERO
    impressions: int = 0
    clicks: int = 0
    leads: Decimal = ZERO
    qualified_leads: int = 0
    purchases: Decimal = ZERO
    purchase_value: Decimal = ZERO
    status: str = ""
    reason: str = ""
    metric_name: str = ""
    metric_value: Optional[Decimal] = None
    extra: dict = field(default_factory=dict)


def safe_div(a, b) -> Optional[Decimal]:
    a, b = Decimal(a), Decimal(b)
    if b == 0:
        return None
    return (a / b).quantize(Decimal("0.01"))


def totals(rows: Iterable[dict]) -> dict:
    t = {"spend": ZERO, "impressions": 0, "clicks": 0, "leads": ZERO, "purchases": ZERO, "purchase_value": ZERO}
    for r in rows:
        for k in t:
            t[k] += type(t[k])(r.get(k) or 0)
    return t


def summary(t: dict, qualified_leads: Optional[int], crm_sales_value: Optional[Decimal]) -> dict:
    """Headline numbers. Values are None when the data can't support them."""
    out = {
        "spend": t["spend"],
        "impressions": t["impressions"],
        "clicks": t["clicks"],
        "cpc": safe_div(t["spend"], t["clicks"]),
        "ctr": safe_div(Decimal(t["clicks"]) * 100, t["impressions"]),
        "leads": t["leads"],
        "cost_per_lead": safe_div(t["spend"], t["leads"]),
        "qualified_leads": qualified_leads,
        "cost_per_qualified_lead": safe_div(t["spend"], qualified_leads) if qualified_leads else None,
        "purchases": t["purchases"],
        "cost_per_purchase": safe_div(t["spend"], t["purchases"]),
        # Platform-attributed. ROAS only when the platform reports value.
        "purchase_value": t["purchase_value"],
        "roas": safe_div(t["purchase_value"], t["spend"]) if t["purchase_value"] > 0 else None,
        # CRM sales are reported separately, never merged into platform results.
        "crm_sales_value": crm_sales_value,
    }
    return out


def roi(revenue: Optional[Decimal], ad_spend: Decimal, other_costs: Optional[Decimal]) -> Optional[Decimal]:
    """ROI = (revenue - all costs) / all costs. Only when revenue AND the
    non-ad costs (cost of goods, fees) are known; otherwise None."""
    if revenue is None or other_costs is None:
        return None
    cost = ad_spend + other_costs
    if cost == 0:
        return None
    return ((revenue - cost) / cost * 100).quantize(Decimal("0.1"))


def _fmt(v: Decimal, currency: str) -> str:
    return f"{currency} {v:,.2f}".strip()


def classify(ads: list[AdStats], goal: str, has_crm: bool, th: Thresholds, currency: str = "") -> list[AdStats]:
    """Label each ad Working / Steady / Not working / Collecting data, with
    the reason in words. ``goal`` is 'leads' or 'sales'."""
    lower_is_better = True
    if goal == "sales":
        use_roas = any(a.purchase_value > 0 for a in ads)
        if use_roas:
            name, lower_is_better = "ROAS", False
            value = lambda a: safe_div(a.purchase_value, a.spend)
            results = lambda a: a.purchases
        else:
            name = "Cost per purchase"
            value = lambda a: safe_div(a.spend, a.purchases)
            results = lambda a: a.purchases
    elif has_crm:
        name = "Cost per qualified lead"
        value = lambda a: safe_div(a.spend, a.qualified_leads)
        results = lambda a: Decimal(a.qualified_leads)
    else:
        name = "Cost per lead"
        value = lambda a: safe_div(a.spend, a.leads)
        results = lambda a: a.leads

    ready = []
    for a in ads:
        a.metric_name = name
        a.metric_value = value(a)
        missing = []
        if a.spend < th.min_spend:
            missing.append(f"spend {_fmt(a.spend, currency)} of {_fmt(th.min_spend, currency)}")
        if a.impressions < th.min_impressions:
            missing.append(f"{a.impressions:,} of {th.min_impressions:,} impressions")
        if missing:
            a.status = "Collecting data"
            a.reason = "Not enough data yet: " + ", ".join(missing) + "."
        else:
            ready.append(a)

    measurable = [a for a in ready if results(a) >= th.min_results and a.metric_value is not None]
    benchmark = median([a.metric_value for a in measurable]) if measurable else None

    for a in ready:
        res = results(a)
        if res < th.min_results:
            if benchmark is not None and lower_is_better and res == 0 and a.spend >= benchmark * 2:
                a.status = "Not working"
                a.reason = (f"Spent {_fmt(a.spend, currency)} with no results; similar ads get one for "
                            f"about {_fmt(benchmark, currency)}.")
            else:
                a.status = "Collecting data"
                a.reason = f"Only {res:g} result(s) so far; we label an ad after {th.min_results}."
            continue
        if benchmark is None or len(measurable) < 2:
            a.status = "Steady"
            a.reason = f"{name} is {a.metric_value}. Add more ads to compare against."
            continue
        diff = (a.metric_value - benchmark) / benchmark if benchmark else ZERO
        better = -diff if lower_is_better else diff
        shown = f"{a.metric_value}" if name == "ROAS" else _fmt(a.metric_value, currency)
        bench = f"{benchmark}" if name == "ROAS" else _fmt(benchmark, currency)
        pct = abs(diff * 100).quantize(Decimal("1"))
        if better >= th.margin:
            a.status = "Working"
            a.reason = f"{name} {shown} is {pct}% better than your typical ad ({bench})."
        elif better <= -th.margin:
            a.status = "Not working"
            a.reason = f"{name} {shown} is {pct}% worse than your typical ad ({bench})."
        else:
            a.status = "Steady"
            a.reason = f"{name} {shown} is close to your typical ad ({bench})."
    order = {"Working": 0, "Steady": 1, "Not working": 2, "Collecting data": 3}
    return sorted(ads, key=lambda a: (order[a.status], -(a.spend)))


def next_steps(ads: list[AdStats], connections_ok: bool, has_crm: bool) -> list[str]:
    steps = []
    if not connections_ok:
        steps.append("Reconnect your ad account so we can refresh your numbers.")
    losers = [a for a in ads if a.status == "Not working"]
    winners = [a for a in ads if a.status == "Working"]
    if losers:
        steps.append(f"Review {len(losers)} ad(s) marked Not working and consider pausing them.")
    if winners:
        steps.append(f"Move budget toward \"{winners[0].ad_name}\"; it has the best results.")
    if not has_crm:
        steps.append("Connect your CRM so we can rank ads by qualified leads, not just form fills.")
    if all(a.status == "Collecting data" for a in ads) and ads:
        steps.append("Keep your ads running; we need a few more days of data to judge them.")
    if not ads:
        steps.append("Launch your first campaign to start collecting results.")
    return steps[:3]


def as_dict(a: AdStats) -> dict:
    return asdict(a)
