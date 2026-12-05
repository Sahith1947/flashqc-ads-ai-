"""Lead and sales intake.

- Meta Lead Ads webhook: records each lead once (keyed on leadgen_id) and
  links it to the ad and campaign Meta reports.
- wacrm: verified webhook receiver. wacrm's public API (checked Dec 2026)
  signs outbound webhooks (X-Wacrm-Signature: t=..,v1=HMAC(secret, t.body))
  for message.received / conversation.created, but exposes no deals or
  sales and no Click-to-WhatsApp referral data. So a wacrm conversation
  becomes an unattributed lead here; qualified/sale status must be posted to
  the CRM events endpoint (e.g. from a wacrm automation "webhook" step).
- CRM events endpoint: any CRM posts lead.created / lead.qualified / sale.won
  with a per-workspace key. If it includes meta_leadgen_id the event attaches
  to the same Meta lead, so a person is never counted twice.
"""
import hashlib
import hmac
import json
import os
import secrets
import time
from datetime import datetime, timezone
from decimal import Decimal
from typing import Literal, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.token_encryption import decrypt_token, encrypt_token
from app.database import get_db
from app.flashqc.billing import service as billing
from app.flashqc import audit
from app.flashqc.access import WorkspaceContext, workspace_member
from app.flashqc.models import AdConnection, DailyInsight, Integration, Lead

router = APIRouter()


def _sha(v: str) -> str:
    return hashlib.sha256(v.encode()).hexdigest()


def _campaign_for_ad(db, ws_id, ad_id) -> Optional[str]:
    row = db.query(DailyInsight.campaign_id).filter(DailyInsight.workspace_id == ws_id, DailyInsight.ad_id == ad_id).first()
    return row[0] if row else None


def upsert_lead(db: Session, ws_id: str, dedupe_key: str, source: str, **fields) -> Lead:
    lead = db.query(Lead).filter(Lead.workspace_id == ws_id, Lead.dedupe_key == dedupe_key).with_for_update().first()
    if lead is None:
        lead = Lead(workspace_id=ws_id, dedupe_key=dedupe_key, source=source)
        db.add(lead)
        try:
            db.flush()
        except IntegrityError:  # a concurrent delivery created it first
            db.rollback()
            lead = db.query(Lead).filter(Lead.workspace_id == ws_id, Lead.dedupe_key == dedupe_key).first()
    for k, v in fields.items():
        if v is not None and getattr(lead, k) in (None, False):
            setattr(lead, k, v)
    return lead


# ---- Meta Lead Ads ---------------------------------------------------------
@router.get("/webhooks/meta", response_class=PlainTextResponse)
def meta_verify(mode: str = Query(None, alias="hub.mode"), token: str = Query(None, alias="hub.verify_token"),
                challenge: str = Query(None, alias="hub.challenge")):
    expected = os.getenv("META_WEBHOOK_VERIFY_TOKEN", "")
    if mode == "subscribe" and expected and hmac.compare_digest(token or "", expected):
        return challenge or ""
    raise HTTPException(403, "Verification failed")


@router.post("/webhooks/meta")
async def meta_leads(request: Request, x_hub_signature_256: str = Header(None), db: Session = Depends(get_db)):
    body = await request.body()
    secret = os.getenv("FACEBOOK_APP_SECRET", "")
    good = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    if not secret or not x_hub_signature_256 or not hmac.compare_digest(good, x_hub_signature_256):
        raise HTTPException(401, "Bad signature")
    payload = json.loads(body or b"{}")
    conns = db.query(AdConnection).filter(AdConnection.provider == "meta").all()
    stored = 0
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            if change.get("field") != "leadgen":
                continue
            v = change.get("value", {})
            page_id, ad_id = str(v.get("page_id", "")), v.get("ad_id")
            # Route to the workspace whose ads use this Page (or ran this ad).
            matches = [c for c in conns if page_id in (c.page_ids or [])]
            if ad_id and not matches:
                ws_ids = {w for (w,) in db.query(DailyInsight.workspace_id).filter(DailyInsight.ad_id == str(ad_id)).distinct()}
                matches = [c for c in conns if c.workspace_id in ws_ids]
            for c in matches:
                upsert_lead(db, c.workspace_id, f"meta:{v.get('leadgen_id')}", "meta_lead_ads", provider="meta",
                            ad_id=str(ad_id) if ad_id else None,
                            campaign_id=_campaign_for_ad(db, c.workspace_id, str(ad_id)) if ad_id else None)
                stored += 1
    db.commit()
    return {"stored": stored}


# ---- CRM setup (per workspace) -------------------------------------------------
class WacrmIn(BaseModel):
    signing_secret: str = Field(min_length=10)


@router.get("/workspaces/{workspace_id}/integrations")
def integrations(ctx: WorkspaceContext = Depends(workspace_member("viewer")), db: Session = Depends(get_db)):
    rows = {i.kind: i for i in db.query(Integration).filter(Integration.workspace_id == ctx.id)}
    base = os.getenv("PUBLIC_API_URL", "").rstrip("/")
    return {
        "wacrm": {"connected": "wacrm" in rows, "webhook_url": f"{base}/api/v1/fq/webhooks/wacrm/{ctx.id}",
                  "events": ["conversation.created"]},
        "crm_api": {"connected": "crm_api" in rows, "endpoint": f"{base}/api/v1/fq/crm/{ctx.id}/events"},
        "leads": db.query(Lead).filter(Lead.workspace_id == ctx.id).count(),
    }


@router.put("/workspaces/{workspace_id}/integrations/wacrm")
def set_wacrm(body: WacrmIn, ctx: WorkspaceContext = Depends(workspace_member("owner")), db: Session = Depends(get_db)):
    billing.require_feature(db, ctx.id, "crm", "CRM and WhatsApp lead tracking is a paid feature.")
    i = db.query(Integration).filter(Integration.workspace_id == ctx.id, Integration.kind == "wacrm").first()
    if i is None:
        i = Integration(workspace_id=ctx.id, kind="wacrm")
        db.add(i)
    i.encrypted_secret = encrypt_token(body.signing_secret.strip())
    audit.record(db, ctx.id, "integration.wacrm_saved", user=ctx.user)
    db.commit()
    return {"ok": True}


@router.post("/workspaces/{workspace_id}/integrations/crm-key")
def new_crm_key(ctx: WorkspaceContext = Depends(workspace_member("owner")), db: Session = Depends(get_db)):
    billing.require_feature(db, ctx.id, "crm", "CRM lead tracking is a paid feature.")
    key = "fqcrm_" + secrets.token_urlsafe(32)
    i = db.query(Integration).filter(Integration.workspace_id == ctx.id, Integration.kind == "crm_api").first()
    if i is None:
        i = Integration(workspace_id=ctx.id, kind="crm_api")
        db.add(i)
    i.key_hash = _sha(key)  # old key stops working
    audit.record(db, ctx.id, "integration.crm_key_rotated", user=ctx.user)
    db.commit()
    return {"key": key, "note": "Shown once. Store it in your CRM's secret settings."}


# ---- wacrm webhook --------------------------------------------------------------
@router.post("/webhooks/wacrm/{workspace_id}")
async def wacrm_webhook(workspace_id: str, request: Request, x_wacrm_signature: str = Header(None),
                        db: Session = Depends(get_db)):
    body = await request.body()
    i = db.query(Integration).filter(Integration.workspace_id == workspace_id, Integration.kind == "wacrm").first()
    if i is None or not x_wacrm_signature:
        raise HTTPException(401, "Not set up")
    parts = dict(p.split("=", 1) for p in x_wacrm_signature.split(",") if "=" in p)
    try:
        ts = int(parts.get("t", "0"))
    except ValueError:
        raise HTTPException(401, "Bad signature")
    expected = hmac.new(decrypt_token(i.encrypted_secret).encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
    if abs(time.time() - ts) > 300 or not hmac.compare_digest(expected, parts.get("v1", "")):
        raise HTTPException(401, "Bad signature")
    evt = json.loads(body)
    if evt.get("event") == "conversation.created":
        contact = (evt.get("data") or {}).get("contact_id")
        if contact:
            upsert_lead(db, workspace_id, f"wacrm:{contact}", "wacrm", external_contact_id=str(contact))
            db.commit()
    return {"ok": True}


# ---- Generic CRM events -----------------------------------------------------------
class CrmEvent(BaseModel):
    type: Literal["lead.created", "lead.qualified", "sale.won"]
    external_id: str = Field(min_length=1, max_length=200)
    source: str = Field(default="crm", max_length=40)
    meta_leadgen_id: Optional[str] = None
    ad_id: Optional[str] = None
    campaign_id: Optional[str] = None
    provider: Optional[Literal["meta", "google"]] = None
    value: Optional[Decimal] = Field(default=None, ge=0)
    currency: Optional[str] = Field(default=None, max_length=3)
    occurred_at: Optional[datetime] = None


@router.post("/crm/{workspace_id}/events")
def crm_event(workspace_id: str, evt: CrmEvent, authorization: str = Header(None), db: Session = Depends(get_db)):
    key = (authorization or "").removeprefix("Bearer ").strip()
    i = db.query(Integration).filter(Integration.workspace_id == workspace_id, Integration.kind == "crm_api").first()
    if not key or i is None or not i.key_hash or not hmac.compare_digest(i.key_hash, _sha(key)):
        raise HTTPException(401, "Invalid key")
    when = evt.occurred_at or datetime.now(timezone.utc)
    if evt.meta_leadgen_id:
        dedupe, provider = f"meta:{evt.meta_leadgen_id}", "meta"
    else:
        dedupe, provider = f"{evt.source}:{evt.external_id}", evt.provider
    campaign = evt.campaign_id or (_campaign_for_ad(db, workspace_id, evt.ad_id) if evt.ad_id else None)
    lead = upsert_lead(db, workspace_id, dedupe, evt.source if not evt.meta_leadgen_id else "meta_lead_ads",
                       provider=provider, ad_id=evt.ad_id, campaign_id=campaign, external_contact_id=evt.external_id)
    if evt.type in ("lead.qualified", "sale.won") and not lead.qualified:
        lead.qualified, lead.qualified_at = True, when
    if evt.type == "sale.won":
        if evt.value is None:
            raise HTTPException(400, "sale.won needs a value")
        lead.sale_value, lead.sale_currency, lead.sale_at = evt.value, evt.currency, when
    db.commit()
    return {"lead_id": lead.id, "qualified": lead.qualified}
