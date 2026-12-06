from datetime import timedelta

from onwrd.common import local_today

from .conftest import TEST_PASSWORD
from .test_onwrd import A, R, access, create, edit, master, ok, order


def test_action_refresh_deduplicates_and_requires_resolution(client):
    refs = master(client, "QA-ACTIONS", uses_siinas=False)
    day = local_today()
    tracked = order(client, refs, "DUE", target_on=(day + timedelta(days=2)).isoformat())
    create(client, "certificates", order_id=tracked["id"], number="EXPIRY-QA",
           issued_on=(day - timedelta(days=30)).isoformat(), expires_on=(day + timedelta(days=5)).isoformat())
    first = ok(client.post("/api/intelligence/action-center/refresh"))
    second = ok(client.post("/api/intelligence/action-center/refresh"))
    assert first["created"] == 2 and second["created"] == 0
    rows = ok(client.get(R + "action_items"))["items"]
    assert {row["alert_type"] for row in rows} == {"deadline", "certificate_expiry"}
    assert client.patch(R + f"action_items/{rows[0]['id']}",
                        json={"version": rows[0]["version"], "status": "selesai"}).status_code == 422
    resolved = edit(client, "action_items", rows[0], status="selesai", resolution="Tindak lanjut QA")
    assert resolved["resolution"] == "Tindak lanjut QA"
    report = ok(client.get("/api/intelligence/data-quality"))
    assert report["checks"]["orders_without_site"] == 1


def test_minimum_viewer_permissions_resource_policy_and_action_denial(client):
    account = create(client, "users", username="qa-minimum", name="Viewer QA", password=TEST_PASSWORD)
    assert account["role"] == "viewer"
    refs = master(client, "QA-RESTRICTED", uses_siinas=False)
    order(client, refs, "SECURE")
    create(client, "customer_sites", customer_id=refs[2], name="Site privat QA")
    create(client, "role_policies", role="manager", resource_name="revenue_actuals", deny_read=True)
    for name in ("orders", "customer_sites"):
        create(client, "role_policies", role="bd", resource_name=name, deny_read=True)
    create(client, "role_policies", role="coordinator", resource_name="action_items", deny_write=True)
    access(client, "qa-minimum")
    assert client.get(R + "customers").status_code == 403
    assert client.get(A + "dashboard").status_code == 403
    assert client.post("/api/intelligence/action-center/refresh").status_code == 403
    assert ok(client.get(R + "portfolios"))["total"] == 5
    access(client, "manager")
    assert client.get(A + "revenue").status_code == 403
    assert "financial" not in ok(client.get(A + "dashboard"))
    assert "revenue_actuals" not in ok(client.get(R + "meta"))["resources"]
    assert "role_policy" not in ok(client.get("/api/auth/me"))
    access(client, "coordinator")
    assert client.post("/api/intelligence/action-center/refresh").status_code == 403
    access(client, "bd")
    profile = ok(client.get(f"/api/intelligence/customers/{refs[2]}/profile"))
    assert profile["order_count"] == 0
    assert profile["orders"] == profile["sites"] == profile["services"] == []
