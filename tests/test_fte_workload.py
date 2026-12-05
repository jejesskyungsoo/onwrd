from datetime import date
from decimal import Decimal

from onwrd import schema as s
from onwrd.biu_import import DATASET
from onwrd.common import new_id
from onwrd.db import transaction
from tests.test_onwrd import access, create, master, ok, order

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
