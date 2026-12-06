from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import update

from onwrd import schema as s
from onwrd.common import local_today
from onwrd.db import transaction
from onwrd.order_finance import aging_bucket

from .conftest import TEST_PASSWORD
from .test_onwrd import A, R, access, action, create, edit, master, ok, order


def stages_for(api, ident):
    return ok(api.get(R + "project_stages", params={
        "f_order_id": ident, "sort": "sequence", "direction": "asc",
    }))["items"]


def context(api, ident):
    return ok(api.get(f"/api/orders/{ident}/context"))


def test_draft_registration_stage_and_authorized_optional_evidence(client):
    pid, sid, cid = master(client, "REVIEW-BIU", uses_siinas=False)
    person = create(client, "employees", name="PIC review")
    draft = create(client, "orders", portfolio_id=pid, service_id=sid, customer_id=cid, title="Draf QA",
                   company_address="Alamat badan usaha", project_address="Lokasi pekerjaan",
                   team=[{"employee_id": person["id"], "role": "PIC"}],
                   products=[{"name": "Baja", "model": "A"}, {"name": "baja", "model": "B"}, {"name": "Baut"}])
    ident = draft["id"]
    now = local_today()
    assert draft["draft_no"].startswith("DRAFT-") and draft["erp_no"] is None
    assert context(client, ident)["product_types"] == 2
    previous = now - timedelta(days=1)
    created_at = datetime.combine(previous, time(18, 30), UTC)
    with transaction() as conn:
        conn.execute(update(s.order).where(s.order.c.id == ident).values(created_at=created_at))
    assert not ok(client.get("/api/dashboard/drafts", params={"from": previous, "to": previous}))["items"]
    listed = ok(client.get("/api/dashboard/drafts", params={"from": now, "to": now}))["items"]
    assert listed == [{"id": ident, "draft_no": draft["draft_no"], "customer": "Pelanggan uji", "people": [person["name"]]}]
    initial = stages_for(client, ident)
    assert client.post(f"{R}project_stages/{initial[0]['id']}/actions/start",
                       json={"version": initial[0]["version"]}).status_code == 409
    draft = edit(client, "orders", draft, title="Draf direvisi")
    registered = edit(client, "orders", draft, erp_no="QA-ERP-001")
    assert registered["id"] == ident and registered["draft_no"] == draft["draft_no"]
    assert registered["project_address"] == "Lokasi pekerjaan"
    assert registered["erp_registered_on"] == now.isoformat()
    assert ok(client.get("/api/dashboard/drafts"))["total"] == 0
    assert context(client, ident)["registration_state"] == "belum_mulai"
    stages = stages_for(client, ident)
    assert stages[0]["status"] == "selesai"
    assert client.patch(f"{R}orders/{ident}", json={"version": registered["version"],
                       "erp_no": "QA-ID-SALAH"}).status_code == 409

    create(client, "users", name="PIC review", username="pic-review", role="pic", password=TEST_PASSWORD,
           employee_id=person["id"], scope_personal=True)
    access(client, "pic-review")
    sph = action(client, "project_stages", stages[1], "start")
    action(client, "project_stages", sph, "next")
    prep = stages_for(client, ident)[2]
    assert prep["status"] == "berjalan"
    assert context(client, ident)["registration_state"] == "belum_mulai"
    action(client, "project_stages", prep, "next")
    execution = stages_for(client, ident)[3]
    assert execution["status"] == "berjalan"
    assert context(client, ident)["registration_state"] == "aktif"
    doc = create(client, "documents", order_id=ident, stage_id=execution["id"], name="Bukti QA", required=False)
    response = client.post(f"/api/documents/{doc['id']}/revisions", params={"version": doc["version"]},
                           files={"file": ("bukti.txt", b"fixture", "text/plain")})
    assert response.status_code == 201, response.text
    assert client.get(f"/api/documents/revisions/{response.json()['id']}/download").content == b"fixture"


def test_non_tkdn_invoice_h_plus_one_and_pad_age(client):
    refs = master(client, "REVIEW-FIN", uses_siinas=False)
    tracked = order(client, refs, contract_value=1000)
    ident = tracked["id"]
    now = local_today()
    old = now - timedelta(days=1)
    dp = create(client, "invoices", order_id=ident, number="QA-DP-REV", kind="dp", amount=250, issued_on=old.isoformat())
    assert Decimal(context(client, ident)["billing"]["dp_received"]) == 0
    create(client, "payments", invoice_id=dp["id"], reference="QA-DP-DITERIMA", amount=200, paid_on=now.isoformat())
    invoice = create(client, "invoices", order_id=ident, number="QA-TAG-REV", kind="termin", amount=800, issued_on=now.isoformat())
    before = context(client, ident)
    assert before["position"] == "Invoicing"
    assert before["operational_position"] != "Invoicing"
    assert before["billing"]["receivable"] is None
    stages = stages_for(client, ident)
    for stage in stages[1:5]:
        action(client, "project_stages", action(client, "project_stages", stage, "start"), "complete")
    assert context(client, ident)["billing"]["ready_to_bill"]
    result = create(client, "certificates", order_id=ident, result_type="laporan", number="QA-LAPORAN-REV",
                    issued_on=now.isoformat(), validity="tanpa_masa_berlaku")
    assert result["product_id"] is None
    assert result["validity"] == "tanpa_masa_berlaku"
    action(client, "project_stages", action(client, "project_stages", stages[5], "start"), "complete")
    action(client, "project_stages", stages[6], "skip", reason="Langsung ke penerbitan PAD")
    action(client, "project_stages", stages[7], "start")
    assert context(client, ident)["billing"]["receivable"] is None
    edit(client, "invoices", invoice, issued_on=old.isoformat())
    aged = context(client, ident)["billing"]
    assert Decimal(aged["receivable"]) == 800 and aged["invoice_age_days"] == 1
    assert Decimal(aged["dp_received"]) == 200 and aged["aging_bucket"] == "0–<3 bulan"
    pad = create(client, "pad", order_id=ident, reference="QA-PAD-REV", actual_on="2026-01-02",
                 actual_amount=800, evidence="Persetujuan QA")
    for decision in ("submit", "review", "approve"):
        pad = action(client, "pad", pad, decision)
    assert context(client, ident)["billing"]["pads"][0]["age_days"] is None
    pad = action(client, "pad", pad, "issue", issued_on=(now - timedelta(days=200)).isoformat())
    pad_info = context(client, ident)["billing"]["pads"][0]
    assert pad_info["id"] == pad["id"] and pad_info["age_days"] == 200 and pad_info["review_required"]
    assert aging_bucket(date(2023, 2, 28), date(2025, 2, 27)) == "1–<2 tahun"
    assert aging_bucket(date(2023, 2, 28), date(2026, 2, 28)) == "2–3 tahun"
    assert aging_bucket(date(2023, 2, 28), date(2026, 3, 1)) == ">3 tahun"


def test_tkdn_two_working_day_clocks_and_certificate_claim(client):
    refs = master(client, "PIK-TKDN")
    tracked = order(client, refs, contract_value=1000, survey_end_planned_on="2026-03-16",
                    survey_end_actual_on="2026-03-17", documents_ready_on="2026-03-25")
    ident = tracked["id"]
    result = context(client, ident)
    assert result["tkdn_schedule"]["draft_target_on"] == "2026-03-31"
    assert result["tkdn_schedule"]["upload_target_on"] == "2026-04-01"
    assert result["billing"]["tkdn_claim"] is None

    dp = create(client, "invoices", order_id=ident, number="QA-TKDN-DP", kind="dp", amount=300, issued_on="2026-03-17")
    create(client, "payments", invoice_id=dp["id"], reference="QA-TKDN-BAYAR", amount=300, paid_on="2026-03-18")
    product = create(client, "products", order_id=ident, name="Produk TKDN QA")
    certificate = create(client, "certificates", product_id=product["id"], number="QA-TKDN-RESULT", issued_on="2026-04-02",
                         validity="tanpa_masa_berlaku")
    assert certificate["order_id"] == ident
    with transaction() as conn:
        conn.execute(update(s.certificate).where(s.certificate.c.id == certificate["id"]).values(order_id=None))
    assert context(client, ident)["related_counts"]["certificates"] == 1
    restored = ok(client.get(R + "certificates", params={"f_order_id": ident}))
    assert restored["items"][0]["order_id"] == ident
    billing = context(client, ident)["billing"]
    assert Decimal(billing["tkdn_claim"]) == 700
    assert billing["claim_on"] == "2026-04-02" and billing["invoice_age_days"] is None


def test_actual_fte_distinct_orders_partial_data_and_schedule(client):
    refs = master(client, "REVIEW-TIME", uses_siinas=False)
    person = create(client, "employees", name="Personel jam QA", daily_hours=6)
    start, stop = "2026-08-18", "2026-08-21"
    tracked = order(client, refs, "TIME", pic_id=person["id"], execution_start_on=start, execution_end_on=stop)
    missing = order(client, refs, "NO-TIME")
    unworked = order(client, refs, "SCHEDULE-ONLY")
    for index, job in enumerate((tracked, tracked, missing, unworked)):
        st = create(client, "assignments", order_id=job["id"], employee_id=person["id"], assignment_role="PIC",
                    start_on=start, end_on=stop, letter_no=f"QA-ST-{index}")
        st = action(client, "assignments", st, "approve", reason="ST teruji")
        if index < 3:
            action(client, "assignments", st, "confirm-work", worked_on=start)
        if index < 2:
            actual = create(client, "activities", assignment_id=st["id"], work_day=start, hours=4, description="Inspeksi")
            action(client, "activities", actual, "approve")
    create(client, "availability", employee_id=person["id"], day=start, unavailable_hours=8, reason="Sumber lama")
    params = {"from": "2026-08-17", "to": stop, "person": person["id"]}
    data = ok(client.get("/api/personnel/actual-workload", params=params))
    row = data["people"][0]
    assert data["workdays"] == 4 and data["standard_hours"] == 32
    assert row["order_count"] == 2 and row["incomplete_orders"] == 1
    assert Decimal(row["actual_hours"]) == 8 and Decimal(row["actual_fte"]) == Decimal("0.25")
    assert {job["order_id"] for job in data["orders"]} == {tracked["id"], missing["id"]}
    schedule = ok(client.get("/api/personnel/schedule", params=params))["events"]
    assert any(evt["kind"] == "Pelaksanaan" and evt["order_id"] == tracked["id"] for evt in schedule)
    stages = stages_for(client, tracked["id"])
    for stage in stages[1:5]:
        action(client, "project_stages", action(client, "project_stages", stage, "start"), "complete")
    schedule = ok(client.get("/api/personnel/schedule", params=params))["events"]
    assert all(evt["order_id"] != tracked["id"] for evt in schedule)
    assert ok(client.get("/api/personnel/actual-workload", params=params))["people"][0]["order_count"] == 2


def test_unit_scope_and_historical_progress(client):
    refs = master(client, "REVIEW-UNIT", uses_siinas=False)
    units = {row["code"]: row["id"] for row in ok(client.get(R + "org_units"))["items"]}
    here = order(client, refs, "SEMARANG", unit_id=units["SEMARANG"], received_on="2026-01-05")
    away = order(client, refs, "KUDUS", unit_id=units["KUDUS"], received_on="2026-01-05")
    with transaction() as conn:
        conn.execute(update(s.order).where(s.order.c.id == away["id"]).values(
            source_seen_on=date(2026, 1, 5), received_on=None, erp_registered_on=None,
        ))
    assert context(client, away["id"])["registration_state"] == "historis"
    create(client, "users", name="UP reviewer", username="up-reviewer", role="manager", password=TEST_PASSWORD,
           scope_unit_id=units["KUDUS"], scope_portfolio_id=refs[0])
    access(client, "up-reviewer")
    assert ok(client.get("/api/units")) == ["UP Kudus"]
    assert client.get(f"/api/orders/{here['id']}/context").status_code == 404
    assert [row["id"] for row in ok(client.get(R + "orders"))["items"]] == [away["id"]]
    scope = {"unit": "semua", "from": "2021-01-01", "to": "2026-12-31"}
    assert [row["id"] for row in ok(client.get("/api/project-progress", params=scope))["items"]] == [away["id"]]
    assert ok(client.get(A + "dashboard", params=scope))["operations"]["registration_counts"] == {"historis": 1}
