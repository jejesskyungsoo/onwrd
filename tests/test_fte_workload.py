from datetime import date
from decimal import Decimal

from onwrd import schema as s
from onwrd.biu_import import DATASET
from onwrd.common import new_id
from onwrd.db import transaction
from tests.test_onwrd import access, action, create, edit, master, ok, order

API = "/api/analytics/personnel-fte"


def test_workbook_fte_is_calculated_per_person_month_without_double_counting(client):
    person = create(client, "employees", name="Pegawai terverifikasi QA")
    refs = master(client)
    orders = [order(client, refs, "fte-" + suffix) for suffix in ("a", "b")]
    october = date(2026, 10, 1)
    september = date(2026, 9, 1)
    with transaction() as conn:
        run = new_id(conn, s.imports, {"dataset": DATASET, "filename": "workbook-fte-uji.xlsx", "sha256": "qa", "summary": {}})
        other = new_id(conn, s.imports, {"dataset": "legacy-fte", "filename": "old.xlsx", "sha256": "qa", "summary": {}})

        def obs(key, name, *, month=october, employee_id=None, days=None, capacity=20, basis="estimasi", import_id=run):
            return new_id(conn, s.fte_observation, {
                "source_key": key, "source_person": name, "source_row": 2, "import_id": import_id,
                "employee_id": employee_id, "month": month, "person_days": days, "effective_days": capacity,
                "fte": "0.999999", "basis": basis,
            })
        shared = obs("est", "Alias lama QA", employee_id=person["id"], days=4)
        conn.execute(s.fte_order_link.insert(), [{"observation_id": shared, "order_id": item["id"]} for item in orders])
        obs("actual", "Nama sumber lain", employee_id=person["id"], days=2, basis="aktual")
        obs("unlinked", "Nama sumber QA", days=6)
        obs("missing", "Hari efektif belum ada", days=1, capacity=None)
        obs("previous", "Nama sumber QA", month=september, days=5)
        obs("undated", "Nama sumber QA", month=None, days=8)
        obs("ignored", "Baseline lama", days=20, import_id=other)

    result = ok(client.get(API))
    assert result["month"] == "2026-10-01"
    assert result["source"]["rows"] == 6 and result["source"]["without_month"] == 1
    summary = result["summary"]
    assert summary["people"] == 2 and summary["linked_people"] == 1
    assert summary["row_count"] == 4 and summary["calculated_rows"] == 3
    assert (Decimal(summary["fte"]), Decimal(summary["actual_fte"]), Decimal(summary["estimated_fte"])) == (
        Decimal("0.6"), Decimal("0.1"), Decimal("0.5"),
    )
    assert Decimal(summary["linked_fte"]) == Decimal(summary["unlinked_fte"]) == Decimal("0.3")
    assert Decimal(summary["person_days"]) == 12 and Decimal(summary["effective_days"]) == 20
    people = {r["name"]: r for r in result["people"]}
    verified = people["Pegawai terverifikasi QA"]
    assert verified["employee_id"] == person["id"] and verified["row_count"] == 2
    assert people["Nama sumber QA"]["employee_id"] is None
    assert people["Hari efektif belum ada"]["fte"] is None

    filtered = ok(client.get(API, params={"q": "alias lama"}))
    assert len(filtered["people"]) == 1
    assert Decimal(filtered["summary"]["fte"]) == Decimal("0.3")
    old = ok(client.get(API, params={"month": "2026-09"}))
    assert old["month"] == "2026-09-01" and Decimal(old["summary"]["fte"]) == Decimal("0.25")
    empty = ok(client.get(API, params={"month": "2026-12"}))
    assert empty["people"] == [] and empty["summary"]["fte"] is None
    assert client.get(API, params={"month": "2026-13"}).status_code == 422

    access(client, "finance")
    assert client.get(API).status_code == 403


def test_biu_staff_workbook_counts_shared_orders_and_preserves_actual_hours(client):
    from onwrd.biu_staff import StaffBundle, apply_staff_bundle

    last = date(2026, 10, 1)
    first = date(2026, 9, 1)
    codes = ("99999999900001", "99999999900002")
    member = create(client, "employees", name="Pegawai sumber QA", npp="QA001")
    unrelated = create(client, "employees", name="Pegawai luar BIU QA")
    owner = master(client, "PIK-TKDN")
    organization = ok(client.get("/api/records/org_units"))["items"]
    semarang = next(item for item in organization if item["name"] == "Cabang Semarang")
    for code in codes:
        create(client, "orders", title="Order QA BIU", erp_no=code, portfolio_id=owner[0],
               service_id=owner[1], customer_id=owner[2], unit_id=semarang["id"])
    person = {"name": member["name"], "position": "Inspector 3",
              "staff_portfolio": "Perdagangan, Industri & Kelautan",
              "service_area": "Tingkat Kandungan Dalam Negeri"}
    base = {"npp": "QA001", "source_person": member["name"], "basis": "workbook",
            "quantity": Decimal(1), "hours": Decimal(8), "person_days": Decimal(1),
            "effective_days": Decimal(16), "fte": Decimal("0.0625")}
    notes = [
        dict(base, source_row=3, month=last, source_orders="; ".join(codes)),
        dict(base, source_row=4, month=first, source_orders=codes[0]),
    ]
    bundle = StaffBundle("uji.xlsx", "qa-staff", {"QA001": person}, notes, [], {})
    with transaction() as conn:
        one = apply_staff_bundle(conn, bundle)
        again = apply_staff_bundle(conn, bundle)
        assert one["fte_order_links"] == 3
        assert one["employees_updated"] == 1 and not one["employees_inserted"]
        assert again["already_imported"] and one["import_id"] == again["import_id"]

    assert ok(client.get("/api/records/meta"))["biu_workbook"]
    result = ok(client.get(API, params={"position": "Inspector", "service_area": "Kandungan"}))
    assert result["source"]["biu_staff"] and result["source"]["order_count"] == 2
    assert result["people"][0]["employee_id"] == member["id"]
    assert result["people"][0]["total_orders"] == 2
    assert Decimal(result["summary"]["workbook_hours"]) == 8
    assert Decimal(result["summary"]["workbook_fte"]) == Decimal("0.0625")
    assert result["summary"]["order_count"] == 2 and result["summary"]["actual_fte"] is None
    directory = ok(client.get("/api/records/employees", params={"biu_staff": "true"}))
    assert [item["id"] for item in directory["items"]] == [member["id"]]
    assert ok(client.get(f"/api/records/employees/{unrelated['id']}"))["item"]["archived"] is False


def test_personnel_history_uses_company_letters_and_leaves_ambiguous_dates_empty(client):
    person = create(client, "employees", name="Surveyor riwayat QA")
    refs = master(client, "PIK-TKDN")
    customer = create(client, "customers", name="PT. Sumber Berbeda QA")
    ids = ("99999999900003", "99999999900004", "99999999900005")
    jobs = [create(client, "orders", title="Pekerjaan histori QA", erp_no=erp,
                   portfolio_id=refs[0], service_id=refs[1], customer_id=cid)
            for erp, cid in zip(ids, (refs[2], customer["id"], customer["id"]))]
    with transaction() as conn:
        run = new_id(conn, s.imports, {"dataset": DATASET, "filename": "qa.xlsx", "sha256": "history-qa", "summary": {}})
        source = [(0, "PT Pelanggan uji", 10), (0, "Pelanggan uji", 11),
                  (1, "Sumber Berbeda QA", 10), (2, "Sumber Berbeda QA", 10), (None, None, None)]
        for i, (key, company, month_number) in enumerate(source):
            observation = new_id(conn, s.fte_observation, {
                "source_key": f"hist-{i}", "import_id": run, "source_row": i + 3,
                "employee_id": person["id"], "source_person": person["name"],
                "source_orders": ids[key] if key is not None else None, "source_customer": company,
                "month": date(2026, month_number, 1) if month_number else None,
                "work": "Lingkup sumber", "basis": "workbook", "hours": 8,
            })
            if key is not None:
                conn.execute(s.fte_order_link.insert().values(observation_id=observation, order_id=jobs[key]["id"]))
        for i, (recipient, day, subject) in enumerate((
            ("PT. PELANGGAN UJI", "2026-10-05", "Survey TKDN"),
            ("Pelanggan uji", "2026-10-02", "Opening Meeting"),
            ("PT Sumber Berbeda QA", "2026-10-12", "Survey TKDN"),
        )):
            new_id(conn, s.source_reference, {
                "source_key": f"qa-letter-{i}", "dataset": "biu-tkdn-nomor-surat", "sheet": "TKDN",
                "row_no": i + 4, "label": f"QA-{i}", "source_data": {
                    "recipient": recipient, "letter_date": day, "letter_no": f"QA-{i}", "subject": subject,
                },
            })

    counts = ok(client.get(API + "/order-counts", params={"employee_id": person["id"]}))
    assert counts[str(person["id"])] == {"orders": 3, "without_erp": 1}
    endpoint = API + f"/history/{person['id']}"
    result = ok(client.get(endpoint))
    assert result["orders"] == 3 and result["total"] == 4 and Decimal(result["workbook_hours"]) == 40
    rows = {row["erp_no"]: row for row in result["items"]}
    assert rows[ids[0]]["assigned_on"] == "2026-10-05"
    assert rows[ids[0]]["periods"] == ["2026-10-01", "2026-11-01"]
    assert rows[ids[0]]["letter_no"] == "QA-0"
    assert all(rows[key]["assigned_on"] is None for key in (*ids[1:], None))
    assert rows[None]["customer"] is None and rows[None]["periods"] == []

    draft = create(client, "assignments", order_id=jobs[0]["id"], employee_id=person["id"],
                   assignment_role="Surveyor", start_on="2026-10-05", letter_no="QA-0")
    assert draft["end_on"] is None
    assert ok(client.get(f"/api/assignments/{draft['id']}/check"))["period_complete"] is False
    decision = f"/api/records/assignments/{draft['id']}/actions/approve"
    assert client.post(decision, json={"version": draft["version"]}).status_code == 409
    complete = edit(client, "assignments", draft, end_on="2026-10-06")
    assert action(client, "assignments", complete, "approve")["status"] == "disetujui"
    access(client, "finance")
    assert client.get(endpoint).status_code == 403
