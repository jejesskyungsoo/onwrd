from decimal import Decimal

from .test_onwrd import R, action, create, edit, master, ok, order


def test_commercial_hard_requirements_verified_mapping_and_customer_analytics(client):
    refs = master(client, "QA-COMMERCIAL", uses_siinas=False)
    sector = create(client, "industry_sectors", code="QA-COMM", name="Sektor QA")
    customer = ok(client.get(R + "customers/" + str(refs[2])))["item"]
    edit(client, "customers", customer, sector_id=sector["id"])
    rule = create(client, "service_eligibility", service_id=refs[1], sector_id=sector["id"],
                  stage="operasi_komersial", decision="layak", authorization_ref="QA otorisasi")
    values = dict(customer_id=refs[2], rule_id=rule["id"], status="terkualifikasi",
                  need_confirmed=True, resources_confirmed=True, evidence="QA")
    assert client.post(R + "customer_service_reviews", json=values).status_code == 422
    create(client, "customer_service_reviews", **values, conflict_cleared=True, estimated_value=1000)
    path = f"/api/intelligence/customers/{refs[2]}/service-matrix"
    item = ok(client.get(path))[0]
    assert item["review_status"] == "terkualifikasi" and Decimal(item["score"]) == 65

    site = create(client, "customer_sites", customer_id=refs[2], name="Geo QA", latitude=-7, longitude=110,
                  geo_status="tervalidasi", province="Jawa Tengah", source_ref="Bukti QA")
    create(client, "customer_sites", customer_id=refs[2], name="Belum Geo QA")
    tracked = order(client, refs, "GEO", site_id=site["id"])
    for idx, year in enumerate((2025, 2026)):
        actual = create(client, "revenue_actuals", portfolio_id=refs[0], order_id=tracked["id"],
                        reference="QA-ANALYTICS-" + str(idx), recognized_on=f"{year}-01-05", amount=(idx + 1) * 100,
                        evidence="Jurnal QA")
        action(client, "revenue_actuals", actual, "recognize")
    analytics = ok(client.get("/api/intelligence/customer-analytics", params={"year": 2026}))
    assert Decimal(analytics["continuity"]) == 100 and analytics["cohorts"]["berlanjut"] == 1
    market = ok(client.get("/api/intelligence/market-map"))
    assert market["verified"] == 1 and market["total_sites"] == 2
    assert market["points"][0]["id"] == site["id"] and Decimal(market["points"][0]["share"]) == 100
    assert market["market_share"] is None


def test_pipeline_aging_and_service_totals_count_only_open_opportunities(client):
    from datetime import timedelta

    from onwrd.common import local_today
    from onwrd.db import transaction
    from onwrd.schema import prospect, utcnow

    refs = master(client, "QA-AGING", uses_siinas=False)
    data = dict(customer_id=refs[2], service_id=refs[1], amount=500, probability=40, probability_basis="Asumsi QA")
    opened = create(client, "prospects", title="Peluang terbuka QA", status="terkualifikasi",
                    follow_up_on=(local_today() - timedelta(days=2)).isoformat(), **data)
    create(client, "prospects", title="Peluang menang QA", status="menang", **data)
    with transaction() as conn:
        conn.execute(prospect.update().where(prospect.c.id == opened["id"]).values(
            created_at=utcnow() - timedelta(days=45),
        ))
    report = ok(client.get("/api/intelligence/pipeline"))
    assert report["open"] == report["overdue"] == 1
    assert [band["count"] for band in report["aging"]] == [0, 1, 0, 0]
    (service,) = report["services"]
    assert service["id"] == refs[1] and service["count"] == 1
    assert Decimal(service["estimated"]) == 500 and Decimal(service["weighted"]) == 200
