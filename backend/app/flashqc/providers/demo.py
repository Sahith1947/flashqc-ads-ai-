"""Simulated provider for demo workspaces and previews. Everything it returns
is fake and the UI labels it "Demo data". It never calls a real API."""
import hashlib
import random
from datetime import date, timedelta
from typing import Optional

from app.flashqc.providers.base import Credentials, ProviderError

_CAMPAIGNS = {
    "meta": [
        ("d-m-c1", "Free consultation - Jakarta", [("d-m-a1", "Video: client story"), ("d-m-a2", "Image: before & after"), ("d-m-a3", "Carousel: 3 services")]),
        ("d-m-c2", "Spring promo - Singapore", [("d-m-a4", "Image: 20% off"), ("d-m-a5", "Video: product demo")]),
    ],
    "google": [
        ("d-g-c1", "Search - brand terms", [("d-g-a1", "RSA: Book a free call")]),
        ("d-g-c2", "Search - services near me", [("d-g-a2", "RSA: Same-week appointments"), ("d-g-a3", "RSA: Trusted since 2012")]),
    ],
}
# per-ad performance profile: (cpc, conv rate, purchase rate, avg order)
_PROFILE = {
    "d-m-a1": (0.55, 0.09, 0.00, 0), "d-m-a2": (0.70, 0.035, 0.00, 0), "d-m-a3": (0.60, 0.06, 0.0, 0),
    "d-m-a4": (0.80, 0.05, 0.02, 85), "d-m-a5": (0.20, 0.10, 0.0, 0),
    "d-g-a1": (1.10, 0.12, 0.03, 120), "d-g-a2": (1.60, 0.05, 0.01, 120), "d-g-a3": (1.40, 0.0, 0.0, 0),
}
_DAILY_CLICKS = {"d-m-a5": 3, "d-g-a3": 45}
_COUNTRIES = {"meta": ["ID", "SG", "MY"], "google": ["ID", "SG"]}

_created: dict[str, dict] = {}
_forms: dict[str, dict] = {}


class DemoProvider:
    def __init__(self, name: str):
        self.name = name

    def oauth_url(self, state: str) -> str:
        return f"/demo/oauth?provider={self.name}&state={state}"

    async def exchange_code(self, code: str) -> dict:
        return {"access_token": "demo-token", "refresh_token": "demo-refresh"}

    async def list_accounts(self, creds: Credentials) -> list[dict]:
        if self.name == "meta":
            return [
                {"id": "act_100000001", "name": "Demo Clinic (Meta)", "currency": "USD", "timezone": "Asia/Jakarta", "can_manage": True},
                {"id": "act_100000002", "name": "Read-only partner account", "currency": "USD", "timezone": "Asia/Jakarta", "can_manage": False,
                 "why_not": "You can only view this account. Ask its admin for Advertise access."},
            ]
        return [
            {"id": "1234567890", "name": "Demo Clinic (Google)", "currency": "USD", "timezone": "Asia/Jakarta", "can_manage": True},
            {"id": "9998887776", "name": "Agency manager account", "currency": "USD", "timezone": "Asia/Jakarta", "can_manage": False,
             "why_not": "Manager accounts can't run ads. Pick one of the client accounts under it."},
        ]

    async def fetch_insights(self, creds: Credentials, since: date, until: date) -> list[dict]:
        # Other demo accounts perform a little differently from the two
        # original ones, so category benchmarks have a spread to show.
        k = 1.0 if creds.account_id in ("act_100000001", "1234567890") else \
            0.7 + int(hashlib.sha256(creds.account_id.encode()).hexdigest()[:4], 16) / 0xFFFF * 0.8
        rows = []
        d = since
        while d <= until:
            for cid, cname, ads in _CAMPAIGNS[self.name]:
                for ad_id, ad_name in ads:
                    cpc, cr, pr, aov = _PROFILE[ad_id]
                    cpc, cr = cpc * k, cr / k ** 0.5
                    for country in _COUNTRIES[self.name]:
                        seed = int(hashlib.sha256(f"{ad_id}{d}{country}".encode()).hexdigest()[:8], 16)
                        rnd = random.Random(seed)
                        clicks = max(0, int(_DAILY_CLICKS.get(ad_id, 22) * rnd.uniform(0.6, 1.4) / len(_COUNTRIES[self.name])))
                        spend = round(clicks * cpc * rnd.uniform(0.85, 1.15), 2)
                        leads = sum(1 for _ in range(clicks) if rnd.random() < cr)
                        purchases = sum(1 for _ in range(clicks) if rnd.random() < pr)
                        rows.append({
                            "level": "ad", "date": d, "campaign_id": cid, "campaign_name": cname,
                            "ad_id": ad_id, "ad_name": ad_name, "country": country,
                            "spend": spend, "impressions": int(clicks * rnd.randint(40, 70) * k ** 0.5), "clicks": clicks,
                            "leads": leads, "purchases": purchases, "purchase_value": purchases * aov,
                        })
            d += timedelta(days=1)
        return rows

    async def search_locations(self, creds: Credentials, query: str, country_code: Optional[str]) -> list[dict]:
        catalog = [
            ("ID", "Indonesia", "country"), ("SG", "Singapore", "country"), ("MY", "Malaysia", "country"),
            ("AU", "Australia", "country"), ("US", "United States", "country"), ("GB", "United Kingdom", "country"),
            ("ID-JK", "Jakarta, Indonesia", "region"), ("ID-BA", "Bali, Indonesia", "region"),
        ]
        q = query.lower()
        return [{"id": k, "name": n, "type": t, "country_code": k[:2]} for k, n, t in catalog if q in n.lower()]

    async def find_campaign_by_marker(self, creds: Credentials, marker: str) -> Optional[dict]:
        return _created.get(marker)

    async def create_paused_campaign(self, creds: Credentials, spec: dict, marker: str) -> dict:
        if spec.get("simulate_timeout") and marker not in _created:
            _created[marker] = {"campaign_id": f"demo-{marker[3:]}", "status": "PAUSED"}
            raise ProviderError("The request timed out.", retryable=True)
        _created.setdefault(marker, {"campaign_id": f"demo-{marker[3:]}", "status": "PAUSED"})
        return _created[marker]

    async def get_campaign_status(self, creds: Credentials, campaign_id: str) -> dict:
        for v in _created.values():
            if v["campaign_id"] == campaign_id:
                return {"status": v["status"], "delivery": "Demo - no real delivery"}
        return {"status": "UNKNOWN"}

    async def set_campaign_status(self, creds: Credentials, campaign_id: str, active: bool) -> dict:
        for v in _created.values():
            if v["campaign_id"] == campaign_id:
                v["status"] = "ACTIVE" if active else "PAUSED"
                return dict(v)
        return {"campaign_id": campaign_id, "status": "ACTIVE" if active else "PAUSED"}

    async def set_daily_budget(self, creds: Credentials, campaign_id: str, amount: float, currency: str = "") -> dict:
        return {"campaign_id": campaign_id, "daily_budget": amount}

    async def list_pages(self, creds: Credentials) -> list[dict]:
        return [{"id": "demo-page-1", "name": "Demo Clinic"}]

    async def list_lead_forms(self, creds: Credentials, page_id: str) -> list[dict]:
        made = [{"id": fid, "name": f["name"], "status": "ACTIVE"} for fid, f in _forms.items() if f["page_id"] == page_id]
        return [{"id": "demo-form-1", "name": "Free consultation form", "status": "ACTIVE"}, *made]

    async def create_lead_form(self, creds: Credentials, page_id: str, name: str, questions: list[dict],
                               privacy_url: str, thank_you_url: str | None = None) -> dict:
        fid = f"demo-form-{len(_forms) + 2}"
        _forms[fid] = {"page_id": page_id, "name": name, "questions": questions, "privacy_url": privacy_url}
        return {"id": fid, "name": name, "status": "ACTIVE"}
