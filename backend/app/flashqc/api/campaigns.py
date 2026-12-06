"""Campaign builder: Meta lead ads and Google Search.

Lifecycle: draft -> (publish) -> paused -> (owner activates) -> active.
Publishing always creates the campaign PAUSED. Activation is a separate,
owner-only action, and on real (non-demo) accounts it is also blocked unless
the server operator set FLASHQC_ALLOW_ACTIVATION=1.
"""
import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, HttpUrl, field_validator
from sqlalchemy.orm import Session

from app.database import get_db
from app.flashqc.billing import service as billing
from app.flashqc import audit
from app.flashqc.access import WorkspaceContext, workspace_member
from app.flashqc.models import AdConnection, ApprovalRequest, CampaignDraft
from app.flashqc.providers import ProviderError, campaign_marker
from app.flashqc.service import creds_for, provider_for

router = APIRouter()


class Location(BaseModel):
    id: str
    name: str
    type: str
    country_code: Optional[str] = None


class Keyword(BaseModel):
    text: str = Field(min_length=1, max_length=80)
    match: Literal["BROAD", "PHRASE", "EXACT"] = "PHRASE"


class DraftIn(BaseModel):
    provider: Literal["meta", "google"]
    name: str = Field(min_length=3, max_length=120)
    goal: Literal["leads", "sales"] = "leads"
    offer: str = Field(min_length=3, max_length=300)
    conversion_event: str = "lead"
    daily_budget: float = Field(gt=0, le=100000)
    locations: List[Location] = Field(min_length=1, max_length=50)
    age_min: int = Field(default=18, ge=18, le=65)
    # Meta lead ads
    page_id: Optional[str] = None
    lead_form_id: Optional[str] = None
    primary_text: Optional[str] = Field(default=None, max_length=2000)
    headline: Optional[str] = Field(default=None, max_length=40)
    description: Optional[str] = Field(default=None, max_length=60)
    image_url: Optional[HttpUrl] = None
    special_ad_categories: List[str] = []
    # Google Search
    keywords: List[Keyword] = []
    headlines: List[str] = []
    descriptions: List[str] = []
    landing_page: Optional[HttpUrl] = None
    language_ids: List[str] = ["1000"]

    @field_validator("headlines")
    @classmethod
    def _h(cls, v):
        for h in v:
            if len(h) > 30:
                raise ValueError(f'Headline "{h}" is over 30 characters')
        return v

    @field_validator("descriptions")
    @classmethod
    def _d(cls, v):
        for d in v:
            if len(d) > 90:
                raise ValueError(f'Description "{d[:20]}..." is over 90 characters')
        return v


def problems(d: DraftIn) -> List[str]:
    """What's still missing before this draft can be published."""
    out = []
    if d.provider == "meta":
        for f, label in (("page_id", "Facebook Page"), ("lead_form_id", "lead form"), ("primary_text", "primary text"),
                         ("headline", "headline"), ("image_url", "image")):
            if not getattr(d, f):
                out.append(f"Add a {label}.")
        if d.goal != "leads":
            out.append("Meta campaigns here are lead ads; choose the Leads goal.")
    else:
        if len(d.keywords) < 3:
            out.append("Add at least 3 keywords.")
        if not 3 <= len(d.headlines) <= 15:
            out.append("Use 3 to 15 headlines.")
        if not 2 <= len(d.descriptions) <= 4:
            out.append("Use 2 to 4 descriptions.")
        if not d.landing_page:
            out.append("Add a landing page.")
    return out


def _draft(db, ws_id, draft_id) -> CampaignDraft:
    d = db.query(CampaignDraft).filter(CampaignDraft.id == draft_id, CampaignDraft.workspace_id == ws_id).first()
    if not d:
        raise HTTPException(404, "Campaign not found")
    return d


def _conn(db, ws_id, provider) -> AdConnection:
    c = db.query(AdConnection).filter(AdConnection.workspace_id == ws_id, AdConnection.provider == provider).first()
    if not c or c.status != "connected":
        raise HTTPException(400, f"Connect a {'Meta' if provider == 'meta' else 'Google Ads'} account first.")
    return c


def _out(d: CampaignDraft) -> dict:
    return {"id": d.id, "provider": d.provider, "status": d.status, "name": d.spec.get("name"),
            "spec": d.spec, "provider_campaign_id": d.provider_campaign_id, "provider_status": d.provider_status,
            "provider_error": d.provider_error, "created_at": d.created_at, "published_at": d.published_at,
            "activated_at": d.activated_at, "problems": problems(DraftIn(**d.spec))}


@router.get("/workspaces/{workspace_id}/campaigns")
def list_campaigns(ctx: WorkspaceContext = Depends(workspace_member("viewer")), db: Session = Depends(get_db)):
    rows = db.query(CampaignDraft).filter(CampaignDraft.workspace_id == ctx.id).order_by(CampaignDraft.created_at.desc()).all()
    return [_out(d) for d in rows]


@router.get("/workspaces/{workspace_id}/meta/pages")
async def pages(ctx: WorkspaceContext = Depends(workspace_member("editor")), db: Session = Depends(get_db)):
    c = _conn(db, ctx.id, "meta")
    try:
        return await provider_for(c).list_pages(creds_for(c))
    except ProviderError as exc:
        raise HTTPException(502, exc.message)


@router.get("/workspaces/{workspace_id}/meta/pages/{page_id}/forms")
async def forms(page_id: str, ctx: WorkspaceContext = Depends(workspace_member("editor")), db: Session = Depends(get_db)):
    c = _conn(db, ctx.id, "meta")
    if not re.fullmatch(r"[\w-]+", page_id):
        raise HTTPException(400, "Bad page id")
    try:
        return await provider_for(c).list_lead_forms(creds_for(c), page_id)
    except ProviderError as exc:
        raise HTTPException(502, exc.message)


class FormIn(BaseModel):
    name: str = Field(min_length=3, max_length=100)
    questions: List[str] = Field(min_length=1, max_length=8)
    privacy_url: HttpUrl
    thank_you_url: Optional[HttpUrl] = None


STANDARD_QUESTIONS = {"full name": "FULL_NAME", "name": "FULL_NAME", "phone number": "PHONE", "phone": "PHONE",
                      "email": "EMAIL", "work email": "WORK_EMAIL", "company name": "COMPANY_NAME",
                      "city": "CITY", "job title": "JOB_TITLE"}


def meta_questions(labels: List[str]) -> list[dict]:
    out, seen = [], set()
    for i, label in enumerate(labels):
        label = " ".join(label.split())[:80]
        std = STANDARD_QUESTIONS.get(label.lower())
        q = {"type": std} if std else {"type": "CUSTOM", "label": label, "key": f"q{i + 1}"}
        if q["type"] != "CUSTOM" and q["type"] in seen:
            continue
        seen.add(q["type"])
        out.append(q)
    return out


@router.post("/workspaces/{workspace_id}/meta/pages/{page_id}/forms", status_code=201)
async def create_form(page_id: str, body: FormIn, ctx: WorkspaceContext = Depends(workspace_member("editor")),
                      db: Session = Depends(get_db)):
    """Create an instant (lead) form on the client's Page. Forms don't spend
    money; they're only used once an ad points at them."""
    c = _conn(db, ctx.id, "meta")
    if not re.fullmatch(r"[\w-]+", page_id):
        raise HTTPException(400, "Bad page id")
    try:
        form = await provider_for(c).create_lead_form(creds_for(c), page_id, body.name, meta_questions(body.questions),
                                                      str(body.privacy_url), str(body.thank_you_url) if body.thank_you_url else None)
    except ProviderError as exc:
        raise HTTPException(502, exc.message)
    audit.record(db, ctx.id, "meta.lead_form.create", user=ctx.user, provider="meta", target_type="lead_form",
                 target_id=form["id"], detail={"page_id": page_id, "questions": body.questions})
    db.commit()
    return form


@router.get("/workspaces/{workspace_id}/locations")
async def locations(provider: Literal["meta", "google"], q: str, country: Optional[str] = None,
                    ctx: WorkspaceContext = Depends(workspace_member("editor")), db: Session = Depends(get_db)):
    """Targetable places straight from the provider, domestic or abroad."""
    if len(q.strip()) < 2:
        return []
    c = _conn(db, ctx.id, provider)
    try:
        return await provider_for(c).search_locations(creds_for(c), q.strip(), country)
    except ProviderError as exc:
        raise HTTPException(502, exc.message)


class CopyIn(BaseModel):
    provider: Literal["meta", "google"]
    business: str = Field(min_length=2, max_length=200)
    offer: str = Field(min_length=3, max_length=300)
    market: str = Field(default="", max_length=120)


def _template_copy(b: CopyIn) -> dict:
    offer = b.offer.strip().rstrip(".")
    place = f" in {b.market}" if b.market else ""
    if b.provider == "meta":
        return {"primary_text": f"{offer}. {b.business}{place} - tell us what you need and we'll get back to you within a day.",
                "headline": offer[:40], "description": "Takes under a minute"[:60]}
    heads = [offer, b.business, f"{b.business}{place}", "Get a quick reply", "Book in minutes", "Talk to a real person"]
    return {"headlines": [h[:30] for h in dict.fromkeys(heads)][:6],
            "descriptions": [f"{offer}. Fast, friendly service{place}."[:90], f"Contact {b.business} today.  We reply within a day."[:90]],
            "keywords": []}


@router.post("/workspaces/{workspace_id}/campaigns/copy")
def generate_copy(body: CopyIn, ctx: WorkspaceContext = Depends(workspace_member("editor")), db: Session = Depends(get_db)):
    """Draft copy. Everything returned is editable; nothing is published."""
    key = os.getenv("GEMINI_API_KEY")
    if not key or ctx.workspace.is_demo or not billing.ai_allowed(db, ctx.workspace):
        db.commit()
        return {**_template_copy(body), "source": "template"}
    db.commit()
    try:
        import json
        import google.generativeai as genai
        genai.configure(api_key=key)
        if body.provider == "meta":
            shape = '{"primary_text": "<=300 chars", "headline": "<=40 chars", "description": "<=60 chars"}'
        else:
            shape = '{"headlines": ["6 items, each <=30 chars"], "descriptions": ["2 items, each <=90 chars"], "keywords": ["8 search keywords"]}'
        prompt = (f"Write plain, honest ad copy for {body.business}. Offer: {body.offer}. Market: {body.market or 'local'}. "
                  "No hype words, no made-up claims, no emoji. Return only JSON shaped like " + shape)
        text = genai.GenerativeModel(os.getenv("GEMINI_MODEL", "gemini-2.5-flash")).generate_content(prompt).text
        data = json.loads(text[text.index("{"): text.rindex("}") + 1])
        if body.provider == "google":
            data["headlines"] = [h[:30] for h in data.get("headlines", [])][:15]
            data["descriptions"] = [d[:90] for d in data.get("descriptions", [])][:4]
        return {**data, "source": "ai"}
    except Exception:  # noqa: BLE001
        return {**_template_copy(body), "source": "template"}


def _spec(body: DraftIn, conn: AdConnection) -> dict:
    spec = body.model_dump(mode="json")
    spec["currency"] = conn.currency
    return spec


@router.post("/workspaces/{workspace_id}/campaigns", status_code=201)
def create_draft(body: DraftIn, ctx: WorkspaceContext = Depends(workspace_member("editor")), db: Session = Depends(get_db)):
    conn = _conn(db, ctx.id, body.provider)
    d = CampaignDraft(workspace_id=ctx.id, provider=body.provider, created_by_user_id=ctx.user.id,
                      status="draft", spec=_spec(body, conn), idempotency_key=secrets.token_hex(16))
    db.add(d)
    db.commit()
    return _out(d)


@router.put("/workspaces/{workspace_id}/campaigns/{draft_id}")
def update_draft(draft_id: str, body: DraftIn, ctx: WorkspaceContext = Depends(workspace_member("editor")),
                 db: Session = Depends(get_db)):
    d = _draft(db, ctx.id, draft_id)
    if d.status not in ("draft", "publish_failed") or d.provider_campaign_id:
        raise HTTPException(409, "This campaign is already in the ad account. Make changes there or start a new draft.")
    if body.provider != d.provider:
        raise HTTPException(400, "Can't switch platforms on a draft.")
    d.spec = _spec(body, _conn(db, ctx.id, d.provider))
    db.commit()
    return _out(d)


@router.get("/workspaces/{workspace_id}/campaigns/{draft_id}/preview")
def preview(draft_id: str, ctx: WorkspaceContext = Depends(workspace_member("viewer")), db: Session = Depends(get_db)):
    d = _draft(db, ctx.id, draft_id)
    conn = _conn(db, ctx.id, d.provider)
    s = d.spec
    return {
        "account": {"id": conn.external_account_id, "name": conn.account_name, "currency": conn.currency,
                    "timezone": conn.timezone, "platform": "Meta" if d.provider == "meta" else "Google Ads"},
        "campaign_name": f"{s['name']} · {campaign_marker(d.idempotency_key)}",
        "type": "Lead ad (instant form)" if d.provider == "meta" else "Search",
        "daily_budget": s["daily_budget"], "currency": conn.currency,
        "targeting": {"locations": [l["name"] for l in s["locations"]],
                      "age": f"{s.get('age_min', 18)}+" if d.provider == "meta" else None,
                      "keywords": [f"{k['text']} ({k['match'].lower()})" for k in s.get("keywords", [])] or None},
        "creative": ({"page_id": s.get("page_id"), "lead_form_id": s.get("lead_form_id"), "primary_text": s.get("primary_text"),
                      "headline": s.get("headline"), "description": s.get("description"), "image_url": s.get("image_url")}
                     if d.provider == "meta" else
                     {"headlines": s.get("headlines"), "descriptions": s.get("descriptions"), "landing_page": s.get("landing_page")}),
        "starts_as": "Paused. Nothing is spent until an owner activates it.",
        "problems": problems(DraftIn(**s)),
    }


@router.post("/workspaces/{workspace_id}/campaigns/{draft_id}/publish")
async def publish(draft_id: str, ctx: WorkspaceContext = Depends(workspace_member("editor")), db: Session = Depends(get_db)):
    d = _draft(db, ctx.id, draft_id)
    issues = problems(DraftIn(**d.spec))
    if issues:
        raise HTTPException(400, " ".join(issues))
    if d.provider_campaign_id:
        return _out(d)  # already created; publishing again is a no-op
    billing.require_campaign_slot(db, ctx.id)
    now = datetime.now(timezone.utc)
    stale = d.status == "publishing" and d.updated_at and d.updated_at < now - timedelta(minutes=3)
    # Claim the draft atomically so two clicks can't publish twice.
    claimed = (db.query(CampaignDraft)
               .filter(CampaignDraft.id == d.id,
                       CampaignDraft.status.in_(["draft", "publish_failed"]) if not stale else CampaignDraft.status == "publishing")
               .update({"status": "publishing", "updated_at": now}, synchronize_session=False))
    db.commit()
    if not claimed:
        raise HTTPException(409, "This campaign is already being published.")
    db.refresh(d)
    conn = _conn(db, ctx.id, d.provider)
    marker = campaign_marker(d.idempotency_key)
    prov, creds = provider_for(conn), creds_for(conn)
    try:
        # Retry-safe: if an earlier attempt timed out after the provider
        # created the campaign, find it instead of creating a second one.
        found = await prov.find_campaign_by_marker(creds, marker)
        result = found if (found and d.provider == "google") else await prov.create_paused_campaign(creds, d.spec, marker)
        d.provider_campaign_id = result["campaign_id"]
        d.status, d.provider_error, d.published_at = "paused", None, now
        st = await prov.get_campaign_status(creds, d.provider_campaign_id)
        d.provider_status = st.get("status")
        if d.provider == "meta" and d.spec.get("page_id"):
            page = d.spec["page_id"]
            if page not in (conn.page_ids or []):
                conn.page_ids = [*(conn.page_ids or []), page]
            if hasattr(prov, "subscribe_page_leads"):
                try:
                    await prov.subscribe_page_leads(creds, page)
                except ProviderError as exc:  # leads still arrive in Meta; we just won't see them live
                    d.provider_error = f"Campaign created. Lead sync for this Page isn't on yet: {exc.message}"
        audit.record(db, ctx.id, "campaign.published_paused", user=ctx.user, provider=d.provider,
                     target_type="campaign", target_id=d.provider_campaign_id,
                     detail={"draft": d.id, "daily_budget": d.spec["daily_budget"], "recovered": bool(found)})
    except ProviderError as exc:
        d.status, d.provider_error = "publish_failed", exc.message
        audit.record(db, ctx.id, "campaign.publish_failed", user=ctx.user, provider=d.provider,
                     target_type="draft", target_id=d.id, detail={"error": exc.message, "retryable": exc.retryable})
    db.commit()
    return _out(d)


class ActivateIn(BaseModel):
    confirm_name: str  # the owner types the campaign name
    acknowledge_spend: bool


@router.post("/workspaces/{workspace_id}/campaigns/{draft_id}/activate")
async def activate(draft_id: str, body: ActivateIn, ctx: WorkspaceContext = Depends(workspace_member("owner")),
                   db: Session = Depends(get_db)):
    d = _draft(db, ctx.id, draft_id)
    if not d.provider_campaign_id:
        raise HTTPException(400, "Publish the campaign (paused) first.")
    if not body.acknowledge_spend or body.confirm_name.strip() != d.spec["name"].strip():
        raise HTTPException(400, "Type the campaign name exactly and confirm that it will spend money.")
    conn = _conn(db, ctx.id, d.provider)
    if not conn.is_demo and os.getenv("FLASHQC_ALLOW_ACTIVATION", "0") != "1":
        raise HTTPException(403, "Activation on live ad accounts is switched off on this server. "
                                 "The agency must enable it before campaigns can spend.")
    try:
        st = await provider_for(conn).set_campaign_status(creds_for(conn), d.provider_campaign_id, True)
    except ProviderError as exc:
        d.provider_error = exc.message
        audit.record(db, ctx.id, "campaign.activate_failed", user=ctx.user, provider=d.provider,
                     target_type="campaign", target_id=d.provider_campaign_id, detail={"error": exc.message})
        db.commit()
        raise HTTPException(502, exc.message)
    d.status, d.provider_status, d.provider_error = "active", st.get("status"), None
    d.activated_at, d.activated_by_user_id = datetime.now(timezone.utc), ctx.user.id
    audit.record(db, ctx.id, "campaign.activated", user=ctx.user, provider=d.provider, target_type="campaign",
                 target_id=d.provider_campaign_id, detail={"daily_budget": d.spec["daily_budget"]})
    db.commit()
    return _out(d)


@router.post("/workspaces/{workspace_id}/campaigns/{draft_id}/pause")
async def pause(draft_id: str, ctx: WorkspaceContext = Depends(workspace_member("editor")), db: Session = Depends(get_db)):
    d = _draft(db, ctx.id, draft_id)
    if not d.provider_campaign_id:
        raise HTTPException(400, "This campaign isn't in the ad account yet.")
    conn = _conn(db, ctx.id, d.provider)
    try:
        st = await provider_for(conn).set_campaign_status(creds_for(conn), d.provider_campaign_id, False)
    except ProviderError as exc:
        raise HTTPException(502, exc.message)
    d.status, d.provider_status = "paused", st.get("status")
    audit.record(db, ctx.id, "campaign.paused", user=ctx.user, provider=d.provider, target_type="campaign",
                 target_id=d.provider_campaign_id)
    db.commit()
    return _out(d)


@router.post("/workspaces/{workspace_id}/campaigns/{draft_id}/refresh")
async def refresh(draft_id: str, ctx: WorkspaceContext = Depends(workspace_member("viewer")), db: Session = Depends(get_db)):
    """Show what the provider says right now, including delivery issues."""
    d = _draft(db, ctx.id, draft_id)
    if not d.provider_campaign_id:
        return {**_out(d), "live": None}
    conn = _conn(db, ctx.id, d.provider)
    try:
        st = await provider_for(conn).get_campaign_status(creds_for(conn), d.provider_campaign_id)
    except ProviderError as exc:
        return {**_out(d), "live": {"error": exc.message}}
    d.provider_status = st.get("status")
    db.commit()
    return {**_out(d), "live": st}


class BudgetIn(BaseModel):
    daily_budget: float = Field(gt=0, le=100000)


@router.post("/workspaces/{workspace_id}/campaigns/{draft_id}/budget")
async def change_budget(draft_id: str, body: BudgetIn, ctx: WorkspaceContext = Depends(workspace_member("editor")),
                        db: Session = Depends(get_db)):
    """Lowering a budget applies now. Raising it creates an approval request
    that a workspace owner must approve."""
    d = _draft(db, ctx.id, draft_id)
    if not d.provider_campaign_id:
        raise HTTPException(400, "Edit the draft instead; it isn't published yet.")
    current = float(d.spec["daily_budget"])
    if body.daily_budget > current:
        req = ApprovalRequest(workspace_id=ctx.id, kind="budget_increase", provider=d.provider,
                              campaign_id=d.provider_campaign_id, requested_by=ctx.user.email,
                              payload={"draft_id": d.id, "from": current, "to": body.daily_budget})
        db.add(req)
        audit.record(db, ctx.id, "budget.increase_requested", user=ctx.user, provider=d.provider,
                     target_type="campaign", target_id=d.provider_campaign_id, detail=req.payload)
        db.commit()
        return {"applied": False, "approval_id": req.id, "message": "Sent to the workspace owner for approval."}
    conn = _conn(db, ctx.id, d.provider)
    try:
        await provider_for(conn).set_daily_budget(creds_for(conn), d.provider_campaign_id, body.daily_budget, conn.currency)
    except ProviderError as exc:
        raise HTTPException(502, exc.message)
    d.spec = {**d.spec, "daily_budget": body.daily_budget}
    audit.record(db, ctx.id, "budget.decreased", user=ctx.user, provider=d.provider, target_type="campaign",
                 target_id=d.provider_campaign_id, detail={"from": current, "to": body.daily_budget})
    db.commit()
    return {"applied": True}
