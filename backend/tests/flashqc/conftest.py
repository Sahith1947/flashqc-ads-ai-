import asyncio
import os
import uuid

os.environ.setdefault("FLASHQC_DEMO_MODE", "1")

import pytest
from fastapi.testclient import TestClient

from app.core.security import create_access_token, get_password_hash
from app.core.token_encryption import encrypt_token
from app.database import Base, SessionLocal, engine
from app.main import app
from app.models import Role, User
from app.flashqc.models import AdConnection, Subscription, Workspace, WorkspaceMember
from app.flashqc.service import sync_connection


@pytest.fixture(scope="session", autouse=True)
def _tables():
    Base.metadata.create_all(bind=engine)


@pytest.fixture
def db():
    s = SessionLocal()
    yield s
    s.close()


@pytest.fixture
def client():
    return TestClient(app)


def make_user(db, admin=False):
    u = User(email=f"u{uuid.uuid4().hex[:10]}@example.com", hashed_password=get_password_hash("x" * 12), is_active=True)
    if admin:
        role = db.query(Role).filter(Role.name == "agency_admin").first() or Role(name="agency_admin")
        u.roles.append(role)
    db.add(u)
    db.commit()
    return u


def headers(u):
    return {"Authorization": "Bearer " + create_access_token({"sub": u.id})}


def make_workspace(db, role_users: dict, connect=True, sync=True, plan="pro"):
    ws = Workspace(name=f"Client {uuid.uuid4().hex[:6]}", is_demo=True)
    db.add(ws)
    db.flush()
    for role, u in role_users.items():
        db.add(WorkspaceMember(workspace_id=ws.id, user_id=u.id, role=role))
    if plan != "free":  # most flow tests exercise paid features
        db.add(Subscription(workspace_id=ws.id, plan=plan, interval="month", status="active", source="manual"))
    if connect:
        for p, acct in (("meta", "act_100000001"), ("google", "1234567890")):
            db.add(AdConnection(workspace_id=ws.id, provider=p, is_demo=True, status="connected",
                                external_account_id=acct, account_name=f"{p} demo", currency="USD",
                                timezone="Asia/Jakarta", encrypted_access_token=encrypt_token("demo"),
                                encrypted_refresh_token=encrypt_token("demo")))
    db.commit()
    if connect and sync:
        for c in db.query(AdConnection).filter(AdConnection.workspace_id == ws.id).all():
            asyncio.run(sync_connection(db, c, days=20))
    return ws


@pytest.fixture
def two_clients(db):
    a_owner, a_editor, a_viewer, b_owner = (make_user(db) for _ in range(4))
    a = make_workspace(db, {"owner": a_owner, "editor": a_editor, "viewer": a_viewer})
    b = make_workspace(db, {"owner": b_owner})
    return {"a": a, "b": b, "a_owner": a_owner, "a_editor": a_editor, "a_viewer": a_viewer, "b_owner": b_owner}
