import hashlib
import hmac
import json
import time
import uuid

from app.flashqc.billing import stripe
from app.flashqc.models import BillingEvent, Payment, Subscription

from .conftest import headers, make_user, make_workspace

BASE = "/api/v1/fq"


def free_ws(db, **roles):
    owner = make_user(db)
    ws = make_workspace(db, {"owner": owner, **roles}, plan="free")
    return ws, owner


def test_plans_are_public(client):
    r = client.get(f"{BASE}/plans")
    assert r.status_code == 200
    ids = [p["id"] for p in r.json()["plans"]]
    assert ids == ["free", "growth", "pro"]


def test_free_plan_limits_return_402(client, db):
    ws, owner = free_ws(db)
    h = headers(owner)
    r = client.get(f"{BASE}/workspaces/{ws.id}/reports.csv", params={"provider": "meta"}, headers=h)
    assert r.status_code == 402 and "Growth" in r.json()["detail"]
    r = client.put(f"{BASE}/workspaces/{ws.id}/automation", json={"auto_pause_enabled": True}, headers=h)
    assert r.status_code == 402 and "Pro" in r.json()["detail"]
    r = client.post(f"{BASE}/workspaces/{ws.id}/automation/run", headers=h)
    assert r.status_code == 402
    r = client.get(f"{BASE}/workspaces/{ws.id}/overview", params={"days": 90}, headers=h)
    assert r.status_code == 402 and "30 days" in r.json()["detail"]
    assert client.get(f"{BASE}/workspaces/{ws.id}/overview", params={"days": 30}, headers=h).status_code == 200


def test_free_plan_seat_limit(client, db):
    ws, owner = free_ws(db, editor=make_user(db))  # 2 seats used of 2
    r = client.post(f"{BASE}/workspaces/{ws.id}/invites", json={"email": "new@example.com", "role": "viewer"},
                    headers=headers(owner))
    assert r.status_code == 402


def test_billing_view_hides_invoices_from_non_owners(client, db):
    viewer = make_user(db)
    ws, owner = free_ws(db, viewer=viewer)
    assert "invoices" in client.get(f"{BASE}/workspaces/{ws.id}/billing", headers=headers(owner)).json()
    body = client.get(f"{BASE}/workspaces/{ws.id}/billing", headers=headers(viewer)).json()
    assert "invoices" not in body and body["can_manage"] is False
    assert client.post(f"{BASE}/workspaces/{ws.id}/billing/checkout", json={"plan": "growth"},
                       headers=headers(viewer)).status_code == 403


def test_demo_checkout_trial_then_paid(client, db):
    ws, owner = free_ws(db)
    h = headers(owner)
    assert client.post(f"{BASE}/workspaces/{ws.id}/billing/checkout", json={"plan": "growth"}, headers=h).json()["done"]
    b = client.get(f"{BASE}/workspaces/{ws.id}/billing", headers=h).json()
    assert b["subscription"]["status"] == "trialing" and b["plan"]["id"] == "growth"
    # The trial is once per workspace: switching plans now is charged.
    client.post(f"{BASE}/workspaces/{ws.id}/billing/checkout", json={"plan": "pro", "interval": "year"}, headers=h)
    db.expire_all()
    s = db.query(Subscription).filter_by(workspace_id=ws.id).one()
    assert (s.plan, s.status, s.interval) == ("pro", "active", "year")
    assert db.query(Payment).filter_by(workspace_id=ws.id, status="paid").count() == 1
    # CSV now works.
    assert client.get(f"{BASE}/workspaces/{ws.id}/reports.csv", params={"provider": "meta"}, headers=h).status_code == 200
    client.post(f"{BASE}/workspaces/{ws.id}/billing/checkout", json={"plan": "free"}, headers=h)
    assert client.get(f"{BASE}/workspaces/{ws.id}/billing", headers=h).json()["plan"]["id"] == "free"


def _signed(payload: bytes, secret: str, t=None) -> str:
    t = t or int(time.time())
    sig = hmac.new(secret.encode(), f"{t}.".encode() + payload, hashlib.sha256).hexdigest()
    return f"t={t},v1={sig}"


def test_stripe_signature_check():
    body = b'{"id":"evt_1"}'
    assert stripe.verify(body, _signed(body, "whsec_x"), "whsec_x")
    assert not stripe.verify(body, _signed(body, "whsec_other"), "whsec_x")
    assert not stripe.verify(body, _signed(body, "whsec_x", t=int(time.time()) - 3600), "whsec_x")
    assert not stripe.verify(body, "garbage", "whsec_x")


def test_stripe_webhook_updates_plan_once(client, db, monkeypatch):
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", "whsec_test")
    monkeypatch.setenv("STRIPE_PRICE_GROWTH_MONTH", "price_growth_m")
    ws, _ = free_ws(db)
    evt_id = f"evt_{uuid.uuid4().hex}"
    sub = {"id": f"sub_{uuid.uuid4().hex[:8]}", "customer": f"cus_{uuid.uuid4().hex[:8]}", "status": "active",
           "metadata": {"workspace_id": ws.id}, "cancel_at_period_end": False,
           "items": {"data": [{"price": {"id": "price_growth_m"}, "current_period_end": int(time.time()) + 86400 * 30}]}}
    body = json.dumps({"id": evt_id, "type": "customer.subscription.created", "data": {"object": sub}}).encode()
    bad = client.post(f"{BASE}/webhooks/stripe", content=body, headers={"stripe-signature": _signed(body, "nope")})
    assert bad.status_code == 400
    h = {"stripe-signature": _signed(body, "whsec_test"), "content-type": "application/json"}
    assert client.post(f"{BASE}/webhooks/stripe", content=body, headers=h).json() == {"ok": True}
    assert client.post(f"{BASE}/webhooks/stripe", content=body, headers=h).json()["duplicate"] is True
    db.expire_all()
    s = db.query(Subscription).filter_by(workspace_id=ws.id).one()
    assert (s.plan, s.status, s.source) == ("growth", "active", "stripe")
    assert db.query(BillingEvent).filter_by(id=evt_id).count() == 1

    inv = {"id": f"in_{uuid.uuid4().hex[:8]}", "customer": sub["customer"], "amount_paid": 2900, "currency": "usd",
           "number": "A-1", "status_transitions": {"paid_at": int(time.time())}}
    body = json.dumps({"id": f"evt_{uuid.uuid4().hex}", "type": "invoice.paid", "data": {"object": inv}}).encode()
    client.post(f"{BASE}/webhooks/stripe", content=body, headers={"stripe-signature": _signed(body, "whsec_test")})
    db.expire_all()
    p = db.query(Payment).filter_by(provider_invoice_id=inv["id"]).one()
    assert float(p.amount) == 29.0 and p.status == "paid" and p.workspace_id == ws.id


def test_admin_billing_is_admin_only(client, db):
    ws, owner = free_ws(db)
    assert client.get(f"{BASE}/admin/billing", headers=headers(owner)).status_code == 403
    admin = make_user(db, admin=True)
    r = client.get(f"{BASE}/admin/billing", headers=headers(admin))
    assert r.status_code == 200 and {"mrr", "arr", "paying"} <= r.json()["totals"].keys()
    assert client.post(f"{BASE}/admin/workspaces/{ws.id}/plan", json={"plan": "pro"},
                       headers=headers(owner)).status_code == 403
    assert client.post(f"{BASE}/admin/workspaces/{ws.id}/plan", json={"plan": "pro", "note": "pilot"},
                       headers=headers(admin)).status_code == 200
    assert client.get(f"{BASE}/workspaces/{ws.id}/billing", headers=headers(owner)).json()["plan"]["id"] == "pro"


def test_self_signup_and_onboarding(client, db, monkeypatch):
    email = f"new{uuid.uuid4().hex[:8]}@example.com"
    body = {"email": email, "password": "a-long-password", "name": "Ana"}
    monkeypatch.setenv("FLASHQC_SELF_SIGNUP", "0")
    assert client.post(f"{BASE}/signup", json=body).status_code == 403
    monkeypatch.setenv("FLASHQC_SELF_SIGNUP", "1")
    r = client.post(f"{BASE}/signup", json=body)
    assert r.status_code == 201
    h = {"Authorization": "Bearer " + r.json()["access_token"]}
    me = client.get(f"{BASE}/me", headers=h).json()
    assert me["workspaces"] == [] and me["self_signup"] is True and me["is_agency_admin"] is False
    r = client.post(f"{BASE}/onboarding/workspace", json={"name": "Ana's Bakery"}, headers=h)
    assert r.status_code == 201 and r.json()["plan"] == "free"
    assert client.post(f"{BASE}/onboarding/workspace", json={"name": "Second"}, headers=h).status_code == 409
    me = client.get(f"{BASE}/me", headers=h).json()
    assert [(w["name"], w["role"], w["plan"]) for w in me["workspaces"]] == [("Ana's Bakery", "owner", "free")]
    assert client.post(f"{BASE}/signup", json=body).status_code == 409


def test_supabase_self_signup_needs_verified_email(db, monkeypatch):
    from app.core.supabase_auth import user_for_claims
    monkeypatch.setenv("FLASHQC_SELF_SIGNUP", "1")
    unverified = {"sub": uuid.uuid4().hex, "email": f"x{uuid.uuid4().hex[:6]}@example.com", "user_metadata": {}}
    assert user_for_claims(db, unverified) is None
    google = {"sub": uuid.uuid4().hex, "email": f"g{uuid.uuid4().hex[:6]}@example.com",
              "user_metadata": {"email_verified": True, "full_name": "Gita"}}
    u = user_for_claims(db, google)
    assert u is not None and u.name == "Gita" and not u.roles
    monkeypatch.setenv("FLASHQC_SELF_SIGNUP", "0")
    other = {**google, "sub": uuid.uuid4().hex, "email": f"h{uuid.uuid4().hex[:6]}@example.com"}
    assert user_for_claims(db, other) is None
