from datetime import date, timedelta
from decimal import Decimal

from onwrd.common import local_today
from onwrd.forecast import statistical_forecast
from onwrd.order_finance import after_months

from .test_onwrd import R, action, create, master, ok, order


def test_statistical_backtest_excludes_target_and_handles_zero():
    first = date(2025, 1, 1)
    data = {after_months(first, i): Decimal(0) for i in range(8)}
    result = statistical_forecast(data, after_months(first, 8))
    assert result["value"] == 0
    assert all(metric["wape"] is None for metric in result["metrics"].values())
    gap = dict(data)
    gap.pop(after_months(first, 5))
    assert statistical_forecast(gap, after_months(first, 8))["value"] is None


def test_bottom_up_prevents_double_count_and_persists_snapshot(client):
    refs = master(client, "QA-FORECAST-INT", uses_siinas=False)
    as_of = local_today()
    next_month = after_months(as_of.replace(day=1), 1)
    same = next_month.isoformat()
    end = (after_months(next_month, 1) - timedelta(days=1)).isoformat()
    tracked = order(client, refs, "FORE-INT", contract_value=1000)
    actual = create(client, "revenue_actuals", order_id=tracked["id"], portfolio_id=refs[0], reference="QA-RECOG-1",
                    recognized_on=as_of.isoformat(), amount=200, evidence="Jurnal uji")
    action(client, "revenue_actuals", actual, "recognize")
    create(client, "backlog_recognition", order_id=tracked["id"], from_on=same, to_on=end, portion=100,
           status="divalidasi", assumption="Pengakuan pada bulan target", source_ref="Asumsi Finance QA")
    values = dict(customer_id=refs[2], service_id=refs[1], amount=500, probability=50,
                  probability_basis="Riwayat konversi uji", recognition_from=same, recognition_to=end)
    create(client, "prospects", title="Prospek terbuka", status="terkualifikasi", **values)
    won = create(client, "prospects", title="Prospek sudah menang", status="menang", **values)
    action(client, "prospects", won, "convert", erp_no=tracked["erp_no"])
    args = {"month": same}
    data = ok(client.get("/api/intelligence/forecast", params=args))
    assert data["actual"] is None
    assert all(Decimal(data[field]) == number for field, number in (("backlog", 800), ("pipeline", 250), ("bottom_up", 1050)))
    saved = ok(client.post("/api/intelligence/forecast/snapshots", json=dict(args, name="QA")), 201)
    assert ok(client.get(R + f"forecast_snapshots/{saved['id']}"))["item"]["result"] == saved["report"]
    position = ok(client.get("/api/intelligence/finance-position", params={"month": as_of.replace(day=1).isoformat()}))
    assert position["contributions"][0]["direct_margin"] is None
    create(client, "project_costs", order_id=tracked["id"], reference="QA-COST-1",
           incurred_on=as_of.isoformat(), amount=40, kind="langsung", status="divalidasi", source_ref="QA biaya")
    create(client, "project_cost_reviews", order_id=tracked["id"], month=as_of.replace(day=1).isoformat(),
           direct_complete=True, source_ref="QA kelengkapan")
    position = ok(client.get("/api/intelligence/finance-position", params={"month": as_of.replace(day=1).isoformat()}))
    assert Decimal(position["contributions"][0]["direct_contribution"]) == 160
    assert position["contributions"][0]["operating_profit"] is None
