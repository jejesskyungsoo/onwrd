from datetime import timedelta

from onwrd.common import local_today

from .test_onwrd import R, access, action, create, edit, master, ok, order


def test_certificate_renewal_uses_one_opportunity_and_existing_erp(client):
    refs = master(client, "QA-RENEWAL", uses_siinas=False)
    initial = order(client, refs, "RENEW-OLD")
    existing = order(client, refs, "RENEW-ERP")
    now = local_today()
    cert = create(client, "certificates", order_id=initial["id"], number="CERT-QA-OLD",
                  issued_on=(now - timedelta(days=100)).isoformat(),
                  expires_on=(now + timedelta(days=7)).isoformat())
    panel = ok(client.get("/api/intelligence/certificate-calendar"))
    assert panel["items"][0]["status"] == "mendesak"
    assert panel["items"][0]["days_to_expiry"] == 7
    endpoint = f"/api/intelligence/certificates/{cert['id']}/renewal"
    created = ok(client.post(endpoint, json={}), 201)
    again = ok(client.post(endpoint, json={}), 201)
    assert not created["existing"] and again["existing"] and created["id"] == again["id"]
    assert ok(client.get(R + "prospects"))["total"] == 1
    prospect = ok(client.get(R + "prospects/" + str(created["id"])))["item"]
    prospect = edit(client, "prospects", prospect, status="menang")
    converted = action(client, "prospects", prospect, "convert", erp_no=existing["erp_no"])
    assert converted["converted_order_id"] == existing["id"]
    assert ok(client.get(R + "orders"))["total"] == 2
    newer = create(client, "certificates", order_id=existing["id"], number="CERT-QA-NEW",
                   issued_on=now.isoformat(), validity="tanpa_masa_berlaku", previous_id=cert["id"])
    edit(client, "prospects", converted, renewed_certificate_id=newer["id"])
    profile = ok(client.get(f"/api/intelligence/customers/{refs[2]}/profile"))
    assert profile["order_count"] == 2 and len(profile["certificates"]) == 2
    assert profile["opportunities"][0]["source_kind"] == "renewal"
    access(client, "pic")
    assert client.post(endpoint, json={}).status_code == 403
    restricted = ok(client.get(f"/api/intelligence/customers/{refs[2]}/profile"))
    assert "source_revenue" not in restricted
