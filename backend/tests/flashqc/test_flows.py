import hashlib
import hmac
import json
import time
from decimal import Decimal

from app.flashqc import metrics as M
from app.flashqc.audit import redact, redact_text
from app.flashqc.models import AuditEvent, Integration, Lead
from app.flashqc.providers import demo as demo_provider
from tests.flashqc.conftest import headers, make_user, make_workspace
from tests.flashqc.test_isolation import META_LEAD_SPEC

GOOGLE_SPEC = {
    "provider": "google", "name": "Search - dentist", "goal": "leads", "offer": "Free check-up",
    "daily_budget": 15, "locations": [{"id": "2360", "name": "Indonesia", "type": "country", "country_code": "ID"}],
    "keywords": [{"text": "dentist jakarta"}, {"text": "dental clinic"}, {"text": "teeth cleaning", "match": "EXACT"}],
    "headlines": ["Free check-up", "Same-week visits", "Friendly dentists"],
    "descriptions": ["Book a free check-up this week.", "Gentle care for the whole family."],
    "landing_page": "https://example.com/book",
}


def base(ws):
    return f"/api/v1/fq/workspaces/{ws.id}"


def test_roles(client, two_clients):
    a = two_clients["a"]
    viewer, editor = headers(two_clients["a_viewer"]), headers(two_clients["a_editor"])
    assert client.post(base(a) + "/campaigns", json=META_LEAD_SPEC, headers=viewer).status_code == 403
    d = client.post(base(a) + "/campaigns", json=META_LEAD_SPEC, headers=editor).json()
    assert client.post(base(a) + f"/campaigns/{d['id']}/publish", headers=editor).json()["status"] == "paused"
    act = {"confirm_name": "Spring leads", "acknowledge_spend": True}
    assert client.post(base(a) + f"/campaigns/{d['id']}/activate", json=act, headers=editor).status_code == 403
    assert client.post(base(a) + "/invites", json={"email": "x@example.com"}, headers=editor).status_code == 403
    assert client.post(base(a) + "/connections/meta/start", headers=editor).status_code == 403


def test_publish_both_platforms_paused_then_activate(client, two_clients, db):
    a, owner = two_clients["a"], headers(two_clients["a_owner"])
    for spec in (META_LEAD_SPEC, GOOGLE_SPEC):
        d = client.post(base(a) + "/campaigns", json=spec, headers=owner).json()
        assert d["problems"] == []
        pv = client.get(base(a) + f"/campaigns/{d['id']}/preview", headers=owner).json()
        assert pv["daily_budget"] == spec["daily_budget"] and pv["currency"] == "USD"
        assert pv["account"]["name"] and "Paused" in pv["starts_as"]
        p = client.post(base(a) + f"/campaigns/{d['id']}/publish", headers=owner).json()
        assert p["status"] == "paused" and p["provider_status"] == "PAUSED" and p["provider_campaign_id"]
        # Wrong confirmation is refused.
        bad = client.post(base(a) + f"/campaigns/{d['id']}/activate", json={"confirm_name": "nope", "acknowledge_spend": True}, headers=owner)
        assert bad.status_code == 400
        ok = client.post(base(a) + f"/campaigns/{d['id']}/activate",
                         json={"confirm_name": spec["name"], "acknowledge_spend": True}, headers=owner).json()
        assert ok["status"] == "active"
    actions = [e.action for e in db.query(AuditEvent).filter(AuditEvent.workspace_id == a.id)]
    assert actions.count("campaign.published_paused") == 2 and actions.count("campaign.activated") == 2


def test_retry_after_timeout_does_not_duplicate(client, two_clients):
    a, owner = two_clients["a"], headers(two_clients["a_owner"])
    d = client.post(base(a) + "/campaigns", json={**META_LEAD_SPEC, "name": "Timeout test"}, headers=owner).json()
    # The demo provider "creates" the campaign and then times out once.
    from app.database import SessionLocal
    from app.flashqc.models import CampaignDraft
    with SessionLocal() as s:
        row = s.get(CampaignDraft, d["id"])
        row.spec = {**row.spec, "simulate_timeout": True}
        s.commit()
        marker = "fq-" + row.idempotency_key[:12]
    first = client.post(base(a) + f"/campaigns/{d['id']}/publish", headers=owner).json()
    assert first["status"] == "publish_failed" and "timed out" in first["provider_error"]
    created_before = len(demo_provider._created)
    second = client.post(base(a) + f"/campaigns/{d['id']}/publish", headers=owner).json()
    assert second["status"] == "paused"
    assert second["provider_campaign_id"] == demo_provider._created[marker]["campaign_id"]
    assert len(demo_provider._created) == created_before  # nothing new was created
    # Publishing again is a no-op.
    assert client.post(base(a) + f"/campaigns/{d['id']}/publish", headers=owner).json()["provider_campaign_id"] == second["provider_campaign_id"]


def test_live_activation_blocked_by_default(client, two_clients, db, monkeypatch):
    from app.flashqc.models import AdConnection
    a, owner = two_clients["a"], headers(two_clients["a_owner"])
    d = client.post(base(a) + "/campaigns", json={**META_LEAD_SPEC, "name": "Live block"}, headers=owner).json()
    client.post(base(a) + f"/campaigns/{d['id']}/publish", headers=owner)
    conn = db.query(AdConnection).filter_by(workspace_id=a.id, provider="meta").first()
    conn.is_demo = False  # pretend it's a real account (provider stays simulated via FLASHQC_DEMO_MODE)
    db.commit()
    monkeypatch.delenv("FLASHQC_ALLOW_ACTIVATION", raising=False)
    r = client.post(base(a) + f"/campaigns/{d['id']}/activate", json={"confirm_name": "Live block", "acknowledge_spend": True}, headers=owner)
    assert r.status_code == 403 and "switched off" in r.json()["detail"]


def test_budget_increase_needs_owner_approval(client, two_clients, db):
    a, owner, editor = two_clients["a"], headers(two_clients["a_owner"]), headers(two_clients["a_editor"])
    d = client.post(base(a) + "/campaigns", json={**META_LEAD_SPEC, "name": "Budget"}, headers=editor).json()
    client.post(base(a) + f"/campaigns/{d['id']}/publish", headers=editor)
    down = client.post(base(a) + f"/campaigns/{d['id']}/budget", json={"daily_budget": 10}, headers=editor).json()
    assert down["applied"] is True
    up = client.post(base(a) + f"/campaigns/{d['id']}/budget", json={"daily_budget": 50}, headers=editor).json()
    assert up["applied"] is False
    assert client.post(base(a) + f"/approvals/{up['approval_id']}", json={"approve": True}, headers=editor).status_code == 403
    assert client.post(base(a) + f"/approvals/{up['approval_id']}", json={"approve": True}, headers=owner).json()["status"] == "approved"
    acts = {e.action for e in db.query(AuditEvent).filter(AuditEvent.workspace_id == a.id)}
    assert {"budget.decreased", "budget.increase_requested", "budget.increased"} <= acts


def test_validation_messages(client, two_clients):
    a, owner = two_clients["a"], headers(two_clients["a_owner"])
    r = client.post(base(a) + "/campaigns", json={**GOOGLE_SPEC, "headlines": ["x" * 31, "a", "b"]}, headers=owner)
    assert r.status_code == 422 and "30 characters" in r.text
    d = client.post(base(a) + "/campaigns", json={**GOOGLE_SPEC, "keywords": []}, headers=owner).json()
    assert "Add at least 3 keywords." in d["problems"]
    assert client.post(base(a) + f"/campaigns/{d['id']}/publish", headers=owner).status_code == 400


def _meta_sig(body: bytes, secret: str) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def test_meta_lead_webhook_and_crm_dedupe(client, two_clients, db, monkeypatch):
    a, owner = two_clients["a"], headers(two_clients["a_owner"])
    monkeypatch.setenv("FACEBOOK_APP_SECRET", "s3cret")
    from app.flashqc.models import AdConnection
    conn = db.query(AdConnection).filter_by(workspace_id=a.id, provider="meta").first()
    page = f"page-{a.id[:6]}"
    conn.page_ids = [page]
    db.commit()
    payload = json.dumps({"entry": [{"changes": [{"field": "leadgen", "value": {
        "leadgen_id": f"L-{a.id}", "page_id": page, "ad_id": "d-m-a1"}}]}]}).encode()
    url = "/api/v1/fq/webhooks/meta"
    assert client.post(url, content=payload, headers={"X-Hub-Signature-256": "sha256=bad"}).status_code == 401
    for _ in range(2):  # Meta may deliver twice
        assert client.post(url, content=payload, headers={"X-Hub-Signature-256": _meta_sig(payload, "s3cret")}).status_code == 200
    leads = db.query(Lead).filter_by(workspace_id=a.id).all()
    assert len(leads) == 1 and leads[0].campaign_id == "d-m-c1"
    key = client.post(base(a) + "/integrations/crm-key", headers=owner).json()["key"]
    from datetime import datetime, timedelta, timezone
    when = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
    ev = {"type": "sale.won", "external_id": "crm-77", "meta_leadgen_id": f"L-{a.id}", "value": 250,
          "currency": "USD", "occurred_at": when}
    assert client.post(f"/api/v1/fq/crm/{a.id}/events", json=ev, headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert client.post(f"/api/v1/fq/crm/{a.id}/events", json=ev, headers={"Authorization": f"Bearer {key}"}).status_code == 200
    db.expire_all()
    leads = db.query(Lead).filter_by(workspace_id=a.id).all()
    assert len(leads) == 1 and leads[0].qualified and leads[0].sale_value == Decimal("250")
    ov = client.get(base(a) + "/overview?days=30", headers=owner).json()
    assert ov["has_crm"] and ov["summary"]["crm_sales_value"] == 250


def test_crm_key_is_workspace_bound(client, two_clients):
    a, b = two_clients["a"], two_clients["b"]
    key = client.post(base(a) + "/integrations/crm-key", headers=headers(two_clients["a_owner"])).json()["key"]
    ev = {"type": "lead.created", "external_id": "z"}
    assert client.post(f"/api/v1/fq/crm/{b.id}/events", json=ev, headers={"Authorization": f"Bearer {key}"}).status_code == 401


def test_wacrm_signature(client, two_clients, db):
    a, owner = two_clients["a"], headers(two_clients["a_owner"])
    client.put(base(a) + "/integrations/wacrm", json={"signing_secret": "whsec_testsecret"}, headers=owner)
    body = json.dumps({"id": "1", "event": "conversation.created", "data": {"contact_id": "c-1"}}).encode()
    t = int(time.time())
    sig = hmac.new(b"whsec_testsecret", f"{t}.".encode() + body, hashlib.sha256).hexdigest()
    url = f"/api/v1/fq/webhooks/wacrm/{a.id}"
    assert client.post(url, content=body, headers={"X-Wacrm-Signature": f"t={t},v1=bad"}).status_code == 401
    assert client.post(url, content=body, headers={"X-Wacrm-Signature": f"t={t - 900},v1={sig}"}).status_code == 401
    assert client.post(url, content=body, headers={"X-Wacrm-Signature": f"t={t},v1={sig}"}).status_code == 200
    assert db.query(Lead).filter_by(workspace_id=a.id, dedupe_key="wacrm:c-1").count() == 1


def test_reports_and_csv(client, two_clients):
    a, viewer = two_clients["a"], headers(two_clients["a_viewer"])
    r = client.get(base(a) + "/reports?provider=meta&group=campaign&days=10", headers=viewer).json()
    assert r["account"]["currency"] == "USD" and r["account"]["timezone"] == "Asia/Jakarta"
    assert {"ID", "SG", "MY"} <= set(r["countries"])
    by_country = client.get(base(a) + "/reports?provider=meta&group=campaign&days=10&country=SG", headers=viewer).json()
    assert sum(x["spend"] for x in by_country["rows"]) < sum(x["spend"] for x in r["rows"])
    g = client.get(base(a) + "/reports?provider=google&group=country&days=10", headers=viewer).json()
    assert r["crm"]["connected"] is False and r["crm"]["sales_value"] is None
    csv = client.get(base(a) + "/reports.csv?provider=meta&group=ad&days=10", headers=viewer)
    assert csv.status_code == 200 and csv.text.splitlines()[0].startswith("ad,currency,spend")
    # Overview totals equal the sum of the provider rows (reconciliation).
    ov = client.get(base(a) + "/overview?days=10&provider=meta", headers=viewer).json()
    assert abs(ov["summary"]["spend"] - sum(x["spend"] for x in r["rows"])) < 0.01
    assert g["rows"] is not None


def test_mixed_currency_not_summed(client, db):
    from app.flashqc.models import AdConnection
    u = make_user(db)
    ws = make_workspace(db, {"owner": u})
    g = db.query(AdConnection).filter_by(workspace_id=ws.id, provider="google").first()
    g.currency = "IDR"
    db.commit()
    ov = client.get(base(ws) + "/overview?days=10", headers=headers(u)).json()
    assert ov["mixed_currencies"] and ov["summary"] is None and set(ov["summary_by_provider"]) == {"meta", "google"}


def test_invite_flow_local(client, two_clients):
    a, owner = two_clients["a"], headers(two_clients["a_owner"])
    import uuid
    email = f"New.Person.{uuid.uuid4().hex[:6]}@example.com"
    inv = client.post(base(a) + "/invites", json={"email": email, "role": "editor"}, headers=owner).json()
    assert inv["link"] and inv["emailed"] is False
    token = inv["link"].split("token=")[1]
    r = client.post("/api/v1/fq/invites/accept", json={"token": token, "password": "long-enough-pw"})
    assert r.status_code == 200 and r.json()["workspace_id"] == a.id
    assert client.post("/api/v1/fq/invites/accept", json={"token": token, "password": "long-enough-pw"}).status_code == 400
    members = client.get(base(a) + "/members", headers=owner).json()["members"]
    assert any(m["email"] == email.lower() and m["role"] == "editor" for m in members)


def test_last_owner_cannot_be_removed(client, two_clients):
    a, owner = two_clients["a"], headers(two_clients["a_owner"])
    mid = next(m["id"] for m in client.get(base(a) + "/members", headers=owner).json()["members"] if m["role"] == "owner")
    assert client.delete(base(a) + f"/members/{mid}", headers=owner).status_code == 400


def test_agency_admin_sees_all_clients(client, two_clients, db):
    admin = make_user(db, admin=True)
    rows = client.get("/api/v1/fq/agency/clients", headers=headers(admin)).json()
    ids = {r["id"] for r in rows}
    assert {two_clients["a"].id, two_clients["b"].id} <= ids
    assert client.get("/api/v1/fq/agency/clients", headers=headers(two_clients["a_owner"])).status_code == 403


def test_autopause_requires_opt_in_and_owner(client, two_clients):
    a = two_clients["a"]
    r = client.put(base(a) + "/automation", json={"auto_pause_enabled": True}, headers=headers(two_clients["a_editor"]))
    assert r.status_code == 403
    s = client.get(base(a) + "/automation", headers=headers(two_clients["a_viewer"])).json()
    assert s["auto_pause_enabled"] is False
    assert client.put(base(a) + "/automation", json={"min_days": 1}, headers=headers(two_clients["a_owner"])).status_code == 422


# ---- pure functions ----------------------------------------------------------------
def _ad(name, spend, imps, leads, q=0):
    return M.AdStats("meta", "c", "c", name, name, Decimal(spend), imps, 0, Decimal(leads), q)


def test_classify_thresholds_and_reasons():
    th = M.Thresholds()
    ads = M.classify([_ad("small", 10, 100, 1), _ad("good", 200, 5000, 20), _ad("bad", 200, 5000, 4),
                      _ad("mid", 200, 5000, 10), _ad("zero", 400, 9000, 0)], "leads", False, th, "USD")
    s = {a.ad_id: a for a in ads}
    assert s["small"].status == "Collecting data" and "spend USD 10.00 of USD 50.00" in s["small"].reason
    assert s["good"].status == "Working" and "better" in s["good"].reason
    assert s["bad"].status == "Not working"
    assert s["zero"].status == "Not working" and "no results" in s["zero"].reason
    assert ads[0].status == "Working"


def test_cpql_used_when_crm_present():
    ads = M.classify([_ad("a", 300, 5000, 30, q=10), _ad("b", 300, 5000, 60, q=3)], "leads", True, M.Thresholds())
    assert all(a.metric_name == "Cost per qualified lead" for a in ads)
    assert {a.ad_id: a.status for a in ads}["a"] == "Working"


def test_roi_and_summary_guards():
    assert M.roi(None, Decimal(100), Decimal(10)) is None
    assert M.roi(Decimal(300), Decimal(100), None) is None
    assert M.roi(Decimal(300), Decimal(100), Decimal(50)) == Decimal("100.0")
    s = M.summary(M.totals([{"spend": 10, "clicks": 0}]), None, None)
    assert s["cpc"] is None and s["roas"] is None


def test_redaction():
    assert "EAAB" not in redact_text("failed GET ?access_token=EAABwzLixnjYBAKZCxyz123456789012345")
    assert redact({"refresh_token": "1//abc", "nested": {"client_secret": "x"}, "ok": 1}) == {
        "refresh_token": "[redacted]", "nested": {"client_secret": "[redacted]"}, "ok": 1}
