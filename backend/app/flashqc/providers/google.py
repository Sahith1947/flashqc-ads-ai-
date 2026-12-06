"""Google Ads API adapter (official google-ads Python library).

Docs checked Dec 2026: developer tokens were sunset on 2026-09-09. Access
levels (Test / Explorer / Basic / Standard) now belong to the Google Cloud
project that owns the OAuth client, and the API ignores developer tokens.
So GOOGLE_ADS_DEVELOPER_TOKEN is optional here and only sent if set. A Test
level project gets CLOUD_PROJECT_NOT_APPROVED_FOR_PRODUCTION on real accounts.
"""
import asyncio
import os
from datetime import date
from typing import Optional
from urllib.parse import urlencode

import httpx

from app.flashqc.providers.base import Credentials, ProviderError, ProviderNotConfigured

SCOPE = "https://www.googleapis.com/auth/adwords"
API_VERSION = os.getenv("GOOGLE_ADS_API_VERSION") or None  # None = library default
LEAD_CATEGORIES = {"SUBMIT_LEAD_FORM", "IMPORTED_LEAD", "CONTACT", "BOOK_APPOINTMENT",
                   "REQUEST_QUOTE", "SIGNUP", "PHONE_CALL_LEAD", "GET_DIRECTIONS"}
# QUALIFIED_LEAD / CONVERTED_LEAD come from CRM imports; we count those via the
# CRM integration instead so a lead isn't counted twice.
PURCHASE_CATEGORIES = {"PURCHASE"}


def _digits(v: Optional[str]) -> str:
    return "".join(c for c in (v or "") if c.isdigit())


class GoogleProvider:
    name = "google"

    def __init__(self):
        self.client_id = os.getenv("GOOGLE_ADS_CLIENT_ID", "")
        self.client_secret = os.getenv("GOOGLE_ADS_CLIENT_SECRET", "")
        self.redirect_uri = os.getenv("FQ_GOOGLE_REDIRECT_URI") or os.getenv("GOOGLE_ADS_OAUTH_REDIRECT_URI", "")
        self.developer_token = os.getenv("GOOGLE_ADS_DEVELOPER_TOKEN", "")

    def _require(self):
        if not (self.client_id and self.client_secret and self.redirect_uri):
            raise ProviderNotConfigured("Google Ads isn't set up on this server yet (OAuth client or redirect URL missing).")

    def oauth_url(self, state: str) -> str:
        self._require()
        q = {"client_id": self.client_id, "redirect_uri": self.redirect_uri, "response_type": "code",
             "scope": SCOPE, "access_type": "offline", "prompt": "consent", "state": state,
             "include_granted_scopes": "true"}
        return f"https://accounts.google.com/o/oauth2/v2/auth?{urlencode(q)}"

    async def exchange_code(self, code: str) -> dict:
        self._require()
        async with httpx.AsyncClient(timeout=30) as http:
            r = await http.post("https://oauth2.googleapis.com/token", data={
                "code": code, "client_id": self.client_id, "client_secret": self.client_secret,
                "redirect_uri": self.redirect_uri, "grant_type": "authorization_code"})
        data = r.json()
        if r.status_code != 200 or not data.get("refresh_token"):
            raise ProviderError(data.get("error_description") or "Google sign-in failed. Try connecting again.")
        return data

    # ---- client -------------------------------------------------------------
    def _client(self, creds: Credentials, login_customer_id: Optional[str] = None):
        self._require()
        from google.ads.googleads.client import GoogleAdsClient
        cfg = {"client_id": self.client_id, "client_secret": self.client_secret,
               "refresh_token": creds.refresh_token, "use_proto_plus": True}
        if self.developer_token:
            cfg["developer_token"] = self.developer_token
        login = _digits(login_customer_id or creds.login_customer_id)
        if login:
            cfg["login_customer_id"] = login
        return GoogleAdsClient.load_from_dict(cfg, version=API_VERSION) if API_VERSION else GoogleAdsClient.load_from_dict(cfg)

    async def _run(self, fn):
        from google.ads.googleads.errors import GoogleAdsException
        from google.auth.exceptions import RefreshError
        try:
            return await asyncio.to_thread(fn)
        except RefreshError:
            raise ProviderError("Google access expired or was removed. Reconnect Google Ads.", reconnect=True)
        except GoogleAdsException as exc:
            errs = exc.failure.errors if exc.failure else []
            msgs = [e.message for e in errs] or [str(exc.error.code().name)]
            codes = " ".join(str(e.error_code) for e in errs)
            reconnect = "AUTHENTICATION_ERROR" in codes.upper() or "OAUTH" in codes.upper()
            if "CLOUD_PROJECT_NOT_APPROVED" in codes.upper() or "NOT_APPROVED" in codes.upper():
                msgs.insert(0, "Our Google Cloud project isn't approved for live accounts yet.")
            raise ProviderError(" ".join(msgs), reconnect=reconnect,
                                retryable="RESOURCE_EXHAUSTED" in codes.upper() or "INTERNAL" in codes.upper())

    def _search(self, client, customer_id: str, query: str):
        svc = client.get_service("GoogleAdsService")
        return [row for batch in svc.search_stream(customer_id=_digits(customer_id), query=query) for row in batch.results]

    # ---- accounts -------------------------------------------------------------
    async def list_accounts(self, creds: Credentials) -> list[dict]:
        def work():
            client = self._client(creds)
            names = client.get_service("CustomerService").list_accessible_customers().resource_names
            out, seen = [], set()
            for rn in names:
                cid = rn.split("/")[-1]
                try:
                    rows = self._search(self._client(creds, cid), cid, """
                        SELECT customer_client.id, customer_client.descriptive_name, customer_client.currency_code,
                               customer_client.time_zone, customer_client.manager, customer_client.status,
                               customer_client.level
                        FROM customer_client WHERE customer_client.level <= 1""")
                except Exception:  # noqa: BLE001 - an inaccessible root shouldn't hide the others
                    continue
                for row in rows:
                    c = row.customer_client
                    key = str(c.id)
                    if key in seen:
                        continue
                    seen.add(key)
                    enabled = c.status.name == "ENABLED"
                    can = enabled and not c.manager
                    why = None
                    if c.manager:
                        why = "Manager accounts can't run ads. Pick one of the client accounts under it."
                    elif not enabled:
                        why = "This account is not enabled in Google Ads."
                    out.append({"id": key, "name": c.descriptive_name or key, "currency": c.currency_code,
                                "timezone": c.time_zone, "can_manage": can, "why_not": why,
                                "login_customer_id": cid if key != cid else None})
            return out
        return await self._run(work)

    async def search_locations(self, creds: Credentials, query: str, country_code: Optional[str]) -> list[dict]:
        def work():
            client = self._client(creds)
            svc = client.get_service("GeoTargetConstantService")
            req = client.get_type("SuggestGeoTargetConstantsRequest")
            req.locale = "en"
            if country_code:
                req.country_code = country_code
            req.location_names.names.append(query)
            res = svc.suggest_geo_target_constants(request=req)
            out = []
            for s in res.geo_target_constant_suggestions:
                g = s.geo_target_constant
                if g.status.name != "ENABLED":
                    continue
                out.append({"id": str(g.id), "name": g.canonical_name, "type": g.target_type.lower(),
                            "country_code": g.country_code})
            return out
        return await self._run(work)

    # ---- reporting ------------------------------------------------------------
    async def fetch_insights(self, creds: Credentials, since: date, until: date) -> list[dict]:
        between = f"segments.date BETWEEN '{since.isoformat()}' AND '{until.isoformat()}'"

        def work():
            client = self._client(creds)
            cid = creds.account_id
            rows: dict = {}
            for r in self._search(client, cid, f"""
                SELECT campaign.id, campaign.name, ad_group_ad.ad.id, ad_group_ad.ad.name, ad_group.name,
                       segments.date, metrics.cost_micros, metrics.impressions, metrics.clicks
                FROM ad_group_ad WHERE {between}"""):
                key = (r.segments.date, str(r.campaign.id), str(r.ad_group_ad.ad.id))
                rows[key] = {
                    "level": "ad", "date": date.fromisoformat(r.segments.date),
                    "campaign_id": str(r.campaign.id), "campaign_name": r.campaign.name,
                    "ad_id": str(r.ad_group_ad.ad.id),
                    "ad_name": r.ad_group_ad.ad.name or f"{r.ad_group.name} - ad {r.ad_group_ad.ad.id}",
                    "country": "", "spend": r.metrics.cost_micros / 1_000_000,
                    "impressions": r.metrics.impressions, "clicks": r.metrics.clicks,
                    "leads": 0.0, "purchases": 0.0, "purchase_value": 0.0,
                }
            for r in self._search(client, cid, f"""
                SELECT campaign.id, ad_group_ad.ad.id, segments.date, segments.conversion_action_category,
                       metrics.conversions, metrics.conversions_value
                FROM ad_group_ad WHERE {between} AND metrics.conversions > 0"""):
                key = (r.segments.date, str(r.campaign.id), str(r.ad_group_ad.ad.id))
                if key not in rows:
                    continue
                cat = r.segments.conversion_action_category.name
                if cat in LEAD_CATEGORIES:
                    rows[key]["leads"] += r.metrics.conversions
                elif cat in PURCHASE_CATEGORIES:
                    rows[key]["purchases"] += r.metrics.conversions
                    rows[key]["purchase_value"] += r.metrics.conversions_value
            # Country breakdown is only available per campaign (user_location_view).
            geo_rows = self._search(client, cid, f"""
                SELECT campaign.id, campaign.name, segments.date, user_location_view.country_criterion_id,
                       metrics.cost_micros, metrics.impressions, metrics.clicks, metrics.conversions
                FROM user_location_view WHERE {between}""")
            ids = sorted({r.user_location_view.country_criterion_id for r in geo_rows if r.user_location_view.country_criterion_id})
            codes = {}
            if ids:
                for g in self._search(client, cid, "SELECT geo_target_constant.id, geo_target_constant.country_code "
                                      f"FROM geo_target_constant WHERE geo_target_constant.id IN ({','.join(map(str, ids))})"):
                    codes[g.geo_target_constant.id] = g.geo_target_constant.country_code
            geo: dict = {}
            for r in geo_rows:
                cc = codes.get(r.user_location_view.country_criterion_id, "")
                key = (r.segments.date, str(r.campaign.id), cc)
                g = geo.setdefault(key, {
                    "level": "campaign_country", "date": date.fromisoformat(r.segments.date),
                    "campaign_id": str(r.campaign.id), "campaign_name": r.campaign.name, "ad_id": "",
                    "ad_name": None, "country": cc, "spend": 0.0, "impressions": 0, "clicks": 0,
                    "leads": 0.0, "purchases": 0.0, "purchase_value": 0.0})
                g["spend"] += r.metrics.cost_micros / 1_000_000
                g["impressions"] += r.metrics.impressions
                g["clicks"] += r.metrics.clicks
                g["leads"] += r.metrics.conversions  # all primary conversions; labelled as such in Reports
            return list(rows.values()) + list(geo.values())
        return await self._run(work)

    # ---- campaign creation ----------------------------------------------------
    async def find_campaign_by_marker(self, creds: Credentials, marker: str) -> Optional[dict]:
        def work():
            rows = self._search(self._client(creds), creds.account_id,
                                f"SELECT campaign.id, campaign.status FROM campaign "
                                f"WHERE campaign.name LIKE '%{marker}%' AND campaign.status != 'REMOVED'")
            return {"campaign_id": str(rows[0].campaign.id), "status": rows[0].campaign.status.name} if rows else None
        return await self._run(work)

    async def create_paused_campaign(self, creds: Credentials, spec: dict, marker: str) -> dict:
        """Budget, campaign (PAUSED), locations, language, ad group, keywords
        and a responsive search ad in ONE atomic mutate: either all of it
        exists afterwards or none of it does."""
        existing = await self.find_campaign_by_marker(creds, marker)
        if existing:
            return existing

        def work():
            client = self._client(creds)
            cid = _digits(creds.account_id)
            svc = client.get_service("GoogleAdsService")
            path = svc  # resource-name helpers
            ops = []

            def op(kind):
                o = client.get_type("MutateOperation")
                ops.append(o)
                return getattr(o, f"{kind}_operation").create

            budget_rn = path.campaign_budget_path(cid, "-1")
            campaign_rn = path.campaign_path(cid, "-2")
            ad_group_rn = path.ad_group_path(cid, "-3")

            b = op("campaign_budget")
            b.resource_name = budget_rn
            b.name = f"{spec['name']} budget {marker}"
            b.amount_micros = int(round(float(spec["daily_budget"]) * 1_000_000))
            b.delivery_method = client.enums.BudgetDeliveryMethodEnum.STANDARD
            b.explicitly_shared = False

            c = op("campaign")
            c.resource_name = campaign_rn
            c.name = f"{spec['name']} · {marker}"
            c.status = client.enums.CampaignStatusEnum.PAUSED
            c.advertising_channel_type = client.enums.AdvertisingChannelTypeEnum.SEARCH
            c.campaign_budget = budget_rn
            if spec.get("bidding") == "maximize_conversions":
                c.maximize_conversions.target_cpa_micros = 0
            else:
                c.target_spend.target_spend_micros = 0  # "Maximize clicks"
            c.network_settings.target_google_search = True
            c.network_settings.target_search_network = False
            c.network_settings.target_content_network = False
            c.contains_eu_political_advertising = (
                client.enums.EuPoliticalAdvertisingStatusEnum.DOES_NOT_CONTAIN_EU_POLITICAL_ADVERTISING)

            for loc in spec["locations"]:
                cc = op("campaign_criterion")
                cc.campaign = campaign_rn
                cc.location.geo_target_constant = client.get_service("GeoTargetConstantService").geo_target_constant_path(loc["id"])
            for lang in spec.get("language_ids") or ["1000"]:  # 1000 = English
                cl = op("campaign_criterion")
                cl.campaign = campaign_rn
                cl.language.language_constant = client.get_service("GoogleAdsService").language_constant_path(lang)

            ag = op("ad_group")
            ag.resource_name = ad_group_rn
            ag.name = f"{spec['name']} - ad group"
            ag.campaign = campaign_rn
            ag.status = client.enums.AdGroupStatusEnum.ENABLED
            ag.type_ = client.enums.AdGroupTypeEnum.SEARCH_STANDARD

            for kw in spec["keywords"]:
                k = op("ad_group_criterion")
                k.ad_group = ad_group_rn
                k.status = client.enums.AdGroupCriterionStatusEnum.ENABLED
                k.keyword.text = kw["text"]
                k.keyword.match_type = getattr(client.enums.KeywordMatchTypeEnum, kw.get("match", "PHRASE"))

            a = op("ad_group_ad")
            a.ad_group = ad_group_rn
            a.status = client.enums.AdGroupAdStatusEnum.ENABLED  # campaign is paused, so nothing serves
            a.ad.final_urls.append(spec["landing_page"])
            for h in spec["headlines"]:
                t = client.get_type("AdTextAsset")
                t.text = h
                a.ad.responsive_search_ad.headlines.append(t)
            for d in spec["descriptions"]:
                t = client.get_type("AdTextAsset")
                t.text = d
                a.ad.responsive_search_ad.descriptions.append(t)

            res = svc.mutate(customer_id=cid, mutate_operations=ops)
            for r in res.mutate_operation_responses:
                if r.campaign_result.resource_name:
                    return {"campaign_id": r.campaign_result.resource_name.split("/")[-1], "status": "PAUSED"}
            raise ProviderError("Google accepted the request but returned no campaign.")
        return await self._run(work)

    async def get_campaign_status(self, creds: Credentials, campaign_id: str) -> dict:
        def work():
            rows = self._search(self._client(creds), creds.account_id, f"""
                SELECT campaign.status, campaign.primary_status, campaign.primary_status_reasons,
                       campaign_budget.amount_micros FROM campaign WHERE campaign.id = {int(campaign_id)}""")
            if not rows:
                return {"status": "NOT_FOUND"}
            r = rows[0]
            return {"status": r.campaign.status.name, "delivery": r.campaign.primary_status.name,
                    "issues": [x.name for x in r.campaign.primary_status_reasons],
                    "daily_budget": r.campaign_budget.amount_micros / 1_000_000}
        return await self._run(work)

    async def set_campaign_status(self, creds: Credentials, campaign_id: str, active: bool) -> dict:
        def work():
            from google.api_core import protobuf_helpers
            client = self._client(creds)
            svc = client.get_service("CampaignService")
            o = client.get_type("CampaignOperation")
            o.update.resource_name = svc.campaign_path(_digits(creds.account_id), campaign_id)
            o.update.status = client.enums.CampaignStatusEnum.ENABLED if active else client.enums.CampaignStatusEnum.PAUSED
            client.copy_from(o.update_mask, protobuf_helpers.field_mask(None, o.update._pb))
            svc.mutate_campaigns(customer_id=_digits(creds.account_id), operations=[o])
        await self._run(work)
        return await self.get_campaign_status(creds, campaign_id)

    async def set_daily_budget(self, creds: Credentials, campaign_id: str, amount: float, currency: str = "") -> dict:
        def work():
            from google.api_core import protobuf_helpers
            client = self._client(creds)
            rows = self._search(client, creds.account_id,
                                f"SELECT campaign.campaign_budget FROM campaign WHERE campaign.id = {int(campaign_id)}")
            if not rows:
                raise ProviderError("Campaign not found in Google Ads.")
            svc = client.get_service("CampaignBudgetService")
            o = client.get_type("CampaignBudgetOperation")
            o.update.resource_name = rows[0].campaign.campaign_budget
            o.update.amount_micros = int(round(amount * 1_000_000))
            client.copy_from(o.update_mask, protobuf_helpers.field_mask(None, o.update._pb))
            svc.mutate_campaign_budgets(customer_id=_digits(creds.account_id), operations=[o])
        await self._run(work)
        return await self.get_campaign_status(creds, campaign_id)
