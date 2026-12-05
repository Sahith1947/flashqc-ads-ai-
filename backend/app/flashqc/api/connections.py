"""Ad account connections. Separate from app sign-in: a client signs in to
FlashQC, then authorizes Meta/Google through the provider's own OAuth screen
and picks an ad account they can manage."""
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from jose import JWTError, jwt
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.token_encryption import encrypt_token
from app.database import get_db
from app.flashqc.billing import service as billing
from app.flashqc import audit
from app.flashqc.access import WorkspaceContext, workspace_member
from app.flashqc.models import AdConnection
from app.flashqc.providers import PROVIDERS, ProviderError, get_provider
from app.flashqc.service import creds_for, provider_for, sync_connection

router = APIRouter()
STATE_COOKIE = "fq_oauth_state"


class SelectIn(BaseModel):
    account_id: str


def _provider(name: str) -> str:
    if name not in PROVIDERS:
        raise HTTPException(404, "Unknown provider")
    return name


def _out(c: AdConnection) -> dict:
    return {"id": c.id, "provider": c.provider, "status": c.status, "account_id": c.external_account_id,
            "account_name": c.account_name, "currency": c.currency, "timezone": c.timezone,
            "last_sync_at": c.last_sync_at, "last_error": c.last_error, "is_demo": c.is_demo}


def _get(db, ws_id, provider) -> AdConnection:
    c = db.query(AdConnection).filter(AdConnection.workspace_id == ws_id, AdConnection.provider == provider).first()
    if not c:
        raise HTTPException(404, "Not connected")
    return c


@router.get("/workspaces/{workspace_id}/connections")
def list_connections(ctx: WorkspaceContext = Depends(workspace_member("viewer")), db: Session = Depends(get_db)):
    rows = {c.provider: _out(c) for c in db.query(AdConnection).filter(AdConnection.workspace_id == ctx.id)}
    return [rows.get(p) or {"provider": p, "status": "not_connected"} for p in PROVIDERS]


@router.post("/workspaces/{workspace_id}/connections/{provider}/start")
def start(provider: str, request: Request, response: Response,
          ctx: WorkspaceContext = Depends(workspace_member("owner")), db: Session = Depends(get_db)):
    provider = _provider(provider)
    if provider == "google":
        billing.require_feature(db, ctx.id, "google", "Google Ads is a paid feature.")
    now = datetime.now(timezone.utc)
    state = jwt.encode({"purpose": "fq_connect", "sub": ctx.user.id, "ws": ctx.id, "p": provider,
                        "n": secrets.token_urlsafe(12), "exp": now + timedelta(minutes=10)},
                       settings.SECRET_KEY, algorithm="HS256")
    if ctx.workspace.is_demo or get_provider(provider).__class__.__name__ == "DemoProvider":
        # Demo: skip the provider's screen and land on the account picker.
        _store_tokens(db, ctx.id, provider, {"access_token": "demo", "refresh_token": "demo"}, ctx.user, demo=True)
        return {"oauth_url": None, "demo": True}
    try:
        url = get_provider(provider).oauth_url(state)
    except ProviderError as exc:
        raise HTTPException(503, exc.message)
    response.set_cookie(STATE_COOKIE, state, max_age=600, httponly=True, samesite="lax",
                        secure=request.url.scheme == "https", path="/")
    return {"oauth_url": url, "demo": False}


def _store_tokens(db, ws_id, provider, tokens, user, demo=False):
    c = db.query(AdConnection).filter(AdConnection.workspace_id == ws_id, AdConnection.provider == provider).first()
    if c is None:
        c = AdConnection(workspace_id=ws_id, provider=provider)
        db.add(c)
    c.encrypted_access_token = encrypt_token(tokens["access_token"]) if tokens.get("access_token") else None
    if tokens.get("refresh_token"):
        c.encrypted_refresh_token = encrypt_token(tokens["refresh_token"])
    if tokens.get("expires_in"):
        c.token_expires_at = datetime.now(timezone.utc) + timedelta(seconds=int(tokens["expires_in"]))
    c.authorized_by_user_id = user.id if user else None
    c.is_demo = demo
    reconnect = c.status in ("needs_reconnect", "error") and c.external_account_id
    c.status = "connected" if reconnect else "needs_account"
    c.last_error = None
    audit.record(db, ws_id, "connection.authorized", user=user, provider=provider, target_type="connection",
                 target_id=c.id, detail={"reconnected": bool(reconnect)})
    db.commit()
    return c


@router.get("/oauth/{provider}/callback")
async def callback(provider: str, request: Request, code: str = None, state: str = None, error: str = None,
                   db: Session = Depends(get_db)):
    """Public: the provider redirects the browser here. Identity comes from
    the signed state (bound to user + workspace + provider) and must match
    the httpOnly cookie set when the flow started."""
    provider = _provider(provider)
    front = settings.FRONTEND_URL.rstrip("/")
    try:
        claims = jwt.decode(state or "", settings.SECRET_KEY, algorithms=["HS256"])
    except JWTError:
        return RedirectResponse(f"{front}/connections?error=expired")
    if claims.get("purpose") != "fq_connect" or claims.get("p") != provider:
        return RedirectResponse(f"{front}/connections?error=invalid")
    if request.cookies.get(STATE_COOKIE) != state:
        return RedirectResponse(f"{front}/connections?error=invalid")
    ws = claims["ws"]
    # Re-check membership at callback time; access could have been removed.
    from app.flashqc.models import WorkspaceMember
    from app.models import User
    from app.flashqc.access import is_agency_admin
    user = db.get(User, claims["sub"])
    member = db.query(WorkspaceMember).filter(WorkspaceMember.workspace_id == ws, WorkspaceMember.user_id == claims["sub"]).first()
    if not user or not (is_agency_admin(user) or (member and member.role == "owner")):
        return RedirectResponse(f"{front}/connections?error=forbidden")
    if error or not code:
        return RedirectResponse(f"{front}/w/{ws}/connections?error=declined&provider={provider}")
    try:
        tokens = await get_provider(provider).exchange_code(code)
    except ProviderError:
        return RedirectResponse(f"{front}/w/{ws}/connections?error=exchange&provider={provider}")
    _store_tokens(db, ws, provider, tokens, user)
    resp = RedirectResponse(f"{front}/w/{ws}/connections?choose={provider}")
    resp.delete_cookie(STATE_COOKIE, path="/")
    return resp


@router.get("/workspaces/{workspace_id}/connections/{provider}/accounts")
async def accounts(provider: str, ctx: WorkspaceContext = Depends(workspace_member("owner")), db: Session = Depends(get_db)):
    c = _get(db, ctx.id, _provider(provider))
    try:
        return await provider_for(c).list_accounts(creds_for(c))
    except ProviderError as exc:
        if exc.reconnect:
            c.status = "needs_reconnect"
            db.commit()
        raise HTTPException(502, exc.message)


@router.post("/workspaces/{workspace_id}/connections/{provider}/select")
async def select(provider: str, body: SelectIn, ctx: WorkspaceContext = Depends(workspace_member("owner")),
                 db: Session = Depends(get_db)):
    c = _get(db, ctx.id, _provider(provider))
    try:
        accts = await provider_for(c).list_accounts(creds_for(c))
    except ProviderError as exc:
        raise HTTPException(502, exc.message)
    acct = next((a for a in accts if a["id"] == body.account_id), None)
    if acct is None:
        raise HTTPException(404, "That account isn't available to the person who connected.")
    if not acct["can_manage"]:
        raise HTTPException(400, acct.get("why_not") or "You can't manage this account.")
    c.external_account_id, c.account_name = acct["id"], acct["name"]
    c.currency, c.timezone = acct.get("currency"), acct.get("timezone")
    c.login_customer_id = acct.get("login_customer_id")
    c.status = "connected"
    audit.record(db, ctx.id, "connection.account_selected", user=ctx.user, provider=c.provider,
                 target_type="ad_account", target_id=acct["id"], detail={"name": acct["name"]})
    db.commit()
    run = await sync_connection(db, c, days=30)
    return {**_out(c), "first_sync": run.status}


@router.post("/workspaces/{workspace_id}/connections/{provider}/sync")
async def sync_now(provider: str, ctx: WorkspaceContext = Depends(workspace_member("editor")), db: Session = Depends(get_db)):
    c = _get(db, ctx.id, _provider(provider))
    if c.status not in ("connected", "error"):
        raise HTTPException(400, "Finish connecting this account first.")
    run = await sync_connection(db, c, days=30)
    return {"status": run.status, "rows": run.rows, "error": run.error}


@router.delete("/workspaces/{workspace_id}/connections/{provider}")
def disconnect(provider: str, ctx: WorkspaceContext = Depends(workspace_member("owner")), db: Session = Depends(get_db)):
    c = _get(db, ctx.id, _provider(provider))
    audit.record(db, ctx.id, "connection.removed", user=ctx.user, provider=c.provider,
                 target_type="ad_account", target_id=c.external_account_id)
    db.delete(c)  # cascades synced rows for this account
    db.commit()
    return {"ok": True}
