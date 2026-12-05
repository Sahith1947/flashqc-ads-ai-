"""Website reading, business profiles, category benchmarks and insights."""
import asyncio

import httpx
import pytest

from app.flashqc import categories, insights, profile, website
from app.flashqc.models import AdConnection, BusinessProfile, CategoryBenchmark
from tests.flashqc.conftest import headers, make_user, make_workspace

SITE = """<html lang="en"><head><title>Glow Studio | Beauty salon in Kuala Lumpur</title>
<meta name="description" content="Facials, lashes and nails in KL.">
<script type="application/ld+json">{"@type":"BeautySalon","name":"Glow Studio",
"address":{"addressLocality":"Kuala Lumpur","addressCountry":"Malaysia"}}</script></head>
<body><a href="/services">Services</a><a href="https://wa.me/60123">WhatsApp</a>
<h1>Look your best</h1><h2>Signature facial</h2><h2>Lash lift</h2><h2>Contact us</h2>
<p>20% off your first facial this month.</p><img src="https://cdn.glow.test/facial.jpg"><img src="/logo.png"></body></html>"""
SERVICES = "<html><body><h2>Gel nails</h2><p>Nails from RM 60.</p></body></html>"


async def fake_fetch(url):
    if url.rstrip("/").endswith("/services"):
        return url, SERVICES
    return url, SITE


# ------------------------------------------------------------ classifier

def test_classifier_uses_whole_words():
    assert categories.classify("We take care of skin, scars and facials", "Beauty salon")[0] == "beauty"
    assert categories.classify("Used cars and test drives", "Auto dealer")[0] == "automotive"
    assert categories.classify("nothing useful here")[0] == "other"
    assert categories.classify("Our orthodontist fits braces", "Dental")[0] == "dental"


# ----------------------------------------------------------- safe fetching

@pytest.mark.parametrize("bad", ["ftp://x.com", "http://localhost", "https://a.com:8080", "https://user:pw@a.com"])
def test_rejects_unsafe_urls(bad):
    with pytest.raises(website.FetchError):
        website._public_ip(website.urlsplit(website.normalise_url(bad)).hostname, 443)


@pytest.mark.parametrize("ip", ["10.0.0.5", "127.0.0.1", "169.254.169.254", "192.168.1.1", "::1", "fc00::1"])
def test_rejects_private_addresses(monkeypatch, ip):
    monkeypatch.setattr(website.socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", (ip, 443))])
    with pytest.raises(website.FetchError, match="private"):
        website._public_ip("evil.test", 443)


def test_redirect_to_private_network_is_refused(monkeypatch):
    def resolve(host, port):
        if host == "internal.test":
            raise website.FetchError("That address points to a private network, so we can't read it.")
        return "93.184.216.34"
    monkeypatch.setattr(website, "_public_ip", resolve)
    seen = []

    def handler(req):
        seen.append(req)
        return httpx.Response(302, headers={"location": "http://internal.test/admin"})
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    with pytest.raises(website.FetchError, match="private"):
        asyncio.run(website.fetch_html("https://shop.test/", client=client))
    # connected to the checked IP, with the real host name kept for the server
    assert seen[0].url.host == "93.184.216.34" and seen[0].headers["host"] == "shop.test"


def test_non_html_and_oversize(monkeypatch):
    monkeypatch.setattr(website, "_public_ip", lambda h, p: "93.184.216.34")
    pdf = httpx.AsyncClient(transport=httpx.MockTransport(
        lambda r: httpx.Response(200, headers={"content-type": "application/pdf"}, content=b"%PDF")))
    with pytest.raises(website.FetchError, match="isn't a web page"):
        asyncio.run(website.fetch_html("https://a.test/", client=pdf))
    big = httpx.AsyncClient(transport=httpx.MockTransport(
        lambda r: httpx.Response(200, headers={"content-type": "text/html"}, content=b"a" * (website.MAX_BYTES + 5000))))
    _, html = asyncio.run(website.fetch_html("https://a.test/", client=big))
    assert len(html) == website.MAX_BYTES


# --------------------------------------------------------------- profile

def test_scan_builds_and_stores_profile(client, db, monkeypatch):
    monkeypatch.setattr(profile, "fetch_html", fake_fetch)
    owner, viewer = make_user(db), make_user(db)
    ws = make_workspace(db, {"owner": owner, "viewer": viewer}, sync=False)
    ws.is_demo = False
    db.commit()
    url = f"/api/v1/fq/workspaces/{ws.id}/profile/scan"
    assert client.post(url, json={"url": "glow.test"}, headers=headers(viewer)).status_code == 403
    r = client.post(url, json={"url": "glow.test"}, headers=headers(owner))
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["status"] == "ready" and p["name"] == "Glow Studio" and p["category"] == "beauty"
    assert "Gel nails" in p["services"] and "Signature facial" in p["services"]  # read the linked page too
    assert p["offers"][0].startswith("20% off")
    assert "Kuala Lumpur" in p["locations"] and p["contact"]["whatsapp"].startswith("https://wa.me")
    assert p["images"] == ["https://cdn.glow.test/facial.jpg"]  # logo skipped
    s = p["suggestions"]
    assert len(s["copy"]) == 3 and s["budget"]["currency"] == "USD" and s["budget"]["basis"] == "starter"
    assert s["form_questions"] and s["special_ad_category"] is None
    stored = db.query(BusinessProfile).filter_by(workspace_id=ws.id).one()
    assert stored.page_text and "Look your best" in stored.page_text


def test_scan_failure_is_readable_and_keeps_data(client, db, monkeypatch):
    async def broken(url):
        raise website.FetchError("We couldn't connect to that website.")
    monkeypatch.setattr(profile, "fetch_html", broken)
    owner = make_user(db)
    ws = make_workspace(db, {"owner": owner}, connect=False)
    ws.is_demo = False
    db.commit()
    r = client.post(f"/api/v1/fq/workspaces/{ws.id}/profile/scan", json={"url": "down.test"}, headers=headers(owner))
    assert r.json()["status"] == "failed" and "couldn't connect" in r.json()["scan_error"]


def test_pasted_text_and_user_category_wins(client, db):
    owner = make_user(db)
    ws = make_workspace(db, {"owner": owner}, connect=False)
    base = f"/api/v1/fq/workspaces/{ws.id}/profile"
    h = headers(owner)
    r = client.put(base, json={"category": "real_estate", "name": "Harbour Homes"}, headers=h).json()
    assert r["category_source"] == "user"
    assert r["suggestions"]["special_ad_category"] == "HOUSING"
    assert any("special category" in c["text"] for c in r["suggestions"]["checks"])
    text = "Harbour Homes. We are a dental clinic offering teeth whitening and braces to families downtown."
    r = client.post(base + "/scan", json={"text": text}, headers=h).json()
    assert r["status"] == "ready" and r["category"] == "real_estate"  # the client's choice isn't overridden
    assert client.put(base, json={"category": "nope"}, headers=h).status_code == 400


def test_demo_workspace_only_reads_sample_sites(client, db):
    owner = make_user(db)
    ws = make_workspace(db, {"owner": owner}, connect=False)
    base = f"/api/v1/fq/workspaces/{ws.id}/profile/scan"
    r = client.post(base, json={"url": "https://real-business.com"}, headers=headers(owner)).json()
    assert r["status"] == "failed" and "example.com" in r["scan_error"]


# ------------------------------------------------------------ benchmarks

def _with_category(db, cat, n, demo=True):
    out = []
    for i in range(n):
        ws = make_workspace(db, {"owner": make_user(db)}, sync=False)
        ws.is_demo = demo
        for c in db.query(AdConnection).filter_by(workspace_id=ws.id, provider="meta"):
            c.external_account_id = f"act_9{i:08d}"
        db.add(BusinessProfile(workspace_id=ws.id, category=cat, status="ready", services=[], audiences=[], offers=[],
                               locations=[], keywords=[], images=[], contact={}, suggestions={}))
        db.commit()
        out.append(ws)
    return out


def _sync(db, ws_list):
    from app.flashqc.service import sync_connection
    for ws in ws_list:
        for c in db.query(AdConnection).filter_by(workspace_id=ws.id).all():
            asyncio.run(sync_connection(db, c, days=31))


def test_benchmark_needs_three_workspaces(db):
    import uuid
    cat = f"test-{uuid.uuid4().hex[:8]}"  # unique, so earlier runs on a reused DB don't count
    two = _with_category(db, cat, 2)
    _sync(db, two)
    insights.refresh_benchmarks(db)
    assert db.query(CategoryBenchmark).filter_by(category=cat).count() == 0
    third = _with_category(db, cat, 1)
    _sync(db, third)
    insights.refresh_benchmarks(db)
    b = db.query(CategoryBenchmark).filter_by(category=cat, provider="meta", is_demo=True).one()
    assert b.workspaces >= 3 and b.metrics["cpl"]["p25"] <= b.metrics["cpl"]["median"] <= b.metrics["cpl"]["p75"]
    # demo data never feeds a real benchmark
    assert db.query(CategoryBenchmark).filter_by(category=cat, is_demo=False).count() == 0


def test_insights_endpoint_and_isolation(client, two_clients, db):
    a, b = two_clients["a"], two_clients["b"]
    r = client.get(f"/api/v1/fq/workspaces/{a.id}/insights?explain=true", headers=headers(two_clients["a_viewer"]))
    assert r.status_code == 200
    body = r.json()
    assert isinstance(body["items"], list) and body["summary"] and body["summary_source"] == "rules"
    assert client.get(f"/api/v1/fq/workspaces/{a.id}/insights", headers=headers(two_clients["b_owner"])).status_code == 404
    assert client.get(f"/api/v1/fq/workspaces/{a.id}/profile", headers=headers(two_clients["b_owner"])).status_code == 404


def test_special_category_forces_adult_targeting():
    from app.flashqc.providers.meta import MetaProvider
    calls = []

    async def fake_call(self, method, path, token, params=None):
        calls.append((method, path, params or {}))
        if path.endswith("/campaigns") and method == "POST":
            return {"id": "c1"}
        if path.endswith("/adsets") and method == "POST":
            return {"id": "s1"}
        if method == "POST":
            return {"id": "x1"}
        return {"data": []}

    async def no_marker(self, creds, marker):
        return None
    p = MetaProvider()
    p._call = fake_call.__get__(p)
    p.find_campaign_by_marker = no_marker.__get__(p)
    from app.flashqc.providers.base import Credentials
    spec = {"name": "Homes", "currency": "USD", "daily_budget": 20, "special_ad_categories": ["HOUSING"], "age_min": 30,
            "page_id": "p1", "lead_form_id": "f1", "primary_text": "t", "headline": "h", "image_url": "https://a/b.jpg",
            "locations": [{"id": "SG", "name": "Singapore", "type": "country", "country_code": "SG"}]}
    asyncio.run(p.create_paused_campaign(Credentials("tok", None, "act_1"), spec, "fq-abc"))
    camp = next(c for c in calls if c[1].endswith("/campaigns") and c[0] == "POST")[2]
    adset = next(c for c in calls if c[1].endswith("/adsets") and c[0] == "POST")[2]
    assert camp["special_ad_category_country"] == ["SG"] and camp["status"] == "PAUSED"
    assert adset["targeting"]["age_min"] == 18


def test_template_drafts_differ_and_fit_limits():
    p = BusinessProfile(name="Glow Studio", services=["Signature facial", "Lash lift"], offers=["20% off your first facial this month."],
                        locations=["Kuala Lumpur"], summary="Facials and lashes.", category="beauty")
    drafts = profile._template_copy(p, categories.get("beauty"))
    assert len({d["primary_text"] for d in drafts}) == 3 and len({d["headline"] for d in drafts}) == 3
    assert all(len(d["headline"]) <= 40 and len(d["primary_text"]) <= 301 for d in drafts)
    assert profile._fit("Free orthodontic consultation for new patients this month", 40) == "Free orthodontic consultation"


def test_create_lead_form(client, two_clients):
    from app.flashqc.api.campaigns import meta_questions
    assert meta_questions(["Full name", "Phone number", "Which treatment?"]) == [
        {"type": "FULL_NAME"}, {"type": "PHONE"}, {"type": "CUSTOM", "label": "Which treatment?", "key": "q3"}]
    a = two_clients["a"]
    url = f"/api/v1/fq/workspaces/{a.id}/meta/pages/demo-page-1/forms"
    body = {"name": "Check-up form", "questions": ["Full name", "Phone number"], "privacy_url": "https://glow.test/privacy"}
    assert client.post(url, json=body, headers=headers(two_clients["a_viewer"])).status_code == 403
    r = client.post(url, json=body, headers=headers(two_clients["a_editor"]))
    assert r.status_code == 201
    forms = client.get(url, headers=headers(two_clients["a_editor"])).json()
    assert r.json()["id"] in [f["id"] for f in forms]
