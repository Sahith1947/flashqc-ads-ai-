"""Self sign-up and first-run onboarding.

With FLASHQC_SELF_SIGNUP=1 anyone can create an account and one workspace of
their own, which starts on the Free plan. Google sign-in and email sign-up go
through Supabase (see app.core.supabase_auth); POST /signup is the local-auth
equivalent for development and self-hosting without Supabase.
"""
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from app.core import supabase_auth
from app.core.deps import get_current_active_user
from app.core.rate_limit import limiter
from app.core.security import create_access_token, create_refresh_token, get_password_hash, hash_refresh_token
from app.database import get_db
from app.flashqc import audit
from app.flashqc.access import is_agency_admin
from app.flashqc.models import Workspace, WorkspaceMember
from app.flashqc.providers import demo_mode
from app.models import RefreshToken, User

router = APIRouter()


class SignupIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=200)
    name: str = Field(default="", max_length=80)


@router.post("/signup", status_code=201)
@limiter.limit("3/minute")
def signup(request: Request, body: SignupIn, db: Session = Depends(get_db)):
    if not supabase_auth.self_signup():
        raise HTTPException(403, "Sign-up is by invitation only.")
    if supabase_auth.enabled():
        raise HTTPException(410, "Sign up with Google or email on the sign-up page.")
    email = body.email.lower()
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(409, "An account with this email already exists. Sign in instead.")
    user = User(email=email, name=body.name.strip() or None, hashed_password=get_password_hash(body.password),
                is_active=True)
    db.add(user)
    db.flush()
    refresh, expires = create_refresh_token()
    db.add(RefreshToken(user_id=user.id, token_hash=hash_refresh_token(refresh), expires_at=expires))
    db.commit()
    return {"access_token": create_access_token(data={"sub": user.id}), "refresh_token": refresh,
            "token_type": "bearer"}


class OnboardIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)


@router.post("/onboarding/workspace", status_code=201)
def create_own_workspace(body: OnboardIn, user: User = Depends(get_current_active_user), db: Session = Depends(get_db)):
    """A self-signed-up user creates their business. One per person: more
    businesses are for agencies, which an admin sets up."""
    if not supabase_auth.self_signup() and not is_agency_admin(user):
        raise HTTPException(403, "Ask your agency to add your business.")
    owns = db.query(WorkspaceMember).filter(WorkspaceMember.user_id == user.id, WorkspaceMember.role == "owner").count()
    if owns and not is_agency_admin(user):
        raise HTTPException(409, "You already have a business here. Switch to it from the menu.")
    ws = Workspace(name=body.name.strip(), is_demo=demo_mode())
    db.add(ws)
    db.flush()
    db.add(WorkspaceMember(workspace_id=ws.id, user_id=user.id, role="owner"))
    audit.record(db, ws.id, "workspace.self_created", user=user, detail={"name": ws.name})
    db.commit()
    return {"id": ws.id, "name": ws.name, "is_demo": ws.is_demo, "role": "owner", "plan": "free"}


@router.get("/auth-config")
def auth_config():
    """Public: lets the sign-in page decide whether to offer sign-up."""
    return {"self_signup": supabase_auth.self_signup(),
            "provider": "supabase" if supabase_auth.enabled() else "local"}
