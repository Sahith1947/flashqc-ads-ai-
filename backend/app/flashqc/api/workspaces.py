"""Workspaces, members, invites, and the agency admin view."""
import hashlib
import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

import httpx
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from app.core import supabase_auth
from app.core.config import settings
from app.core.deps import get_current_active_user, get_optional_user
from app.core.security import get_password_hash
from app.database import get_db
from app.flashqc.billing import service as billing
from app.models import User
from app.flashqc import audit
from app.flashqc.access import WorkspaceContext, is_agency_admin, role_at_least, require_agency_admin, workspace_member
from app.flashqc.models import (ROLES, AdConnection, AuditEvent, SyncRun, Workspace, WorkspaceInvite,
                                WorkspaceMember)
from app.flashqc.providers import demo_mode

router = APIRouter()
INVITE_DAYS = 7


def _hash(t: str) -> str:
    return hashlib.sha256(t.encode()).hexdigest()


class WorkspaceIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    owner_email: Optional[EmailStr] = None


class InviteIn(BaseModel):
    email: EmailStr
    role: str = "viewer"


class RoleIn(BaseModel):
    role: str


class AcceptIn(BaseModel):
    token: str
    name: Optional[str] = None
    password: Optional[str] = Field(default=None, min_length=10)


def _ws_out(ws: Workspace, role: str) -> dict:
    return {"id": ws.id, "name": ws.name, "is_demo": ws.is_demo, "role": role}


@router.get("/me")
def me(user: User = Depends(get_current_active_user), db: Session = Depends(get_db)):
    admin = is_agency_admin(user)
    if admin:
        rows = [(w, "owner") for w in db.query(Workspace).order_by(Workspace.name).all()]
    else:
        rows = (db.query(Workspace, WorkspaceMember.role)
                .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
                .filter(WorkspaceMember.user_id == user.id).order_by(Workspace.name).all())
    return {
        "user": {"id": user.id, "email": user.email, "name": user.name},
        "is_agency_admin": admin,
        "auth_provider": "supabase" if supabase_auth.enabled() else "local",
        "demo_mode": demo_mode(),
        "self_signup": supabase_auth.self_signup(),
        "workspaces": [{**_ws_out(w, r), "plan": billing.plan_for(db, w.id).id} for w, r in rows],
    }


@router.post("/workspaces", status_code=201)
def create_workspace(body: WorkspaceIn, admin: User = Depends(require_agency_admin), db: Session = Depends(get_db)):
    ws = Workspace(name=body.name.strip(), is_demo=demo_mode())
    db.add(ws)
    db.flush()
    audit.record(db, ws.id, "workspace.created", user=admin, detail={"name": ws.name})
    invite = None
    if body.owner_email:
        invite = _create_invite(db, ws, body.owner_email, "owner", admin)
    db.commit()
    return {**_ws_out(ws, "owner"), "invite": invite}


@router.get("/workspaces/{workspace_id}/members")
def members(ctx: WorkspaceContext = Depends(workspace_member("viewer")), db: Session = Depends(get_db)):
    rows = (db.query(WorkspaceMember, User).join(User, User.id == WorkspaceMember.user_id)
            .filter(WorkspaceMember.workspace_id == ctx.id).order_by(User.email).all())
    out = {"members": [{"id": m.id, "email": u.email, "name": u.name, "role": m.role} for m, u in rows]}
    if ctx.role == "owner":
        now = datetime.now(timezone.utc)
        inv = db.query(WorkspaceInvite).filter(WorkspaceInvite.workspace_id == ctx.id,
                                                WorkspaceInvite.accepted_at.is_(None),
                                                WorkspaceInvite.revoked_at.is_(None)).all()
        out["invites"] = [{"id": i.id, "email": i.email, "role": i.role, "expires_at": i.expires_at,
                           "expired": i.expires_at < now} for i in inv]
    return out


def _send_invite_email(email: str, link: str) -> bool:
    """With Supabase configured, Supabase sends the invite email. The service
    role key is server-side only; it is never sent to the browser."""
    url, key = os.getenv("SUPABASE_URL", "").rstrip("/"), os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")
    if not (supabase_auth.enabled() and url and key):
        return False
    headers = {"apikey": key, "Authorization": f"Bearer {key}"}
    r = httpx.post(f"{url}/auth/v1/invite", headers=headers, json={"email": email},
                   params={"redirect_to": link}, timeout=15)
    if r.status_code == 422:  # already a Supabase user: send a sign-in link instead
        r = httpx.post(f"{url}/auth/v1/otp", headers=headers, json={"email": email, "create_user": False},
                       params={"redirect_to": link}, timeout=15)
    return r.status_code < 300


def _create_invite(db: Session, ws: Workspace, email: str, role: str, by: User) -> dict:
    if role not in ROLES:
        raise HTTPException(400, f"Role must be one of {', '.join(ROLES)}")
    email = email.lower()
    token = secrets.token_urlsafe(32)
    inv = WorkspaceInvite(workspace_id=ws.id, email=email, role=role, token_hash=_hash(token),
                          invited_by_user_id=by.id,
                          expires_at=datetime.now(timezone.utc) + timedelta(days=INVITE_DAYS))
    db.add(inv)
    db.flush()
    link = f"{settings.FRONTEND_URL.rstrip('/')}/accept-invite?token={token}"
    sent = _send_invite_email(email, link)
    audit.record(db, ws.id, "invite.created", user=by, target_type="invite", target_id=inv.id,
                 detail={"email": email, "role": role, "emailed": sent})
    # Without an email sender (local/demo) the admin copies the link by hand.
    return {"id": inv.id, "email": email, "role": role, "emailed": sent, "link": None if sent else link}


@router.post("/workspaces/{workspace_id}/invites", status_code=201)
def invite(body: InviteIn, ctx: WorkspaceContext = Depends(workspace_member("owner")), db: Session = Depends(get_db)):
    billing.require_seat(db, ctx.id)
    out = _create_invite(db, ctx.workspace, body.email, body.role, ctx.user)
    db.commit()
    return out


@router.delete("/workspaces/{workspace_id}/invites/{invite_id}")
def revoke_invite(invite_id: str, ctx: WorkspaceContext = Depends(workspace_member("owner")), db: Session = Depends(get_db)):
    inv = db.query(WorkspaceInvite).filter(WorkspaceInvite.id == invite_id, WorkspaceInvite.workspace_id == ctx.id).first()
    if not inv:
        raise HTTPException(404, "Invite not found")
    inv.revoked_at = datetime.now(timezone.utc)
    audit.record(db, ctx.id, "invite.revoked", user=ctx.user, target_type="invite", target_id=inv.id, detail={"email": inv.email})
    db.commit()
    return {"ok": True}


def _owner_count(db, ws_id):
    return db.query(WorkspaceMember).filter(WorkspaceMember.workspace_id == ws_id, WorkspaceMember.role == "owner").count()


@router.patch("/workspaces/{workspace_id}/members/{member_id}")
def change_role(member_id: str, body: RoleIn, ctx: WorkspaceContext = Depends(workspace_member("owner")), db: Session = Depends(get_db)):
    if body.role not in ROLES:
        raise HTTPException(400, f"Role must be one of {', '.join(ROLES)}")
    m = db.query(WorkspaceMember).filter(WorkspaceMember.id == member_id, WorkspaceMember.workspace_id == ctx.id).first()
    if not m:
        raise HTTPException(404, "Member not found")
    if m.role == "owner" and body.role != "owner" and _owner_count(db, ctx.id) == 1:
        raise HTTPException(400, "A workspace needs at least one owner.")
    audit.record(db, ctx.id, "member.role_changed", user=ctx.user, target_type="member", target_id=m.id,
                 detail={"from": m.role, "to": body.role})
    m.role = body.role
    db.commit()
    return {"ok": True}


@router.delete("/workspaces/{workspace_id}/members/{member_id}")
def remove_member(member_id: str, ctx: WorkspaceContext = Depends(workspace_member("owner")), db: Session = Depends(get_db)):
    m = db.query(WorkspaceMember).filter(WorkspaceMember.id == member_id, WorkspaceMember.workspace_id == ctx.id).first()
    if not m:
        raise HTTPException(404, "Member not found")
    if m.role == "owner" and _owner_count(db, ctx.id) == 1:
        raise HTTPException(400, "A workspace needs at least one owner.")
    audit.record(db, ctx.id, "member.removed", user=ctx.user, target_type="member", target_id=m.id)
    db.delete(m)
    db.commit()
    return {"ok": True}


@router.post("/invites/accept")
def accept_invite(body: AcceptIn, db: Session = Depends(get_db), user: Optional[User] = Depends(get_optional_user)):
    """Supabase mode: the signed-in user's email must match the invite.
    Local mode (dev/demo only): the invite link sets a password."""
    if user is None and supabase_auth.enabled():
        raise HTTPException(401, "Sign in with the emailed link first.")
    inv = db.query(WorkspaceInvite).filter(WorkspaceInvite.token_hash == _hash(body.token)).first()
    now = datetime.now(timezone.utc)
    if not inv or inv.revoked_at or inv.accepted_at or inv.expires_at < now:
        raise HTTPException(400, "This invite link is no longer valid. Ask for a new one.")
    if user is None:
        user = db.query(User).filter(User.email == inv.email).first()
        if user is None:
            if not body.password:
                raise HTTPException(400, "Choose a password (at least 10 characters).")
            user = User(email=inv.email, name=body.name, hashed_password=get_password_hash(body.password), is_active=True)
            db.add(user)
            db.flush()
        else:
            raise HTTPException(400, "You already have an account. Sign in, then open the invite link again.")
    elif user.email.lower() != inv.email:
        raise HTTPException(403, f"This invite is for {inv.email}. Sign in with that email.")
    existing = db.query(WorkspaceMember).filter(WorkspaceMember.workspace_id == inv.workspace_id,
                                                WorkspaceMember.user_id == user.id).first()
    if existing:
        if role_at_least(inv.role, existing.role):
            existing.role = inv.role
    else:
        db.add(WorkspaceMember(workspace_id=inv.workspace_id, user_id=user.id, role=inv.role))
    inv.accepted_at = now
    audit.record(db, inv.workspace_id, "invite.accepted", user=user, target_type="invite", target_id=inv.id,
                 detail={"role": inv.role})
    db.commit()
    return {"workspace_id": inv.workspace_id, "email": user.email}


@router.get("/workspaces/{workspace_id}/audit")
def audit_log(ctx: WorkspaceContext = Depends(workspace_member("owner")), db: Session = Depends(get_db), limit: int = 100):
    rows = (db.query(AuditEvent).filter(AuditEvent.workspace_id == ctx.id)
            .order_by(AuditEvent.created_at.desc()).limit(min(limit, 500)).all())
    return [{"id": e.id, "at": e.created_at, "actor": e.actor, "action": e.action, "provider": e.provider,
             "target_type": e.target_type, "target_id": e.target_id, "detail": e.detail} for e in rows]


@router.get("/agency/clients")
def agency_clients(admin: User = Depends(require_agency_admin), db: Session = Depends(get_db)):
    out = []
    for ws in db.query(Workspace).order_by(Workspace.name).all():
        conns = db.query(AdConnection).filter(AdConnection.workspace_id == ws.id).all()
        failed = (db.query(SyncRun).filter(SyncRun.workspace_id == ws.id, SyncRun.status == "failed")
                  .order_by(SyncRun.started_at.desc()).limit(3).all())
        last_ok = {c.id: c.last_sync_at for c in conns}
        out.append({
            "id": ws.id, "name": ws.name, "is_demo": ws.is_demo,
            "members": db.query(WorkspaceMember).filter(WorkspaceMember.workspace_id == ws.id).count(),
            "pending_invites": db.query(WorkspaceInvite).filter(WorkspaceInvite.workspace_id == ws.id,
                                                                WorkspaceInvite.accepted_at.is_(None),
                                                                WorkspaceInvite.revoked_at.is_(None)).count(),
            "connections": [{"id": c.id, "provider": c.provider, "status": c.status, "account_name": c.account_name,
                             "last_sync_at": c.last_sync_at, "last_error": c.last_error} for c in conns],
            # Only failures newer than the last good sync still need attention.
            "failed_syncs": [{"id": f.id, "connection_id": f.connection_id, "at": f.started_at, "error": f.error}
                             for f in failed
                             if not last_ok.get(f.connection_id) or f.started_at > last_ok[f.connection_id]],
        })
    return out
