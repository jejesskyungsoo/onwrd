from datetime import date, timedelta
from decimal import Decimal
from io import BytesIO

from openpyxl import Workbook, load_workbook
import pytest
from sqlalchemy import func, select, update
from sqlalchemy.exc import DBAPIError

from onwrd import schema as s
from onwrd.common import local_today
from onwrd.config import settings
from onwrd.db import engine, transaction
from onwrd.imports import REVENUE_HEADER, ingest

from .conftest import TEST_PASSWORD

R = "/api/records/"
A = "/api/analytics/"


def ok(response, status=200):
    assert response.status_code == status, response.text
    return response.json()


def create(api, entity, **values):
    return ok(api.post(R + entity, json=values), 201)


def action(api, name, row, decision, **values):
    return ok(api.post(f"{R}{name}/{row['id']}/actions/{decision}", json={"version": row["version"], **values}))


def edit(api, name, row, **values):
    return ok(api.patch(f"{R}{name}/{row['id']}", json={"version": row["version"], **values}))


def access(api, role):
    ok(api.post("/api/auth/login", json={"username": role, "password": TEST_PASSWORD}))


def master(api, code="TKDN", uses_siinas=True):
    pid = ok(api.get(R + "portfolios", params={"f_code": "PIK"}))["items"][0]["id"]
    service = create(api, "services", code=code, name=code, portfolio_id=pid, requires_application=uses_siinas)
    customer = create(api, "customers", name="Pelanggan uji")
    return pid, service["id"], customer["id"]


def order(api, refs, suffix="1", **values):
    pid, sid, cid = refs
    return create(api, "orders", erp_no="QA-" + suffix, service_id=sid, portfolio_id=pid, customer_id=cid,
                  title="Order uji " + suffix, **values)


def workbook_bytes(headers, rows):
    wb = Workbook()
    wb.active.append(headers)
    for row in rows:
        wb.active.append(row)
    out = BytesIO()
    wb.save(out)
    return out.getvalue()


def test_auth_permissions_and_audit(client):
    assert "HttpOnly" in client.post("/api/auth/login", json={"username": "admin", "password": TEST_PASSWORD}).headers["set-cookie"]
    assert client.get("/api/health").status_code == 200
    assert set(ok(client.get(R + "meta"))["resources"]) >= {"orders", "users", "revenue_ledger", "workflows"}
    bad = client.post("/api/auth/login", json={"username": "admin", "password": "incorrect"})
    assert bad.status_code == 401
    access(client, "pic")
    assert client.get(R + "revenue_ledger").status_code == 403
    assert client.get(R + "users").status_code == 403
    assert client.post(R + "orders", json={}).status_code == 403
    assert "financial" not in ok(client.get(A + "dashboard"))
    assert client.post("/api/auth/logout").status_code == 204
    assert client.get(R + "orders").status_code == 401
    access(client, "admin")
    with pytest.raises(DBAPIError), transaction() as conn:
        conn.execute(update(s.audit).values(action="corrected"))


def test_user_admin_password_change_and_deactivation(client):
    account = create(client, "users", name="Pengguna QA", username="QA-test", role="reviewer", password=TEST_PASSWORD)
    assert account["username"] == "qa-test" and "password_hash" not in account
    access(client, "qa-test")
    response = client.post("/api/auth/password", json={"current_password": TEST_PASSWORD, "new_password": TEST_PASSWORD + "-new"})
    assert response.status_code == 204
    assert client.get("/api/auth/me").status_code == 401
    access(client, "admin")
    fresh = ok(client.get(R + "users/" + str(account["id"])))["item"]
    edit(client, "users", fresh, active=False)
    assert client.post("/api/auth/login", json={"username": "qa-test", "password": TEST_PASSWORD + "-new"}).status_code == 401


def test_order_workflow_versions_dependencies_and_timeline(client):
    refs = master(client)
    workflow = create(client, "workflows", service_id=refs[1], name="Workflow uji", revision=1)
    step1 = create(client, "workflow_steps", workflow_id=workflow["id"], sequence=1, name="Verifikasi")
    create(client, "workflow_steps", workflow_id=workflow["id"], sequence=2, name="Kaji",
           predecessor_id=step1["id"], sla_verified=True, sla_days=1)
    create(client, "document_templates", workflow_id=workflow["id"], scope="order", name="Checklist order")
    create(client, "document_templates", workflow_id=workflow["id"], scope="produk", name="Checklist produk")
    workflow = action(client, "workflows", workflow, "publish", reason="Validasi proses QA")
    original = order(client, refs)
    context = ok(client.get(f"/api/orders/{original['id']}/context"))
    assert context["related_counts"]["project_stages"] == 2 and context["related_counts"]["documents"] == 1
    assert client.post(R + "orders", json=dict(erp_no="QA-1", title="Duplicate", portfolio_id=refs[0],
        service_id=refs[1], customer_id=refs[2])).status_code == 409
    updated = edit(client, "orders", original, title="Nama baru")
    assert client.patch(f"{R}orders/{original['id']}", json={"version": original["version"], "title": "versi lama"}).status_code == 409
    assert updated["title"] == "Nama baru"
    stages = ok(client.get(R + "project_stages", params={"sort": "sequence", "direction": "asc"}))["items"]
    assert client.post(f"{R}project_stages/{stages[1]['id']}/actions/start", json={"version": 1}).status_code == 409
    first = action(client, "project_stages", stages[0], "start")
    first = action(client, "project_stages", first, "complete")
    first = action(client, "project_stages", first, "reopen", reason="Lengkapi evidence")
    first = action(client, "project_stages", first, "complete")
    tomorrow = (local_today() + timedelta(days=1)).isoformat()
    create(client, "calendar_days", day=tomorrow, description="Hari kerja uji", is_workday=True)
    last = action(client, "project_stages", stages[1], "start")
    assert last["target_on"] == tomorrow
    action(client, "project_stages", last, "complete")
    assert ok(client.get(R + "stage_history"))["total"] == 6
    clone = action(client, "workflows", workflow, "clone")
    action(client, "workflows", clone, "publish", reason="Validasi proses QA")
    fresh = order(client, refs, "2")
    assert fresh["workflow_id"] == clone["id"]
    assert ok(client.get(f"{R}orders/{original['id']}"))["item"]["workflow_id"] == workflow["id"]


def test_application_products_certificate_and_documents(client):
    refs = master(client)
    o = order(client, refs)
    other = order(client, refs, "2")
    application = create(client, "applications", order_id=o["id"], number="QA-SIINAS", received_on="2026-04-01", regulator_status="Diterima")
    assert client.post(R + "products", json={"order_id": other["id"], "application_id": application["id"], "name": "Produk"}).status_code == 422
    product = create(client, "products", order_id=o["id"], application_id=application["id"], name="Produk uji", actual_tkdn="42.5")
    cert = create(client, "certificates", product_id=product["id"], number="QA-CERT", issued_on="2026-04-02", tkdn="42.5")
    assert cert["expires_on"] is None
    assert ok(client.get("/api/analytics/certificate-reminders"))["unknown"] == 1
    attachment = ok(client.post(f"/api/certificates/{cert['id']}/files",
                                files={"file": ("certificate.pdf", b"%PDF-QA")}, params={"version": cert["version"]}), 201)
    assert client.get(f"/api/certificates/files/{attachment['id']}/download").content == b"%PDF-QA"
    assert ok(client.get(f"/api/analytics/applications/{application['id']}"))["on_time"] is None
    doc = create(client, "documents", order_id=o["id"], product_id=product["id"], name="Dokumen uji")
    file = ("sample.txt", b"QA attachment", "text/plain")
    rev = ok(client.post(f"/api/documents/{doc['id']}/revisions", files={"file": file}, params={"version": doc["version"]}), 201)
    doc = ok(client.get(f"{R}documents/{doc['id']}"))["item"]
    access(client, "reviewer")
    doc = action(client, "documents", doc, "approve")
    assert ok(client.get("/api/document-checklist")) == {"required": 1, "approved": 1, "rate": 100.0}
    assert client.get(f"/api/documents/revisions/{rev['id']}/download").content == b"QA attachment"
    assert client.post(f"/api/documents/{doc['id']}/revisions", files={"file": file}, params={"version": doc["version"]}).status_code == 201
    assert ok(client.get("/api/document-checklist"))["approved"] == 0
    access(client, "admin")
    archived = ok(client.post(f"{R}applications/{application['id']}/archive",
                             json={"version": application["version"], "reason": "QA archive"}))
    assert archived["archived"] and ok(client.get(R + "applications"))["total"] == 0


def test_personnel_assignment_workload_calendar_and_issues(client):
    refs = master(client)
    person = create(client, "employees", npp="QA-NPP", name="Personel QA", daily_hours="8")
    o = order(client, refs, pic_id=person["id"])
    create(client, "service_requirements", service_id=refs[1], name="Kompetensi A")
    day0 = local_today()
    day1 = day0 + timedelta(days=1)
    start, end = day0.isoformat(), day1.isoformat()
    planned = create(client, "assignments", order_id=o["id"], employee_id=person["id"], assignment_role="PIC",
                     start_on=start, end_on=end, estimated_hours=9)
    assert ok(client.get(f"/api/assignments/{planned['id']}/check"))["missing"] == ["Kompetensi A"]
    assert client.post(f"{R}assignments/{planned['id']}/actions/approve", json={"version": 1}).status_code == 409
    create(client, "competencies", employee_id=person["id"], name="Kompetensi A", certificate_no="QA-BREVET",
           issued_on=(day0 - timedelta(days=100)).isoformat(), expires_on=(day0 + timedelta(days=100)).isoformat())
    planned = action(client, "assignments", planned, "approve", reason="Kelebihan kapasitas diizinkan untuk QA")
    create(client, "calendar_days", day=start, description="Hari kerja QA", is_workday=True)
    create(client, "calendar_days", day=end, description="Hari kerja QA", is_workday=True)
    create(client, "fte_parameters", name="Parameter QA", month=day0.replace(day=1).isoformat(), monthly_hours=160, notes="QA")
    create(client, "availability", employee_id=person["id"], day=start, unavailable_hours=2, reason="Tugas lain")
    create(client, "workload_plans", assignment_id=planned["id"], work_day=start, hours=7)
    activity = create(client, "activities", assignment_id=planned["id"], work_day=start, hours=5, description="Pemeriksaan")
    assert ok(client.get(A + "workload", params={"from": start, "to": end}))["summary"]["actual"] is None
    action(client, "activities", activity, "approve")
    work = ok(client.get(A + "workload", params={"from": start, "to": end}))
    cell = work["people"][0]["days"][0]
    assert Decimal(cell["capacity"]) == 6 and Decimal(cell["actual"]) == 5
    assert cell["overload"] and Decimal(cell["remaining"]) == -1
    assert Decimal(work["people"][0]["fte"][0]["fte"]) == Decimal("0.03125")
    issue = create(client, "issues", order_id=o["id"], title="Kendala QA", opened_on=start, due_on=start)
    assert ok(client.get(A + f"issues/{issue['id']}"))["aging_workdays"] == 0
    issue = action(client, "issues", issue, "close")
    assert issue["status"] == "ditutup"


def test_pad_invoice_forecast_and_revenue(client):
    refs = master(client)
    o = order(client, refs)
    pad = create(client, "pad", order_id=o["id"], reference="PAD-QA", potential=120,
                 forecast_on="2026-01-20", forecast_amount=100, evidence="Ref approval")
    access(client, "coordinator")
    pad = action(client, "pad", pad, "submit")
    assert client.post(f"{R}pad/{pad['id']}/actions/review", json={"version": pad["version"]}).status_code == 403
    access(client, "finance")
    pad = action(client, "pad", pad, "review")
    pad = action(client, "pad", pad, "approve")
    assert Decimal(ok(client.get(A + "pad"))["forecast"]) == 100
    assert ok(client.post(A + "pad/snapshot", json={"name": "Snapshot QA"},
                         params={"from": "2026-01-01", "to": "2026-01-31"}), 201)["snapshot"]["months"]
    bill = create(client, "invoices", order_id=o["id"], number="QA-DP", kind="dp", amount=100, issued_on="2026-01-17")
    create(client, "invoice_allocations", invoice_id=bill["id"], pad_id=pad["id"], amount=90)
    create(client, "payments", invoice_id=bill["id"], reference="QA-PAY", amount=80, paid_on="2026-01-20")
    bad = client.post(R + "payments", json=dict(invoice_id=bill["id"], reference="QA-OVER", amount=21, paid_on="2026-01-20"))
    assert bad.status_code == 409
    assert Decimal(ok(client.get(A + f"invoices/{bill['id']}"))["balance"]) == 20
    assert client.post(f"{R}invoices/{bill['id']}/actions/void", json={"version": 1, "reason": "QA"}).status_code == 409
    create(client, "revenue_targets", portfolio_id=refs[0], month="2026-01-01", amount=200, source_reference="QA")
    actual = create(client, "revenue_actuals", portfolio_id=refs[0], order_id=o["id"], reference="QA-JOURNAL",
                    recognized_on="2026-01-20", amount=110, cost_amount=80, evidence="QA")
    adjustment = create(client, "revenue_actuals", portfolio_id=refs[0], order_id=o["id"], reference="QA-ADJUST",
                        recognized_on="2026-01-21", amount=-10, cost_amount=0, evidence="QA credit")
    actual = action(client, "revenue_actuals", actual, "recognize")
    action(client, "revenue_actuals", adjustment, "recognize")
    forecast = create(client, "revenue_forecasts", portfolio_id=refs[0], order_id=o["id"], pad_id=pad["id"],
                      reference="QA-FORECAST", forecast_on="2026-01-21", amount=110, evidence="QA")
    forecast = action(client, "revenue_forecasts", forecast, "validate")
    assert Decimal(ok(client.get(A + "revenue"))["forecast"]) == 110
    action(client, "revenue_forecasts", forecast, "reconcile", actual_id=actual["id"])
    results = ok(client.get(A + "revenue", params={"portfolio": "PIK", "from": "2026-01-01", "to": "2026-01-31"}))
    assert results["target_complete"] is True and results["forecast"] is None
    assert [Decimal(results[key]) for key in ("actual", "achievement", "profit", "gap")] == [100, 50, 20, -100]


def test_customer_and_prospect_conversion(client):
    refs = master(client)
    create(client, "contacts", customer_id=refs[2], name="Kontak QA", email="qa@example.test")
    access(client, "bd")
    prospect = create(client, "prospects", service_id=refs[1], customer_id=refs[2], title="Prospek Uji", amount=100, probability=70)
    create(client, "followups", prospect_id=prospect["id"], day="2026-02-01", description="Kunjungan")
    create(client, "quotations", prospect_id=prospect["id"], day="2026-02-01", number="QA-SPH", amount=100)
    assert Decimal(ok(client.get(A + "pipeline"))[0]["weighted"]) == 70
    prospect = edit(client, "prospects", prospect, status="menang")
    prospect = action(client, "prospects", prospect, "convert", erp_no="QA-CONVERT", quotation_no="QA-SPH")
    assert prospect["converted_order_id"]
    assert ok(client.get(R + "orders", params={"f_customer_id": refs[2]}))["total"] == 1
    assert client.post(f"{R}prospects/{prospect['id']}/actions/convert",
                       json={"version": prospect["version"], "erp_no": "QA-CONVERT-2"}).status_code == 409


def test_browser_import_preview_apply_rollback_repeat_and_export(client):
    pid, sid, cid = master(client)
    head = ["erp_no", "customer_id", "service_id", "portfolio_id", "title"]
    values = ["ERP-IMPORT", cid, sid, pid, "=1+2"]
    valid = workbook_bytes(head, [values[:-1] + ["Impor QA"]])
    invalid = workbook_bytes(head, [
        ["PREVIEW-ONLY", cid, sid, pid, "Baris QA"], ["INVALID", cid, sid, pid + 10000, "Tidak ada portofolio"],
    ])
    def upload(payload, mode):
        return ok(client.post("/api/import/orders", files={"file": ("import.xlsx", payload)}, data={"mode": mode}))
    assert upload(invalid, "apply")["state"] == "invalid"
    assert ok(client.get(R + "orders"))["total"] == 0
    assert upload(valid, "columns")["suggested"]["erp_no"] == "erp_no"
    assert upload(valid, "preview")["valid"] == 1
    assert ok(client.get(R + "orders"))["total"] == 0
    assert upload(valid, "apply")["state"] == "imported"
    assert upload(valid, "apply")["state"] == "already_imported"
    assert ok(client.get(R + "orders"))["total"] == 1
    create(client, "customers", name="=2+2")
    payload = client.get("/api/export/records/customers", params={"q": "=2"})
    assert payload.status_code == 200
    reader = load_workbook(BytesIO(payload.content), read_only=True)
    assert reader.active["A2"].data_type == "s" and reader.active["A2"].value == "=2+2"
    reader.close()
    exported = client.get("/api/export/report")
    assert exported.status_code == 200 and exported.content.startswith(b"PK")


def test_source_ledger_signed_values_duplicate_review_and_currency(client, tmp_path):
    tx = ("QA-1", "QA-INVOICE", "Pelanggan QA", "INVOICE", "20-JAN-26", "IDR", None, 120, "QA-AKUN", "Cabang Semarang")
    credit = ("QA-1", "QA-REVERSAL", "Pelanggan QA", "CM-INVOICE", "20-JAN-26", "IDR", None, -20, "QA-AKUN", "Cabang Semarang")
    foreign = ("QA-2", "QA-USD", "Pelanggan QA", "INVOICE", "25-JAN-26", "USD", 15000, 3, "QA-AKUN", "Cabang Semarang")
    path = tmp_path / "source.xlsx"
    path.write_bytes(workbook_bytes(REVENUE_HEADER, [tx, tx, credit, foreign]))
    assert ingest(path, "revenue", preview=True)["review_candidates"] == 1
    assert ok(client.get(R + "revenue_ledger"))["total"] == 0
    assert ingest(path, "revenue")["negative_rows"] == 1
    assert ingest(path, "revenue")["state"] == "already_imported"
    semarang = ok(client.get(R + "org_units", params={"f_code": "SEMARANG"}))["items"][0]["id"]
    assert ok(client.get(R + "revenue_ledger", params={"f_unit_id": semarang}))["total"] == 4
    before = ok(client.get(A + "revenue"))
    raw = {row["currency"]: row for row in before["source"]}
    assert Decimal(raw["IDR"]["source_total"]) == 220 and Decimal(raw["IDR"]["retained_total"]) == 100
    assert raw["IDR"]["excluded"] == 1 and raw["USD"]["excluded"] == 0
    assert Decimal(raw["USD"]["source_total"]) == 3
    assert before["actual"] is None
    pid = ok(client.get(R + "portfolios", params={"f_code": "PIK"}))["items"][0]["id"]
    for kind in ("INVOICE", "CM-INVOICE"):
        create(client, "account_mappings", account_code="QA-AKUN", source_type=kind, recognized_revenue=True,
               portfolio_id=pid, evidence="QA")
    duplicate = ok(client.get(R + "revenue_ledger", params={"f_duplicate_candidate": "true"}))["items"][0]
    create(client, "ledger_reviews", ledger_id=duplicate["id"], decision="masukkan", reason="Baris diakui dua kali secara sah saat QA")
    reviewed = ok(client.get(A + "revenue", params={"basis": "historical"}))
    assert Decimal(reviewed["actual"]) == 220
    assert all(row["excluded"] == 0 for row in reviewed["source"])
    assert ok(client.get(A + "revenue", params={"basis": "official"}))["actual"] is None


def test_demo_isolation(client, monkeypatch):
    assert client.post("/api/demo/reset", json={"confirmation": "RESET DEMO"}).status_code == 409
    # Test the reset action against the fixture database treated as demo and preserve all accounts.
    main = settings().database_url.render_as_string(hide_password=False)
    if settings().database_url.get_backend_name() == "sqlite":
        alternate = main.replace("test.sqlite", "prod-untouched.sqlite")
    else:
        alternate = settings().database_url.set(database="different_test_db").render_as_string(hide_password=False)
    try:
        monkeypatch.setenv("ONWRD_DATASET", "demo")
        monkeypatch.setenv("DATABASE_URL", alternate)
        monkeypatch.setenv("DEMO_DATABASE_URL", main)
        settings.cache_clear()
        refs = master(client)
        order(client, refs)
        assert client.post("/api/demo/reset", json={"confirmation": "wrong"}).status_code == 422
        assert client.post("/api/import/orders", files={"file": ("source.xlsx", b"bad")}).status_code == 409
        assert ok(client.post("/api/demo/reset", json={"confirmation": "RESET DEMO"}))["state"] == "empty"
        assert ok(client.get(R + "orders"))["total"] == 0
        assert ok(client.get(R + "portfolios"))["total"] == 5
        assert ok(client.get(R + "users"))["total"] == 7
    finally:
        settings.cache_clear()


def test_config_rejects_same_demo_database(monkeypatch):
    monkeypatch.setenv("ONWRD_DATASET", "demo")
    monkeypatch.setenv("DATABASE_URL", "postgresql://demo:secret@example.test/main")
    monkeypatch.setenv("DEMO_DATABASE_URL", "postgresql://demo:secret@example-pooler.test/main")
    settings.cache_clear()
    try:
        with pytest.raises(ValueError):
            settings()
    finally:
        settings.cache_clear()
