from datetime import timedelta
from importlib import import_module
from io import BytesIO

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import select, update

from openpyxl import load_workbook

from onwrd import schema as s
from onwrd.common import local_today
from onwrd.db import transaction

from .test_onwrd import A, R, access, action, create, master, ok, order, workbook_bytes
from .test_operational_review import stages_for


def test_supporting_files_use_parent_scope_and_version(client):
    refs = master(client, "QA-ST-LAMPIRAN", uses_siinas=False)
    job = order(client, refs)
    person = create(client, "employees", name="Personel ST uji")
    other = create(client, "employees", name="Personel lain uji")
    st = create(client, "assignments", order_id=job["id"], employee_id=person["id"], assignment_role="PIC",
                start_on="2026-08-18", end_on="2026-08-21")
    another = create(client, "assignments", order_id=job["id"], employee_id=other["id"], assignment_role="Assessor",
                     start_on="2026-08-18", end_on="2026-08-21")
    competency = create(client, "competencies", employee_id=person["id"], name="Brevet uji")
    for name, row in (("assignments", st), ("competencies", competency)):
        endpoint = f"/api/supporting-files/{name}/{row['id']}"
        file = {"file": ("bukti.pdf", b"fixture", "application/pdf")}
        saved = ok(client.post(endpoint, params={"version": row["version"]}, files=file), 201)
        assert client.post(endpoint, params={"version": row["version"]}, files=file).status_code == 409
        assert ok(client.get(endpoint))[0]["filename"] == "bukti.pdf"
        assert client.get(f"{endpoint}/{saved['id']}/download").content == b"fixture"
        if name == "assignments":
            assert client.get(f"/api/supporting-files/assignments/{another['id']}/{saved['id']}/download").status_code == 404
    access(client, "finance")
    assert client.get(f"/api/supporting-files/assignments/{st['id']}").status_code == 403


def test_workbook_progress_updates_existing_version_and_exports(client):
    job = order(client, master(client, "QA-PROGRESS-EXCEL", uses_siinas=False))
    stage = stages_for(client, job["id"])[1]
    upload = workbook_bytes(["id", "version", "notes", "target_on"], [
        [stage["id"], stage["version"], "Tenggat dikonfirmasi", "2026-12-18"],
    ])
    file = {"file": ("progres.xlsx", upload)}
    endpoint = "/api/import/project_stages"
    assert ok(client.post(endpoint, files=file, data={"policy": "upsert", "mode": "preview"}))["updated"] == 1
    assert ok(client.get(f"{R}project_stages/{stage['id']}"))["item"]["notes"] is None
    saved = ok(client.post(endpoint, files=file, data={"policy": "upsert", "mode": "apply"}))
    assert saved["updated"] == 1 and saved["inserted"] == 0
    updated = ok(client.get(f"{R}project_stages/{stage['id']}"))["item"]
    assert updated["notes"] == "Tenggat dikonfirmasi" and updated["status"] == stage["status"]
    stale = workbook_bytes(["id", "version", "notes"], [[stage["id"], stage["version"], "Versi kadaluwarsa"]])
    assert ok(client.post(endpoint, files={"file": ("progres-lama.xlsx", stale)},
                          data={"policy": "upsert", "mode": "apply"}))["state"] == "invalid"
    exported = client.get("/api/export/records/project_stages", params={"f_order_id": job["id"]})
    sheet = load_workbook(BytesIO(exported.content), read_only=True).active
    assert [c.value for c in list(sheet.rows)[0]][:2] == ["ID tahap", "Versi"]
    for section, expected in (("operasional", "Ringkasan Operasi"), ("personel", "Personel"), ("keuangan", "Pendapatan resmi")):
        data = client.get("/api/export/report", params={"section": section, "from": "2026-06-01", "to": "2026-06-30"})
        assert data.status_code == 200
        assert expected in load_workbook(BytesIO(data.content), read_only=True).sheetnames


def test_register_schedule_and_order_finance_show_agreed_evidence(client):
    refs = master(client, "PIK-TKDN")
    person = create(client, "employees", name="PIC kalender uji")
    today = local_today()
    tracked = order(client, refs, "REGISTER", pic_id=person["id"], received_on=today.isoformat(),
                    survey_end_planned_on="2026-03-17", company_address="Kantor uji", project_address="Lokasi uji",
                    contract_value=1000)
    product = create(client, "products", order_id=tracked["id"], name="Produk TKDN uji")
    dated = create(client, "certificates", product_id=product["id"], number="QA-BERJANGKA",
                   issued_on=(today - timedelta(days=4)).isoformat(), expires_on=(today + timedelta(days=11)).isoformat())
    evergreen = create(client, "certificates", product_id=product["id"], number="QA-TANPA-MASA",
                       issued_on=today.isoformat(), validity="tanpa_masa_berlaku")
    payload = b"%PDF-1.4\n%%EOF"
    file = ok(client.post(f"/api/certificates/{dated['id']}/files", params={"version": dated["version"]},
                          files={"file": ("hasil-uji.pdf", payload, "application/pdf")}), 201)
    with transaction() as conn:
        conn.execute(update(s.certificate).where(s.certificate.c.id == dated["id"]).values(order_id=None))
        with Operations.context(MigrationContext.configure(conn)):
            migration = import_module("migrations.versions.0015_customer_legal_task_letters")
            migration.link_legacy_certificates()
        assert conn.scalar(select(s.certificate.c.order_id).where(s.certificate.c.id == dated["id"])) == tracked["id"]

    detail = ok(client.get(f"{R}certificates/{dated['id']}"))
    assert detail["attachments"] == [{"id": file["id"], "filename": "hasil-uji.pdf", "size": len(payload)}]
    assert client.get(f"/api/certificates/files/{file['id']}/download").content == payload
    access(client, "bd")
    assert "attachments" not in ok(client.get(f"{R}certificates/{dated['id']}"))
    access(client, "admin")
    items = ok(client.get("/api/intelligence/results-register", params={"order_id": tracked["id"]}))["items"]
    assert [item["id"] for item in items] == [dated["id"], evergreen["id"]]
    assert items[0]["days_to_expiry"] == 11 and items[0]["company_address"] == "Kantor uji"
    assert items[1]["expires_on"] is None and items[1]["status"] == "tanpa_masa_berlaku"
    events = ok(client.get("/api/personnel/schedule", params={"from": "2026-03-01", "to": "2026-03-31"}))["events"]
    assert next(event for event in events if event["kind"] == "Target draf TKDN")["start_on"] == "2026-03-31"
    finance = ok(client.get("/api/project-progress", params={"billing_only": "true"}))["items"][0]["billing"]
    assert float(finance["tkdn_claim"]) == 1000
    assert ok(client.get(A + "dashboard", params={"detail_ops": "true"}))["operations"]["due_orders"] == []
