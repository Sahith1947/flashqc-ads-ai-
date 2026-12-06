"""Plans and what each one allows. One place, so the pricing page, the
checks in the API and the admin numbers always agree.

Pricing logic (see docs/FLASHQC.md, "Plans"):
- Free lets a beginner launch a real first Meta ad, so they see value before
  paying. The natural upgrade moments are: a second ad, Google Search, adding
  a teammate, CRM leads, or running out of AI drafts.
- Growth is the plan most businesses should be on; Pro is for teams and
  multi-location businesses that want automation.
"""
from dataclasses import asdict, dataclass

UNLIMITED = 10**6


@dataclass(frozen=True)
class Plan:
    id: str
    name: str
    tagline: str
    monthly_usd: int
    yearly_usd: int  # billed once a year
    seats: int  # people in the workspace, owner included
    live_campaigns: int  # campaigns created in the ad account and not deleted
    ai_requests: int  # per calendar month: site reads, copy drafts, summaries
    history_days: int
    providers: tuple
    features: frozenset  # csv, crm, alerts, auto_pause, priority_support
    trial_days: int = 0
    highlights: tuple = ()


PLANS = {
    "free": Plan("free", "Free", "Launch your first ad", 0, 0, seats=2, live_campaigns=1, ai_requests=25,
                 history_days=30, providers=("meta",), features=frozenset(),
                 highlights=("Facebook and Instagram lead ads", "1 live campaign", "Website reading and ad suggestions",
                             "25 AI drafts a month", "Insights and comparison with similar businesses",
                             "30 days of results", "2 team members")),
    "growth": Plan("growth", "Growth", "For businesses advertising every month", 29, 290, seats=5, live_campaigns=10,
                   ai_requests=300, history_days=400, providers=("meta", "google"),
                   features=frozenset({"csv", "crm", "alerts"}), trial_days=14,
                   highlights=("Everything in Free", "Google Search ads too", "10 live campaigns", "300 AI drafts a month",
                               "Budget alerts and weekly recommendations", "CRM and WhatsApp lead tracking",
                               "13 months of results and CSV export", "5 team members", "14-day free trial")),
    "pro": Plan("pro", "Pro", "For teams and multi-location businesses", 79, 790, seats=25, live_campaigns=UNLIMITED,
                ai_requests=1500, history_days=400, providers=("meta", "google"),
                features=frozenset({"csv", "crm", "alerts", "auto_pause", "priority_support"}),
                highlights=("Everything in Growth", "Unlimited live campaigns", "1,500 AI drafts a month",
                            "Automatic pausing of ads that waste money (your rules)", "25 team members",
                            "Priority support")),
}
ORDER = ["free", "growth", "pro"]
FEATURE_PLAN = {"csv": "growth", "crm": "growth", "alerts": "growth", "auto_pause": "pro", "google": "growth"}


def get(plan_id: str | None) -> Plan:
    return PLANS.get(plan_id or "free", PLANS["free"])


def monthly_value(plan_id: str, interval: str) -> float:
    """Recurring revenue per month at list price (yearly spread over 12)."""
    p = get(plan_id)
    return round(p.yearly_usd / 12, 2) if interval == "year" else float(p.monthly_usd)


def public(p: Plan) -> dict:
    d = asdict(p)
    d["features"] = sorted(p.features)
    d["providers"] = list(p.providers)
    d["live_campaigns"] = None if p.live_campaigns >= UNLIMITED else p.live_campaigns
    return d
