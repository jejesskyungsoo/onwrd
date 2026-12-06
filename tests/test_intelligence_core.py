from decimal import Decimal

from .test_onwrd import A, R, action, create, ok, order, workbook_bytes


def test_portfolio_site_workload_and_competency_core(client):
    portfolio = create(client, "portfolios", code="qa-extra", name="Portofolio QA")
    service = create(client, "services", code="QA-X-SERVICE", name="Jasa QA", portfolio_id=portfolio["id"])
    sector = create(client, "industry_sectors", code="QA", name="Sektor QA", source_ref="QA")
    company = create(client, "customers", name="Pelanggan A QA", sector_id=sector["id"])
    foreign = create(client, "customers", name="Pelanggan B QA")
    site = create(client, "customer_sites", customer_id=company["id"], name="Site QA",
                  latitude="-6.95", longitude="110.40", geo_status="tervalidasi", source_ref="Bukti koordinat QA")
    assert site["created_by"] == "admin"
    refs = portfolio["id"], service["id"], company["id"]
    tracked = order(client, refs, "CORE", site_id=site["id"])
    assert client.patch(f"{R}orders/{tracked['id']}", json={
        "version": tracked["version"], "customer_id": foreign["id"],
    }).status_code == 422
    scope = ok(client.get(A + "dashboard", params={"portfolio": "QA-EXTRA", "unit": "semua"}))
    assert scope["operations"]["orders_by_portfolio"]["QA-EXTRA"] == 1

    employee = create(client, "employees", name="Personel QA", daily_hours=6)
    create(client, "training_records", employee_id=employee["id"], title="Pelatihan QA", status="selesai",
           start_on="2026-08-18", end_on="2026-08-18")
    create(client, "service_requirements", service_id=service["id"], name="Brevet QA", certificate_required=True)
    assignment = create(client, "assignments", order_id=tracked["id"], employee_id=employee["id"], assignment_role="PIC",
                        start_on="2026-08-18", end_on="2026-08-21")
    assert client.post(f"{R}assignments/{assignment['id']}/actions/approve",
                       json={"version": assignment["version"]}).status_code == 409
    create(client, "competencies", employee_id=employee["id"], service_id=service["id"], name="Brevet QA",
           certificate_no="QA-B", issued_on="2026-01-01", expires_on="2027-01-01", validation_state="tervalidasi")
    approved = action(client, "assignments", assignment, "approve")
    estimate = create(client, "workload_estimates", order_id=tracked["id"], name="Survei QA", activity_type="survei",
                      start_on="2026-08-18", end_on="2026-08-21", person_hours=8, elapsed_days=4, assumption="Skenario QA")
    create(client, "workload_allocations", estimate_id=estimate["id"], assignment_id=approved["id"],
           work_day="2026-08-18", hours=6)
    bad = client.post(R + "workload_allocations", json={
        "estimate_id": estimate["id"], "assignment_id": approved["id"], "work_day": "2026-08-19", "hours": 3,
    })
    assert bad.status_code == 409, bad.text
    create(client, "workload_plans", assignment_id=approved["id"], work_day="2026-08-18", hours=5)
    act = create(client, "activities", assignment_id=approved["id"], work_day="2026-08-18", hours=4, description="Survei")
    action(client, "activities", act, "approve")
    for hours in (1, 2):
        create(client, "availability", employee_id=employee["id"], day="2026-08-18", unavailable_hours=hours,
               reason="Tugas lain dalam periode yang beririsan")
    report = ok(client.get("/api/intelligence/capacity", params={"from": "2026-08-17", "to": "2026-08-21", "factor": "1.1"}))
    row = report["people"][0]
    assert report["standard_hours"] == "32"
    assert Decimal(row["capacity_hours"]) == 22
    assert Decimal(row["estimated_fte"]) == Decimal("0.1875")
    assert Decimal(row["actual_fte"]) == Decimal("0.125")
    assert Decimal(row["planned_hours"]) == 5
    assert Decimal(row["projected_load"]) == 30
    assert Decimal(report["coverage"]["rate"]) == 100


def test_excel_upsert_uses_business_key_and_keeps_lineage(client):
    original = create(client, "industry_sectors", code="QA-EXCEL", name="Sektor awal")
    template = client.get("/api/import/template/industry_sectors")
    assert template.status_code == 200 and template.content.startswith(b"PK")

    def upload(content, mode):
        return ok(client.post("/api/import/industry_sectors", files={
            "file": ("template.xlsx", content),
        }, data={"mode": mode, "policy": "upsert"}))

    payload = workbook_bytes(["code", "name", "source_ref"], [
        ("QA-EXCEL", "Sektor baru", "QA-Excel"), ("QA-INSERT", "Sektor tambahan", "QA-Excel"),
    ])
    trial = upload(payload, "preview")
    assert trial["updated"] == trial["inserted"] == 1
    assert ok(client.get(f"{R}industry_sectors/{original['id']}"))["item"]["name"] == "Sektor awal"
    result = upload(payload, "apply")
    assert result["state"] == "imported"
    assert ok(client.get(f"{R}industry_sectors/{original['id']}"))["item"]["name"] == "Sektor baru"
    lines = ok(client.get(R + "import_rows", params={"f_run_id": result["run_id"]}))["items"]
    assert {line["operation"] for line in lines} == {"insert", "update"}
    amended = next(line["source_values"] for line in lines if line["operation"] == "update")
    assert amended["original"]["name"] == amended["saved"]["name"] == "Sektor baru"
    repeated = upload(payload, "apply")
    assert repeated["state"] == "already_imported" and repeated["run_id"] == result["run_id"]
    duplicates = workbook_bytes(["code", "name"], [("QA-EXCEL", "A"), ("QA-EXCEL", "B")])
    rejected = upload(duplicates, "apply")
    assert rejected["state"] == "invalid"
    assert ok(client.get(f"{R}industry_sectors/{original['id']}"))["item"]["name"] == "Sektor baru"


def test_excel_signed_values_reconcile_against_saved_records(client):
    portfolio = create(client, "portfolios", code="QA-RECON", name="Portofolio rekonsiliasi QA")
    upload = workbook_bytes(
        ["portfolio_id", "reference", "recognized_on", "amount", "evidence"],
        [(portfolio["id"], "QA-IMP-1", "2026-03-01", 500, "Jurnal QA"),
         (portfolio["id"], "QA-IMP-2", "2026-03-02", -60, "Koreksi QA")],
    )
    result = ok(client.post("/api/import/revenue_actuals", files={"file": ("ledger.xlsx", upload)}, data={"mode": "apply"}))
    (recon,) = result["reconciliation"]
    assert recon["currency"] == "IDR" and recon["rows"] == 2
    assert Decimal(recon["input"]) == Decimal(recon["saved"]) == 440
    assert Decimal(recon["difference"]) == 0
    assert all(row["status"] == "draf" for row in ok(client.get(R + "revenue_actuals"))["items"])
