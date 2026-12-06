from datetime import date
from decimal import Decimal

from sqlalchemy import select

from onwrd import schema as s
from onwrd.biu import BIU_STEPS
from onwrd.common import new_id
from onwrd.db import transaction

from .test_onwrd import A, R, action, create, master, ok, order


def test_biu_workflow_and_invoicing_use_same_order(client):
    refs = master(client, "BIU-QA", uses_siinas=False)
    tracked = order(client, refs, "BIU")
    if_no_invoice = ok(client.get("/api/project-progress", params={"invoiced": "true"}))
    assert if_no_invoice["total"] == 0
    stages = ok(client.get(R + "project_stages", params={
        "f_order_id": tracked["id"], "sort": "sequence", "direction": "asc",
    }))["items"]
    assert [stage["name"] for stage in stages] == [item[0] for item in BIU_STEPS]
    assert stages[0]["status"] == "selesai"
    assert [stage["name"] for stage in stages if stage["optional"]] == ["Proforma PAD/Invoice"]
    create(client, "invoices", order_id=tracked["id"], number="QA-BIU-INV", kind="termin",
           amount=1500, issued_on="2026-07-09")
    found = ok(client.get("/api/project-progress", params={"invoiced": "true"}))
    assert [(item["id"], item["position"]) for item in found["items"]] == [(tracked["id"], "Invoicing")]
    assert ok(client.get(f"/api/orders/{tracked['id']}/context"))["position"] == "Invoicing"
    create(client, "certificates", order_id=tracked["id"], number="QA-BIU-REPORT", result_type="laporan",
           issued_on="2026-07-09", validity="tanpa_masa_berlaku")
    for stage in stages[1:]:
        if stage["optional"]:
            action(client, "project_stages", stage, "skip", reason="Proforma opsional")
        else:
            current = action(client, "project_stages", stage, "start")
            action(client, "project_stages", current, "complete")
    assert ok(client.get(f"{R}orders/{tracked['id']}"))["item"]["status"] == "selesai"
    assert ok(client.get(f"/api/orders/{tracked['id']}/context"))["position"] == "Selesai"


def test_rkap_annual_not_added_to_monthly(client):
    pid, _, _ = master(client)
    create(client, "annual_revenue_targets", portfolio_id=pid, year=2026, amount=1200, source_reference="QA RKAP")
    create(client, "revenue_targets", portfolio_id=pid, month="2026-11-01", amount=80, source_reference="QA bulanan")
    annual = ok(client.get(A + "revenue", params={"from": "2026-01-01", "to": "2026-12-31", "portfolio": "PIK"}))
    november = ok(client.get(A + "revenue", params={"from": "2026-11-01", "to": "2026-11-30", "portfolio": "PIK"}))
    assert annual["target_basis"] == "tahunan" and annual["target_complete"]
    assert Decimal(annual["target"]) == 1200
    assert november["target_basis"] == "bulanan" and Decimal(november["target"]) == 80


def test_shared_fte_counts_once_and_only_links_verified_orders(client):
    refs = master(client)
    first, second = order(client, refs, "first"), order(client, refs, "second")
    with transaction() as conn:
        run_id = new_id(conn, s.imports, {"dataset": "qa-biu", "filename": "qa.xlsx", "sha256": "1", "summary": {}})
        row = new_id(conn, s.fte_observation, {
            "source_key": "qa-shared", "source_row": 2, "import_id": run_id, "source_person": "Personel QA",
            "month": date(2026, 8, 1), "basis": "estimasi", "person_days": 2, "effective_days": 20,
            "hours": 16, "fte": Decimal("0.1"),
        })
        conn.execute(s.fte_order_link.insert(), [{"order_id": item["id"], "observation_id": row} for item in (first, second)])
        new_id(conn, s.fte_observation, {
            "source_key": "qa-undated", "source_row": 3, "import_id": run_id,
            "source_person": "Personel belum bertanggal", "basis": "belum tersedia",
        })
    all_groups = ok(client.get(A + "source-fte"))
    assert sum(group["rows"] for group in all_groups) == 2
    assert sum(group["fte_rows"] for group in all_groups) == 1
    for item in (first, second):
        filters = {"from": "2026-08-15", "to": "2026-08-31", "f_basis": "estimasi",
                   "q": "Personel QA", "fte_order_id": item["id"]}
        groups = ok(client.get(A + "source-fte", params=filters))
        records = ok(client.get(R + "fte_observations", params=filters))
        assert len(groups) == 1 and groups[0]["rows"] == records["total"] == 1
        assert Decimal(groups[0]["fte"]) == Decimal("0.1")
    assert ok(client.get(A + "source-fte", params={"q": "tidak ada di sumber"})) == []
