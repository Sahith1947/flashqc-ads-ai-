"""Meta Marketing API adapter (Graph API over httpx).

Docs checked Dec 2026: Graph/Marketing API v27.0 is current (Nov 2026).
The version is configurable with META_API_VERSION.
"""
import json
import os
from datetime import date
from decimal import Decimal
from typing import Optional
from urllib.parse import urlencode

import httpx

from app.flashqc.providers.base import Credentials, ProviderError, ProviderNotConfigured

API_VERSION = os.getenv("META_API_VERSION", "v27.0")
GRAPH = f"https://graph.facebook.com/{API_VERSION}"
SCOPES = [
    "ads_read", "ads_management", "business_management",
    "pages_show_list", "pages_read_engagement", "pages_manage_ads",
    "pages_manage_metadata", "leads_retrieval",
]
# Meta stores budgets in the currency's minor unit; these currencies have none.
_NO_MINOR_UNIT = {"CLP", "COP", "CRC", "HUF", "ISK", "IDR", "JPY", "KRW", "PYG", "TWD", "VND"}
# Aggregated action types: avoid double counting pixel + on-Facebook events.
LEAD_ACTION = "lead"
PURCHASE_ACTION = "purchase"
CTA_FOR_EVENT = {"lead": "SIGN_UP", "contact": "CONTACT_US", "quote": "GET_QUOTE", "book": "BOOK_TRAVEL"}


def to_minor(amount: float, currency: str) -> int:
    d = Decimal(str(amount))
    return int(d if currency in _NO_MINOR_UNIT else (d * 100).quantize(Decimal("1")))


def from_minor(value, currency: str) -> float:
    v = Decimal(str(value or 0))
    return float(v if currency in _NO_MINOR_UNIT else v / 100)


def _action(actions: Optional[list], kind: str) -> float:
    for a in actions or []:
        if a.get("action_type") == kind:
            return float(a.get("value") or 0)
    return 0.0


class MetaProvider:
    name = "meta"

    def __init__(self):
        self.app_id = os.getenv("FACEBOOK_APP_ID", "")
        self.app_secret = os.getenv("FACEBOOK_APP_SECRET", "")
        self.redirect_uri = os.getenv("FQ_META_REDIRECT_URI") or os.getenv("FACEBOOK_OAUTH_REDIRECT_URI", "")

    def _require(self):
        if not (self.app_id and self.app_secret and self.redirect_uri):
            raise ProviderNotConfigured("Meta isn't set up on this server yet (app ID, secret or redirect URL missing).")

    # ---- HTTP -------------------------------------------------------------
    async def _call(self, method: str, path: str, token: str, params: Optional[dict] = None) -> dict:
        params = {k: (json.dumps(v) if isinstance(v, (dict, list)) else v) for k, v in (params or {}).items()}
        params["access_token"] = token
        try:
            async with httpx.AsyncClient(timeout=45) as client:
                if method == "GET":
                    r = await client.get(f"{GRAPH}/{path.lstrip('/')}", params=params)
                else:
                    r = await client.post(f"{GRAPH}/{path.lstrip('/')}", data=params)
        except httpx.TimeoutException:
            raise ProviderError("Meta didn't answer in time.", retryable=True)
        except httpx.HTTPError as exc:
            raise ProviderError(f"Couldn't reach Meta ({type(exc).__name__}).", retryable=True)
        data = r.json() if r.content else {}
        if r.status_code >= 400 or "error" in data:
            err = data.get("error", {})
            code = err.get("code")
            msg = err.get("error_user_msg") or err.get("message") or f"Meta returned HTTP {r.status_code}"
            raise ProviderError(msg, reconnect=code in (190, 102, 10, 200) and r.status_code in (400, 401, 403),
                                retryable=code in (1, 2, 4, 17, 341, 613, 80004))
        return data

    async def _paged(self, path: str, token: str, params: dict, cap: int = 50) -> list:
        out, after = [], None
        for _ in range(cap):
            p = dict(params)
            if after:
                p["after"] = after
            data = await self._call("GET", path, token, p)
            out.extend(data.get("data", []))
            after = (data.get("paging") or {}).get("cursors", {}).get("after")
            if not (data.get("paging") or {}).get("next"):
                break
        return out

    # ---- OAuth / accounts --------------------------------------------------
    def oauth_url(self, state: str) -> str:
        self._require()
        q = {"client_id": self.app_id, "redirect_uri": self.redirect_uri, "state": state,
             "scope": ",".join(SCOPES), "response_type": "code"}
        return f"https://www.facebook.com/{API_VERSION}/dialog/oauth?{urlencode(q)}"

    async def exchange_code(self, code: str) -> dict:
        self._require()
        async with httpx.AsyncClient(timeout=30) as client:
            r = await client.get(f"{GRAPH}/oauth/access_token", params={
                "client_id": self.app_id, "client_secret": self.app_secret,
                "redirect_uri": self.redirect_uri, "code": code})
            short = r.json()
            if r.status_code != 200 or "access_token" not in short:
                raise ProviderError((short.get("error") or {}).get("message", "Meta sign-in failed."))
            # Swap for a long-lived (~60 day) user token.
            r = await client.get(f"{GRAPH}/oauth/access_token", params={
                "grant_type": "fb_exchange_token", "client_id": self.app_id,
                "client_secret": self.app_secret, "fb_exchange_token": short["access_token"]})
            long = r.json()
        return long if "access_token" in long else short

    async def list_accounts(self, creds: Credentials) -> list[dict]:
        rows = await self._paged("me/adaccounts", creds.access_token, {
            "fields": "id,name,account_status,currency,timezone_name,user_tasks", "limit": 100})
        out = []
        for a in rows:
            tasks = set(a.get("user_tasks") or [])
            can = bool(tasks & {"MANAGE", "ADVERTISE"}) and a.get("account_status") == 1
            why = None
            if a.get("account_status") != 1:
                why = "This ad account is disabled or closed in Meta."
            elif not can:
                why = "You can only view this account. Ask its admin for Advertise access."
            out.append({"id": a["id"], "name": a.get("name"), "currency": a.get("currency"),
                        "timezone": a.get("timezone_name"), "can_manage": can, "why_not": why})
        return out

    async def list_pages(self, creds: Credentials) -> list[dict]:
        pages = await self._paged("me/accounts", creds.access_token, {"fields": "id,name,tasks", "limit": 100})
        return [{"id": p["id"], "name": p.get("name")} for p in pages if "ADVERTISE" in (p.get("tasks") or []) or "MANAGE" in (p.get("tasks") or [])]

    async def _page_token(self, creds: Credentials, page_id: str) -> str:
        data = await self._call("GET", page_id, creds.access_token, {"fields": "access_token"})
        if "access_token" not in data:
            raise ProviderError("You don't manage this Facebook Page.")
        return data["access_token"]

    async def list_lead_forms(self, creds: Credentials, page_id: str) -> list[dict]:
        token = await self._page_token(creds, page_id)
        forms = await self._paged(f"{page_id}/leadgen_forms", token, {"fields": "id,name,status", "limit": 100})
        return [f for f in forms if f.get("status") == "ACTIVE"]

    async def create_lead_form(self, creds: Credentials, page_id: str, name: str, questions: list[dict],
                               privacy_url: str, thank_you_url: Optional[str] = None) -> dict:
        """Instant form on the Page. ``questions`` are Meta question objects
        (FULL_NAME, PHONE, EMAIL, ... or CUSTOM with a label and key)."""
        token = await self._page_token(creds, page_id)
        body = {"name": name[:100], "questions": questions,
                "privacy_policy": {"url": privacy_url, "link_text": "Privacy policy"},
                "locale": "en_US", "block_display_for_non_targeted_viewer": True}
        if thank_you_url:
            body["follow_up_action_url"] = thank_you_url
        data = await self._call("POST", f"{page_id}/leadgen_forms", token, body)
        return {"id": data["id"], "name": name, "status": "ACTIVE"}

    async def search_locations(self, creds: Credentials, query: str, country_code: Optional[str]) -> list[dict]:
        params = {"type": "adgeolocation", "q": query, "location_types": ["country", "region", "city"], "limit": 25}
        if country_code:
            params["country_code"] = country_code
        data = await self._call("GET", "search", creds.access_token, params)
        out = []
        for d in data.get("data", []):
            parts = [d.get("name"), d.get("region"), d.get("country_name")]
            label = ", ".join(dict.fromkeys(p for p in parts if p))
            out.append({"id": d["key"], "name": label, "type": d.get("type"), "country_code": d.get("country_code")})
        return out

    # ---- Reporting ----------------------------------------------------------
    async def fetch_insights(self, creds: Credentials, since: date, until: date) -> list[dict]:
        rows = await self._paged(f"{creds.account_id}/insights", creds.access_token, {
            "level": "ad", "time_increment": 1, "breakdowns": "country",
            "time_range": {"since": since.isoformat(), "until": until.isoformat()},
            "fields": "campaign_id,campaign_name,ad_id,ad_name,spend,impressions,clicks,actions,action_values",
            "limit": 500,
        }, cap=200)
        out = []
        for r in rows:
            out.append({
                "level": "ad", "date": date.fromisoformat(r["date_start"]),
                "campaign_id": r["campaign_id"], "campaign_name": r.get("campaign_name"),
                "ad_id": r["ad_id"], "ad_name": r.get("ad_name"), "country": r.get("country") or "",
                "spend": float(r.get("spend") or 0), "impressions": int(r.get("impressions") or 0),
                "clicks": int(r.get("clicks") or 0),
                "leads": _action(r.get("actions"), LEAD_ACTION),
                "purchases": _action(r.get("actions"), PURCHASE_ACTION),
                "purchase_value": _action(r.get("action_values"), PURCHASE_ACTION),
            })
        return out

    async def subscribe_page_leads(self, creds: Credentials, page_id: str) -> None:
        """Ask Meta to send this Page's new leads to our webhook."""
        token = await self._page_token(creds, page_id)
        await self._call("POST", f"{page_id}/subscribed_apps", token, {"subscribed_fields": "leadgen"})

    async def get_lead(self, page_token: str, leadgen_id: str) -> dict:
        return await self._call("GET", leadgen_id, page_token, {"fields": "id,ad_id,campaign_id,form_id,created_time"})

    # ---- Campaign creation -------------------------------------------------
    async def find_campaign_by_marker(self, creds: Credentials, marker: str) -> Optional[dict]:
        data = await self._call("GET", f"{creds.account_id}/campaigns", creds.access_token, {
            "fields": "id,name,status,effective_status",
            "filtering": [{"field": "name", "operator": "CONTAIN", "value": marker}], "limit": 5})
        rows = data.get("data", [])
        return {"campaign_id": rows[0]["id"], "status": rows[0].get("status")} if rows else None

    async def create_paused_campaign(self, creds: Credentials, spec: dict, marker: str) -> dict:
        """Lead ad: campaign (PAUSED) -> ad set -> creative -> ad. Each step
        first looks for what a previous, interrupted attempt already made."""
        acct, token = creds.account_id, creds.access_token
        currency = spec["currency"]
        special = spec.get("special_ad_categories") or []
        existing = await self.find_campaign_by_marker(creds, marker)
        if existing:
            campaign_id = existing["campaign_id"]
        else:
            body = {
                "name": f"{spec['name']} · {marker}", "objective": "OUTCOME_LEADS", "status": "PAUSED",
                "special_ad_categories": special,
                "daily_budget": to_minor(spec["daily_budget"], currency),
                "bid_strategy": "LOWEST_COST_WITHOUT_CAP", "buying_type": "AUCTION",
            }
            if special:  # Meta requires the countries a special-category campaign runs in
                body["special_ad_category_country"] = sorted({loc["country_code"] for loc in spec["locations"]
                                                              if loc.get("country_code")})
            campaign_id = (await self._call("POST", f"{acct}/campaigns", token, body))["id"]

        adsets = (await self._call("GET", f"{campaign_id}/adsets", token, {"fields": "id"})).get("data", [])
        if adsets:
            adset_id = adsets[0]["id"]
        else:
            geo = {"countries": [], "regions": [], "cities": []}
            for loc in spec["locations"]:
                if loc["type"] == "country":
                    geo["countries"].append(loc["country_code"])
                elif loc["type"] == "region":
                    geo["regions"].append({"key": loc["id"]})
                elif loc["type"] == "city":
                    geo["cities"].append({"key": loc["id"]})
            geo = {k: v for k, v in geo.items() if v}
            adset_id = (await self._call("POST", f"{acct}/adsets", token, {
                "name": f"{spec['name']} - audience", "campaign_id": campaign_id, "status": "ACTIVE",
                "optimization_goal": "LEAD_GENERATION", "billing_event": "IMPRESSIONS",
                "destination_type": "ON_AD", "promoted_object": {"page_id": spec["page_id"]},
                "targeting": {"geo_locations": geo,
                              # special categories must target all adults
                              "age_min": 18 if special else spec.get("age_min", 18),
                              "targeting_automation": {"advantage_audience": 1}},
            }))["id"]

        ads = (await self._call("GET", f"{adset_id}/ads", token, {"fields": "id"})).get("data", [])
        if not ads:
            link_data = {
                "message": spec["primary_text"], "name": spec["headline"], "description": spec.get("description", ""),
                "link": spec.get("website_url") or "https://fb.me/",
                "call_to_action": {"type": CTA_FOR_EVENT.get(spec.get("conversion_event"), "SIGN_UP"),
                                   "value": {"lead_gen_form_id": spec["lead_form_id"]}},
            }
            if spec.get("image_hash"):
                link_data["image_hash"] = spec["image_hash"]
            elif spec.get("image_url"):
                link_data["picture"] = spec["image_url"]
            creative_id = (await self._call("POST", f"{acct}/adcreatives", token, {
                "name": f"{spec['name']} creative",
                "object_story_spec": {"page_id": spec["page_id"], "link_data": link_data},
            }))["id"]
            # The ad is ACTIVE inside a PAUSED campaign: nothing delivers until
            # the campaign itself is activated through the separate approval step.
            await self._call("POST", f"{acct}/ads", token, {
                "name": f"{spec['name']} - ad 1", "adset_id": adset_id,
                "creative": {"creative_id": creative_id}, "status": "ACTIVE"})
        return {"campaign_id": campaign_id, "status": "PAUSED"}

    async def get_campaign_status(self, creds: Credentials, campaign_id: str) -> dict:
        d = await self._call("GET", campaign_id, creds.access_token, {
            "fields": "status,effective_status,daily_budget,issues_info"})
        issues = [i.get("error_message") for i in d.get("issues_info") or [] if i.get("error_message")]
        return {"status": d.get("status"), "delivery": d.get("effective_status"), "issues": issues}

    async def set_campaign_status(self, creds: Credentials, campaign_id: str, active: bool) -> dict:
        await self._call("POST", campaign_id, creds.access_token, {"status": "ACTIVE" if active else "PAUSED"})
        return await self.get_campaign_status(creds, campaign_id)

    async def set_daily_budget(self, creds: Credentials, campaign_id: str, amount: float, currency: str = "USD") -> dict:
        await self._call("POST", campaign_id, creds.access_token, {"daily_budget": to_minor(amount, currency)})
        return await self.get_campaign_status(creds, campaign_id)
