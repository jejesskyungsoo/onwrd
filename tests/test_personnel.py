from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier

from fastapi.testclient import TestClient

from onwrd.app import app
from tests.test_onwrd import R, access, action, create, edit, master, ok, order


def member(person, role="PIC", **values):
    return {"employee_id": person["id"], "role": role, **values}


def people(api):
    return {row["id"]: row for row in ok(api.get("/api/personnel/workload"))["people"]}


def slots(api, record):
    return ok(api.get(f"{R}orders/{record['id']}"))["team"]


def recommendations(api, service_id, **scope):
    return ok(api.post("/api/personnel/recommendations", json={"service_id": service_id, **scope}))


def test_ranking_relevance_competence_capacity_and_missing_data(client):
    refs = master(client)
    service_id = refs[1]
    low = create(client, "employees", name="Personel sesuai")
    high = create(client, "employees", name="Personel padat", workload_capacity="2")
    unrelated = create(client, "employees", name="Personel kompetensi lain")
    unknown = create(client, "employees", name="Personel tanpa bukti")
    typo = create(client, "employees", name="Personel bukti tidak lengkap")
    for person in (low, high):
        create(client, "competencies", employee_id=person["id"], name="Inspeksi mesin", issued_on="2021-01-01")
    create(client, "competencies", employee_id=unrelated["id"], name="Inspeksi pangan", issued_on="2021-01-01")
    create(client, "competencies", employee_id=typo["id"], name="Inspeksi mesin")
    kind = create(client, "work_catalog", service_id=service_id, kind="jenis pekerjaan", name="Uji motor")
    main = create(client, "work_catalog", service_id=service_id, kind="produk", name="Motor A", group_name="Motor")
    related = create(client, "work_catalog", service_id=service_id, kind="produk", name="Motor B", group_name="Motor")
    create(client, "service_requirements", service_id=service_id, work_type_id=kind["id"],
           catalog_product_id=main["id"], assignment_role="PIC", name="Inspeksi mesin", certificate_required=False)
    create(client, "service_requirements", service_id=service_id, work_type_id=kind["id"],
           catalog_product_id=main["id"], assignment_role="Assessor", name="Sertifikat auditor")
    for i, staff in enumerate((low, high, high, high), 1):
        prior = order(client, refs, f"h{i}", work_type_id=kind["id"],
                      catalog_product_id=(related if staff is low else main)["id"], team=[member(staff)])
        edit(client, "orders", prior, status="selesai")
    order(client, refs, "padat", complexity="kompleks", team=[member(high)])

    ranking = recommendations(client, service_id, work_type_id=kind["id"], catalog_product_id=main["id"])
    pic = ranking["roles"]["PIC"]
    by_id = {row["id"]: row for row in pic}
    assert pic[0]["id"] == low["id"] and pic[0]["priority"] == "Prioritas utama"
    assert pic[0]["experience"] == 1 and pic[0]["product_fit"] == "Sebagian"
    assert by_id[high["id"]]["experience"] == 3 and by_id[high["id"]]["product_fit"] == "Sesuai"
    assert by_id[high["id"]]["load"]["status"] == "Tinggi" and by_id[high["id"]]["warnings"]
    assert by_id[high["id"]]["priority"] == by_id[unrelated["id"]]["priority"] == "Alternatif"
    assert by_id[unrelated["id"]]["competence"]["status"] == "tidak sesuai"
    assert by_id[unknown["id"]]["score"] is None and by_id[typo["id"]]["score"] is None
    assert all(row["priority"] == "Alternatif" for row in ranking["roles"]["Assessor"])
    assert ranking["weights"] == {"availability": 40, "experience": 35, "competence": 25}
    preview = recommendations(client, service_id, work_type_id=kind["id"], catalog_product_id=main["id"],
                              complexity="kompleks", team=[member(low), member(high)])
    assert Decimal(preview["roles"]["PIC"][0]["projected_weight"]) == Decimal("1.5")
    assert not any(row["active_orders"] for row in people(client).values() if row["id"] != high["id"])


def test_order_requirements_use_all_catalog_products_and_gate_st(client):
    refs = master(client)
    service_id = refs[1]
    person = create(client, "employees", name="Personel syarat order")
    hand = create(client, "work_catalog", service_id=service_id, kind="produk", name="Katup A")
    create(client, "work_catalog", service_id=service_id, kind="produk", name="Katup B")
    other = create(client, "work_catalog", service_id=service_id, kind="produk", name="Katup C")
    create(client, "service_requirements", service_id=service_id, catalog_product_id=other["id"],
           assignment_role="PIC", name="Uji katup C", certificate_required=False)
    create(client, "competencies", employee_id=person["id"], name="Uji katup C", issued_on="2020-01-01")
    done = order(client, refs, "hist-syarat", team=[member(person)], products=[{"name": "Katup A"}])
    edit(client, "orders", done, status="selesai")
    single_product = recommendations(client, service_id, catalog_product_id=hand["id"])
    assert single_product["roles"]["PIC"][0]["product_fit"] == "Sesuai"
    extra = {"name": "Verifikasi lokasi", "assignment_role": "PIC", "certificate_required": False}
    work = order(client, refs, "syarat", catalog_product_id=hand["id"],
                 products=[{"name": "Katup B"}, {"name": "Katup C"}], competency_requirements=[extra])
    detail = ok(client.get(f"{R}orders/{work['id']}"))
    assert detail["competency_requirements"] == [extra]
    ranking = recommendations(client, service_id, order_id=work["id"], catalog_product_id=hand["id"])
    assert not ranking["unmapped_products"]
    assert {item["name"] for item in ranking["requirements"]["PIC"]} == {"Verifikasi lokasi", "Uji katup C"}
    assert not ranking["requirements"]["Assessor"]
    assert ranking["roles"]["PIC"][0]["competence"]["missing"] == ["Verifikasi lokasi"]
    assert ranking["roles"]["PIC"][0]["product_fit"] == "Sebagian"
    unmatched = recommendations(client, service_id, catalog_product_id=other["id"], product_names=["Katup baru"])
    assert unmatched["unmapped_products"] == ["Katup baru"]
    assert unmatched["roles"]["PIC"][0]["priority"] == "Alternatif"

    st = create(client, "assignments", order_id=work["id"], employee_id=person["id"], assignment_role="PIC",
                start_on="2026-06-01", end_on="2026-06-02")
    assert client.post(f"{R}assignments/{st['id']}/actions/approve", json={"version": st["version"]}).status_code == 409
    work = edit(client, "orders", work, competency_requirements=[])
    assert ok(client.get(f"{R}orders/{work['id']}"))["competency_requirements"] == []
    assert action(client, "assignments", st, "approve")["status"] == "disetujui"
    rejected = client.patch(f"{R}orders/{work['id']}", json={
        "version": work["version"], "competency_requirements": [extra, dict(extra, name="verifikasi lokasi")],
    })
    assert rejected.status_code == 422

    period = {"from": "2026-06-01", "to": "2026-06-02"}
    assert ok(client.get("/api/intelligence/capacity", params=period))["coverage"]["matched"] == 1
    edit(client, "orders", work, competency_requirements=[extra])
    assert ok(client.get("/api/intelligence/capacity", params=period))["coverage"]["matched"] == 0


def test_siinas_order_lookup_and_creation_exclude_non_tkdn(client):
    tkdn = master(client, "PIK-TKDN")
    other = master(client, "INSPEKSI-QA", uses_siinas=False)
    permitted = order(client, tkdn, "tkdn")
    ordinary = order(client, other, "non-tkdn")
    assert ok(client.get(f"/api/orders/{permitted['id']}/context"))["uses_siinas"]
    assert not ok(client.get(f"{R}orders/{ordinary['id']}"))["uses_siinas"]
    assert [item["id"] for item in ok(client.get(R + "applications/lookup/order_id"))] == [permitted["id"]]
    assert client.post(R + "applications", json={
        "order_id": ordinary["id"], "number": "QA-SIINAS", "regulator_status": "Masuk",
    }).status_code == 422
    create(client, "applications", order_id=permitted["id"], number="QA-SIINAS", regulator_status="Masuk")
    assert client.post(R + "services", json={
        "code": "QA-NON-TKDN", "name": "Uji biasa", "portfolio_id": other[0], "requires_application": True,
    }).status_code == 422


def test_team_lifecycle_st_dedup_and_compatible_pic(client):
    refs = master(client)
    p1, p2, a1, a2, replacement = [create(client, "employees", name=f"Personel tim {i}") for i in range(5)]
    base = [member(p1), member(p2), member(a1, "Assessor"), member(a2, "Assessor")]
    work = order(client, refs, "multi", team=base)
    assert work["pic_id"] == p1["id"] and len(slots(client, work)) == 4
    secondary = ok(client.get("/api/project-progress", params={"pic_id": p2["id"]}))
    assert secondary["total"] == 1 and secondary["items"][0]["id"] == work["id"]
    assert sum(Decimal(row["active_weight"]) for row in people(client).values()) == 2
    assert Decimal(people(client)[a2["id"]]["active_weight"]) == Decimal("0.5")

    st = create(client, "assignments", order_id=work["id"], employee_id=a2["id"], assignment_role="assessor",
                start_on="2026-01-01", end_on="2026-12-31")
    action(client, "assignments", st, "approve")
    assert people(client)[a2["id"]]["active_orders"] == 1
    assert Decimal(people(client)[a2["id"]]["active_weight"]) == Decimal("0.5")
    conflicting = create(client, "assignments", order_id=work["id"], employee_id=p2["id"], assignment_role="Assessor",
                         start_on="2026-01-01", end_on="2026-12-31")
    assert client.post(f"{R}assignments/{conflicting['id']}/actions/approve",
                       json={"version": conflicting["version"]}).status_code == 409

    assert client.patch(f"{R}orders/{work['id']}", json={"version": work["version"], "team": base + [member(p1)]}).status_code == 422
    assert client.patch(f"{R}orders/{work['id']}", json={
        "version": work["version"], "team": base + [member(p1, "Assessor")],
    }).status_code == 422
    replaced = edit(client, "orders", work, team=[member(replacement, reason="Distribusi beban"), *base[1:]])
    assert replaced["pic_id"] == replacement["id"] and replaced["version"] == work["version"] + 1
    status = people(client)
    assert status[p1["id"]]["active_orders"] == 0 and status[replacement["id"]]["active_orders"] == 1
    assert slots(client, replaced)[0]["reason"] == "Distribusi beban"
    old_team = ok(client.get(f"/api/orders/{work['id']}/context"))["previous_team"]
    assert old_team[0]["name"] == p1["name"]
    assert client.patch(f"{R}orders/{work['id']}", json={"version": work["version"], "team": base}).status_code == 409

    # Existing clients can still replace the primary PIC by sending only pic_id.
    legacy_replace = edit(client, "orders", replaced, pic_id=p1["id"])
    assert legacy_replace["pic_id"] == p1["id"] and len(slots(client, legacy_replace)) == 4
    closed = edit(client, "orders", legacy_replace, status="selesai")
    assert all(row["active_orders"] == 0 for row in people(client).values())
    assert people(client)[a2["id"]]["completed_orders"] == 1
    assert people(client)[replacement["id"]]["completed_orders"] == 0
    history = ok(client.get("/api/personnel/workload", params={"person": a2["id"], "status": "selesai"}))["detail"]
    assert history["total"] == 1 and history["orders"][0]["order_id"] == closed["id"]

    open_again = order(client, refs, "cancel", team=base, complexity="kompleks")
    assert sum(Decimal(row["active_weight"]) for row in people(client).values()) == 3
    edit(client, "orders", open_again, status="batal")
    assert all(row["active_orders"] == 0 for row in people(client).values())
    assert people(client)[p1["id"]]["completed_orders"] == 1


def test_contribution_policy_legacy_scope_and_permissions(client):
    refs = master(client)
    first, second = [create(client, "employees", name=f"Pembagian {i}") for i in range(2)]
    current = ok(client.get(R + "workload_policy/1"))["item"]
    cfg = edit(client, "workload_policy", current, allocation="kontribusi", allow_dual_role=True)
    record = order(client, refs, "share", team=[member(first, contribution="2"),
        member(first, "Assessor", contribution="1"), member(second, contribution="1")])
    assert len(slots(client, record)) == 3
    assert Decimal(people(client)[first["id"]]["active_weight"]) == Decimal("1.5")
    assert people(client)[first["id"]]["active_orders"] == 1
    assert Decimal(people(client)[second["id"]]["active_weight"]) == Decimal("0.5")
    c = ok(client.get("/api/personnel/workload", params={"person": second["id"]}))["detail"]
    assert Decimal(c["orders"][0]["weight"]) == Decimal("0.5")
    assert client.patch(R + "workload_policy/1", json={"version": cfg["version"], "competence_weight": 99}).status_code == 422
    access(client, "coordinator")
    assert client.patch(R + "workload_policy/1", json={"version": cfg["version"], "allocation": "merata"}).status_code == 403
    access(client, "finance")
    assert client.get("/api/personnel/workload").status_code == 403
    assert client.post("/api/personnel/recommendations", json={"service_id": refs[1]}).status_code == 403


def test_two_concurrent_order_entries_and_versioned_team_edit(client):
    pid, service_id, customer_id = master(client)
    staff = create(client, "employees", name="Personel serentak")
    barrier = Barrier(2)

    def save(browser, suffix):
        barrier.wait(timeout=10)
        return browser.post(R + "orders", json={
            "erp_no": f"QA-concurrent-{suffix}", "title": "Uji input paralel", "customer_id": customer_id,
            "service_id": service_id, "portfolio_id": pid, "team": [member(staff)],
        })

    with TestClient(app) as other:
        access(other, "coordinator")
        with ThreadPoolExecutor(max_workers=2) as executor:
            one_save, two_save = executor.submit(save, client, 1), executor.submit(save, other, 2)
            one_order, two_order = [ok(job.result(timeout=30), 201) for job in (one_save, two_save)]
        assert one_order["id"] != two_order["id"]
        assert all(len(slots(client, item)) == 1 for item in (one_order, two_order))
        assert people(client)[staff["id"]]["active_orders"] == 2
        assert Decimal(people(client)[staff["id"]]["active_weight"]) == 4
        barrier = Barrier(2)

        def replace(browser, contribution):
            barrier.wait(timeout=10)
            return browser.patch(f"{R}orders/{one_order['id']}", json={
                "version": one_order["version"], "team": [member(staff, contribution=contribution)],
            })

        with ThreadPoolExecutor(max_workers=2) as executor:
            jobs = (executor.submit(replace, client, "2"), executor.submit(replace, other, "3"))
            assert sorted(job.result(timeout=30).status_code for job in jobs) == [200, 409]
        assert people(client)[staff["id"]]["active_orders"] == 2
