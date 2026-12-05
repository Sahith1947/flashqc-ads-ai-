"""Supabase Auth as the sign-in provider, with our ``users`` table as the one
identity record. Enabled by AUTH_PROVIDER=supabase.

- The browser signs in with Supabase (email invite / magic link) and sends the
  Supabase access token as the Bearer token.
- We verify it with the project's JWKS (asymmetric signing keys, the default
  for new Supabase projects) or, for legacy projects, SUPABASE_JWT_SECRET.
- The token's ``sub`` links to ``users.external_auth_id``. A user row is
  created for someone with a pending workspace invite or an agency admin email,
  or, when FLASHQC_SELF_SIGNUP=1, for anyone whose email Supabase has verified
  (Google sign-in, or a confirmed email sign-up). A new self sign-up owns
  nothing until they create their own workspace, which starts on Free.
"""
import os
import time
from datetime import datetime, timezone
from typing import Optional

import httpx
from jose import jwt, JWTError
from sqlalchemy.orm import Session

from app.models import User, Role

_JWKS: dict = {"keys": None, "fetched": 0.0}


def enabled() -> bool:
    return os.getenv("AUTH_PROVIDER", "local") == "supabase"


def _jwks() -> Optional[list]:
    url = os.getenv("SUPABASE_URL", "").rstrip("/")
    if not url:
        return None
    if _JWKS["keys"] is None or time.time() - _JWKS["fetched"] > 600:
        try:
            r = httpx.get(f"{url}/auth/v1/.well-known/jwks.json", timeout=10)
            _JWKS["keys"] = r.json().get("keys", [])
            _JWKS["fetched"] = time.time()
        except httpx.HTTPError:
            return _JWKS["keys"]
    return _JWKS["keys"]


def verify(token: str) -> Optional[dict]:
    try:
        header = jwt.get_unverified_header(token)
    except JWTError:
        return None
    alg = header.get("alg")
    try:
        if alg == "HS256":
            secret = os.getenv("SUPABASE_JWT_SECRET", "")
            if not secret:
                return None
            claims = jwt.decode(token, secret, algorithms=["HS256"], audience="authenticated")
        else:
            key = next((k for k in (_jwks() or []) if k.get("kid") == header.get("kid")), None)
            if key is None:
                return None
            claims = jwt.decode(token, key, algorithms=[alg], audience="authenticated")
    except JWTError:
        return None
    if claims.get("role") != "authenticated" or not claims.get("sub"):
        return None
    return claims


def _admin_emails() -> set:
    return {e.strip().lower() for e in os.getenv("AGENCY_ADMIN_EMAILS", "").split(",") if e.strip()}


def self_signup() -> bool:
    return os.getenv("FLASHQC_SELF_SIGNUP", "0") == "1"


def email_verified(claims: dict) -> bool:
    """Supabase only issues a session after email confirmation (when 'Confirm
    email' is on, the default) and Google returns verified emails; both set
    user_metadata.email_verified."""
    return (claims.get("user_metadata") or {}).get("email_verified") is True


def user_for_claims(db: Session, claims: dict) -> Optional[User]:
    from app.flashqc.models import WorkspaceInvite  # local import: avoid cycle

    sub, email = claims["sub"], (claims.get("email") or "").lower()
    user = db.query(User).filter(User.external_auth_id == sub).first()
    if user:
        return user
    if not email:
        return None
    user = db.query(User).filter(User.email == email).first()
    if user and user.external_auth_id is None:
        user.external_auth_id = sub
        db.commit()
        return user
    if user:
        return None  # email already linked to a different Supabase account
    now = datetime.now(timezone.utc)
    invited = db.query(WorkspaceInvite).filter(
        WorkspaceInvite.email == email, WorkspaceInvite.accepted_at.is_(None),
        WorkspaceInvite.revoked_at.is_(None), WorkspaceInvite.expires_at > now).first()
    is_admin = email in _admin_emails()
    if not invited and not is_admin and not (self_signup() and email_verified(claims)):
        return None
    user = User(email=email, hashed_password="!supabase", name=(claims.get("user_metadata") or {}).get("full_name") or (claims.get("user_metadata") or {}).get("name"),
                external_auth_id=sub, is_active=True)
    if is_admin:
        role = db.query(Role).filter(Role.name == "agency_admin").first()
        if role is None:
            role = Role(name="agency_admin", description="Agency staff: manage all client workspaces")
            db.add(role)
        user.roles.append(role)
    db.add(user)
    db.commit()
    return user
