"""Create demo data for previews: an agency admin, two client workspaces with
simulated Meta and Google accounts, and a few CRM-qualified leads.

    FLASHQC_DEMO_MODE=1 python -m app.flashqc.seed_demo

Passwords come from env (DEMO_PASSWORD) and are never printed. Everything
here is fake and labelled "Demo" in the UI.
"""
import asyncio
import os
import random
from datetime import datetime, timedelta, timezone

from app.core.security import get_password_hash
from app.core.token_encryption import encrypt_token
from app.database import SessionLocal
from app.models import Role, User
from app.flashqc.models import AdConnection, DailyInsight, Integration, Lead, Workspace, WorkspaceMember
from app.flashqc import insights, profile
from app.flashqc.service import settings_for, sync_connection
from app.flashqc.automation import analyze


def _user(db, email, name, pw, admin=False):
    u = db.query(User).filter(User.email == email).first()
    if u is None:
        u = User(email=email, name=name, hashed_password=get_password_hash(pw), is_active=True)
        db.add(u)
    if admin:
        role = db.query(Role).filter(Role.name == "agency_admin").first() or Role(name="agency_admin", description="Agency staff")
        if role not in u.roles:
            u.roles.append(role)
    db.flush()
    return u


async def main():
    pw = os.environ.get("DEMO_PASSWORD")
    if not pw or len(pw) < 10:
        raise SystemExit("Set DEMO_PASSWORD (10+ characters) for the demo accounts.")
    with SessionLocal() as db:
        admin = _user(db, "admin@agency.example.com", "Agency Admin", pw, admin=True)
        clients = [("Sunrise Dental (demo)", "owner@sunrise.example.com"),
                   ("Kopi Corner (demo)", "owner@kopi.example.com")]
        for name, email in clients:
            ws = db.query(Workspace).filter(Workspace.name == name).first()
            if ws is None:
                ws = Workspace(name=name, is_demo=True)
                db.add(ws)
                db.flush()
            owner = _user(db, email, name.split(" (")[0] + " owner", pw)
            if not db.query(WorkspaceMember).filter_by(workspace_id=ws.id, user_id=owner.id).first():
                db.add(WorkspaceMember(workspace_id=ws.id, user_id=owner.id, role="owner"))
            viewer = _user(db, email.replace("owner@", "viewer@"), "Viewer", pw)
            if not db.query(WorkspaceMember).filter_by(workspace_id=ws.id, user_id=viewer.id).first():
                db.add(WorkspaceMember(workspace_id=ws.id, user_id=viewer.id, role="viewer"))
            for prov, acct, aname in (("meta", "act_100000001", "Demo Clinic (Meta)"), ("google", "1234567890", "Demo Clinic (Google)")):
                c = db.query(AdConnection).filter_by(workspace_id=ws.id, provider=prov).first()
                if c is None:
                    c = AdConnection(workspace_id=ws.id, provider=prov, is_demo=True, status="connected",
                                     external_account_id=acct, account_name=aname, currency="USD",
                                     timezone="Asia/Jakarta", encrypted_access_token=encrypt_token("demo"),
                                     encrypted_refresh_token=encrypt_token("demo"), page_ids=["demo-page-1"])
                    db.add(c)
            settings_for(db, ws.id).daily_budget_alert = 60
            db.commit()
            for c in db.query(AdConnection).filter_by(workspace_id=ws.id).all():
                await sync_connection(db, c, days=45)
            if ws.name.startswith("Sunrise") and not db.query(Integration).filter_by(workspace_id=ws.id).first():
                db.add(Integration(workspace_id=ws.id, kind="crm_api", key_hash="demo-not-a-real-key"))
                rnd = random.Random(7)
                now = datetime.now(timezone.utc)
                for i in range(60):
                    ad = rnd.choice(["d-m-a1", "d-m-a1", "d-m-a3", "d-m-a2", "d-g-a1", "d-g-a2"])
                    q = rnd.random() < {"d-m-a1": 0.45, "d-m-a3": 0.25, "d-m-a2": 0.1}.get(ad, 0.35)
                    when = now - timedelta(days=rnd.randint(1, 28))
                    db.add(Lead(workspace_id=ws.id, source="crm_api", dedupe_key=f"demo:{i}", ad_id=ad,
                                provider="meta" if ad.startswith("d-m") else "google", qualified=q,
                                qualified_at=when if q else None,
                                sale_value=rnd.choice([0, 0, 120, 250]) if q else None, sale_at=when if q else None))
            db.commit()
            site = "https://sunrise-dental.example.com" if name.startswith("Sunrise") else "https://kopi-cafe.example.com"
            await profile.scan(db, ws, url=site)
            await analyze(db, ws)
        # Peer dental clinics, visible only to the agency admin: they give the
        # demo a category benchmark (which needs 3+ accounts). Still fake data.
        for i in range(1, 5):
            ws = db.query(Workspace).filter(Workspace.name == f"Demo peer clinic {i}").first()
            if ws is None:
                ws = Workspace(name=f"Demo peer clinic {i}", is_demo=True)
                db.add(ws)
                db.flush()
            c = db.query(AdConnection).filter_by(workspace_id=ws.id, provider="meta").first()
            if c is None:
                c = AdConnection(workspace_id=ws.id, provider="meta", is_demo=True, status="connected",
                                 external_account_id=f"act_20000000{i}", account_name=f"Peer clinic {i}", currency="USD",
                                 timezone="Asia/Jakarta", encrypted_access_token=encrypt_token("demo"),
                                 encrypted_refresh_token=encrypt_token("demo"), page_ids=[])
                db.add(c)
            p = profile.get_or_create(db, ws.id)
            p.category, p.category_source, p.status, p.name = "dental", "user", "ready", f"Peer clinic {i}"
            db.commit()
            await sync_connection(db, c, days=45)
        insights.refresh_benchmarks(db)
        for ws in db.query(Workspace).filter(Workspace.name.in_([n for n, _ in clients])).all():
            p = profile.get_or_create(db, ws.id)
            p.suggestions = profile.suggest(db, ws, p)  # now with the benchmark
        db.commit()
    print("Demo data ready. Sign in as admin@agency.example.com or owner@sunrise.example.com.")


if __name__ == "__main__":
    asyncio.run(main())
