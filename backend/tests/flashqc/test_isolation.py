"""Two client workspaces must never see or change each other's data."""
import re

from app.main import app
from tests.flashqc.conftest import headers

META_LEAD_SPEC = {
    "provider": "meta", "name": "Spring leads", "goal": "leads", "offer": "Free consultation",
    "daily_budget": 20, "locations": [{"id": "ID", "name": "Indonesia", "type": "country", "country_code": "ID"}],
    "page_id": "demo-page-1", "lead_form_id": "demo-form-1", "primary_text": "Book a free consultation",
    "headline": "Free consultation", "image_url": "https://example.com/a.png",
}


def _workspace_routes():
    for r in app.routes:
        path = getattr(r, "path", "")
        if path.startswith("/api/v1/fq/workspaces/{workspace_id}"):
            for m in r.methods - {"HEAD", "OPTIONS"}:
                yield m, path


def test_every_workspace_route_hides_other_clients(client, two_clients):
    a, b_owner = two_clients["a"], two_clients["b_owner"]
    # Give workspace A a draft so id-based routes have a real target.
    draft = client.post(f"/api/v1/fq/workspaces/{a.id}/campaigns", json=META_LEAD_SPEC,
                        headers=headers(two_clients["a_owner"])).json()["id"]
    routes = list(_workspace_routes())
    assert len(routes) > 30
    leaked = []
    for method, path in routes:
        url = path.replace("{workspace_id}", a.id)
        url = re.sub(r"\{(draft_id|invite_id|member_id|approval_id|rec_id)\}", draft, url)
        url = re.sub(r"\{provider\}", "meta", url)
        url = re.sub(r"\{page_id\}", "demo-page-1", url)
        r = client.request(method, url, headers=headers(b_owner), json={},
                           params={"provider": "meta", "q": "Indo"})
        # 404 for everything: the workspace looks like it doesn't exist.
        # (422 only where the body fails validation before access is resolved,
        # which never touches workspace data.)
        if r.status_code not in (404, 422) or r.status_code == 422 and method == "GET":
            leaked.append((method, path, r.status_code))
    assert leaked == []


def test_cross_workspace_ids_are_not_reachable(client, two_clients):
    a, b = two_clients["a"], two_clients["b"]
    draft = client.post(f"/api/v1/fq/workspaces/{a.id}/campaigns", json=META_LEAD_SPEC,
                        headers=headers(two_clients["a_owner"])).json()["id"]
    # B's owner uses their OWN workspace id with A's draft id.
    hb = headers(two_clients["b_owner"])
    assert client.get(f"/api/v1/fq/workspaces/{b.id}/campaigns/{draft}/preview", headers=hb).status_code == 404
    assert client.post(f"/api/v1/fq/workspaces/{b.id}/campaigns/{draft}/publish", headers=hb).status_code == 404


def test_data_is_scoped(client, two_clients, db):
    from app.flashqc.models import DailyInsight
    a, b = two_clients["a"], two_clients["b"]
    ha, hb = headers(two_clients["a_owner"]), headers(two_clients["b_owner"])
    spend_a = client.get(f"/api/v1/fq/workspaces/{a.id}/overview?days=10", headers=ha).json()["summary"]["spend"]
    # Delete B's rows: A's numbers must not change, proving no cross-counting.
    db.query(DailyInsight).filter(DailyInsight.workspace_id == b.id).delete()
    db.commit()
    assert client.get(f"/api/v1/fq/workspaces/{a.id}/overview?days=10", headers=ha).json()["summary"]["spend"] == spend_a
    assert client.get(f"/api/v1/fq/workspaces/{b.id}/overview?days=10", headers=hb).json()["summary"]["spend"] == 0
    me = client.get("/api/v1/fq/me", headers=hb).json()
    assert [w["id"] for w in me["workspaces"]] == [b.id]


def test_unauthenticated_is_rejected(client, two_clients):
    assert client.get(f"/api/v1/fq/workspaces/{two_clients['a'].id}/overview").status_code == 401
