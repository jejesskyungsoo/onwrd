"""Separate statistical benchmark and bottom-up commercial forecasts."""

from calendar import monthrange
from datetime import date, timedelta
from decimal import Decimal

from fastapi import APIRouter, Body, Depends, Query
from sqlalchemy import func, select

from . import schema as s
from .access import visible
from .auth import current_user
from .commercial import OPEN_PIPELINE
from .common import allowed, as_json, can_access, fail, local_today, log, new_id, one, parse_field, required_text
from .continuity import active_rows
from .db import connection, transaction
from .order_finance import after_months

router = APIRouter(prefix="/intelligence", tags=["financial intelligence"])
ZERO = Decimal(0)
ONE = Decimal(1)


def sum_present(values):
    clean = [value for value in values if value is not None]
    return sum(clean, ZERO) if clean else None


def month_end(month):
    return month.replace(day=monthrange(month.year, month.month)[1])


def money_rate(numerator, denominator):
    return numerator / denominator * 100 if numerator is not None and denominator is not None and denominator > 0 else None


def predict(history, model):
    if model == "naive":
        return history[-1]
    if model == "seasonal_naive":
        return history[-12]
    if model == "moving_average_3":
        return sum(history[-3:], ZERO) / 3
    level = history[0]
    alpha = Decimal("0.4")
    for value in history[1:]:
        level = alpha * value + (ONE - alpha) * level
    return level


def statistical_forecast(history, target):
    if not history:
        return {"value": None, "status": "Histori bulanan resmi belum tersedia."}
    latest = max(history)
    sequence = []
    date_key = latest
    while date_key in history:
        sequence.append(history[date_key])
        date_key = after_months(date_key, -1)
    sequence.reverse()
    if len(sequence) < 6 or target <= latest:
        return {"value": None, "status": "Perlu enam bulan berurutan sebelum bulan target.", "history_months": len(sequence)}
    models = ["naive", "moving_average_3", "exponential_smoothing"]
    if len(sequence) >= 15:
        models.append("seasonal_naive")
    window = max(12 if "seasonal_naive" in models else 4, len(sequence) - 12)
    outcomes = {}
    for model in models:
        errors = [predict(sequence[:index], model) - sequence[index] for index in range(window, len(sequence))]
        count = len(errors)
        abs_error = sum(map(abs, errors), ZERO)
        decisions = sum(map(abs, sequence[window:]), ZERO)
        outcomes[model] = {
            "mae": abs_error / count,
            "rmse": (sum((value * value for value in errors), ZERO) / count).sqrt(),
            "wape": money_rate(abs_error, decisions), "bias": sum(errors, ZERO) / count,
        }
    selected = min(models, key=lambda name: (outcomes[name]["mae"], outcomes[name]["rmse"], name))
    forecast_steps = (target.year - latest.year) * 12 + target.month - latest.month
    future = list(sequence)
    for _ in range(forecast_steps):
        future.append(predict(future, selected))
    return {"value": future[-1], "model": selected, "metrics": outcomes, "backtests": len(sequence) - window,
            "history_months": len(sequence), "latest_month": latest, "horizon_months": forecast_steps}


def recognition_portion(first, last, target_first, target_last, cutoff):
    if not first or not last:
        return None
    remaining_first = max(first, cutoff + timedelta(days=1))
    if remaining_first > last:
        return ZERO
    overlap = min(last, target_last) - max(remaining_first, target_first)
    return Decimal(max(0, overlap.days + 1)) / ((last - remaining_first).days + 1)


def period_total(conn, first, last):
    a = s.revenue_actual.c
    return conn.scalar(select(func.sum(a.amount)).where(
        *active_rows(s.revenue_actual), a.status == "diakui", a.recognized_on.between(first, last),
    ))


def backlog_rows(conn, cutoff):
    t, a, br = s.order.c, s.revenue_actual.c, s.backlog_recognition.c
    journal = select(a.order_id, func.sum(a.amount).label("booked")).where(
        *active_rows(s.revenue_actual), a.status == "diakui", a.recognized_on <= cutoff,
        a.order_id.is_not(None),
    ).group_by(a.order_id).subquery()
    rows = conn.execute(select(
        t.id, t.erp_no, t.title, t.contract_value, journal.c.booked, br.from_on, br.to_on,
        br.portion, br.assumption, br.source_ref,
    ).select_from(s.order.outerjoin(journal, t.id == journal.c.order_id).outerjoin(s.backlog_recognition,
        (br.order_id == t.id) & br.archived.is_(False) & (br.status == "divalidasi")
    )).where(*active_rows(s.order), t.erp_no.is_not(None), t.status != "batal")).mappings()
    return [dict(row, remaining=max(ZERO, row["contract_value"] - (row["booked"] or ZERO))
                 if row["contract_value"] is not None else None) for row in rows]


def forecast_report(conn, month, scenario_id, user):
    as_of = local_today()
    if month.day != 1 or not 2001 <= month.year <= min(2100, as_of.year + 5):
        fail("Gunakan tanggal awal bulan dalam rentang forecast yang tersedia.")
    scenario = one(conn, s.forecast_scenario, scenario_id) if scenario_id else None
    default = {"name": "Dasar", "backlog_factor": ONE, "pipeline_factor": ONE}
    assumptions = {key: scenario[key] if scenario else value for key, value in default.items()}
    month_stop = month_end(month)
    last_closed = min(month, as_of.replace(day=1))
    a = s.revenue_actual.c
    monthly = {}
    for day, amount in conn.execute(select(a.recognized_on, a.amount).where(
        *active_rows(s.revenue_actual), a.status == "diakui", a.recognized_on < last_closed,
        a.recognized_on >= after_months(last_closed, -60),
    )):
        key = day.replace(day=1)
        monthly[key] = monthly.get(key, ZERO) + amount
    benchmark = statistical_forecast(monthly, month)
    actual = period_total(conn, month, min(as_of, month_stop))
    backlog = backlog_rows(conn, as_of)
    state = {"unknown_contract": 0, "backlog_without_schedule": 0, "pipeline_without_assumption": 0}
    expected_orders = []
    for row in backlog:
        remaining = row["remaining"]
        if remaining is None:
            state["unknown_contract"] += 1
            continue
        if not remaining:
            continue
        share = recognition_portion(row["from_on"], row["to_on"], month, month_stop, as_of)
        if share is None:
            state["backlog_without_schedule"] += 1
        else:
            expected_orders.append(remaining * row["portion"] / 100 * share * assumptions["backlog_factor"])
    expected_pipeline = []
    if can_access(s.RESOURCES["prospects"], user):
        p = s.prospect.c
        for row in conn.execute(select(s.prospect).where(
            *active_rows(s.prospect), p.status.in_(OPEN_PIPELINE), p.converted_order_id.is_(None),
        )).mappings():
            if (row["recognition_to"] and row["recognition_to"] < month) or (row["recognition_from"] and row["recognition_from"] > month_stop):
                continue
            share = recognition_portion(row["recognition_from"], row["recognition_to"], month, month_stop, as_of)
            if row["amount"] is None or row["probability"] is None or not row["probability_basis"] or share is None:
                state["pipeline_without_assumption"] += 1
                continue
            probability = min(ONE, row["probability"] / 100 * assumptions["pipeline_factor"])
            expected_pipeline.append(row["amount"] * probability * share)
    backlog_value, pipeline_value = sum_present(expected_orders), sum_present(expected_pipeline)
    bottom = sum_present((actual, backlog_value, pipeline_value))
    return {
        "month": month, "as_of": as_of, "currency": "IDR", "statistical": benchmark, "assumptions": assumptions,
        "actual": actual, "backlog": backlog_value, "pipeline": pipeline_value, "bottom_up": bottom,
        "missing": state, "basis": "Jurnal resmi, rencana pengakuan Finance, dan probabilitas peluang yang terdokumentasi",
        "pipeline_accessible": can_access(s.RESOURCES["prospects"], user),
        "variance": actual - benchmark["value"] if actual is not None and benchmark["value"] is not None and month_stop <= as_of else None,
    }


@router.get("/forecast")
def forecast(month: date, scenario: int | None = Query(None, ge=1), conn=Depends(connection), user=Depends(current_user)):
    allowed(s.RESOURCES["revenue_actuals"], user)
    return as_json(forecast_report(conn, month, scenario, user))


@router.post("/forecast/snapshots", status_code=201)
def save_forecast(data: dict = Body(), user=Depends(current_user)):
    allowed(s.RESOURCES["revenue_actuals"], user, True)
    month = parse_field(s.f("month", "Bulan target", "date", required=True), data.get("month"))
    name = required_text(data.get("name"), "Nama snapshot")
    scenario = parse_field(s.ref("scenario_id", "Skenario", "forecast_scenarios"), data.get("scenario"))
    with transaction() as conn:
        report = forecast_report(conn, month, scenario, user)
        saved = new_id(conn, s.forecast_snapshot, {
            "name": name, "month": month, "as_of": report["as_of"], "user_id": user["id"], "scenario_id": scenario,
            "scope_unit_id": user.get("scope_unit_id"), "scope_portfolio_id": user.get("scope_portfolio_id"),
            "result": as_json(report), "created_by": user["username"], "updated_by": user["username"], "source_ref": report["basis"],
        })
        log(conn, user["username"], "forecast-snapshot", "forecast_snapshots", saved)
        return as_json({"id": saved, "report": report})


@router.get("/finance-position")
def finance_position(month: date, conn=Depends(connection), user=Depends(current_user)):
    allowed(s.RESOURCES["revenue_actuals"], user)
    if month.day != 1:
        fail("Gunakan tanggal pertama bulan.")
    last = min(month_end(month), local_today())
    o, a, cost, review = s.order.c, s.revenue_actual.c, s.project_cost.c, s.project_cost_review.c
    total = backlog_rows(conn, local_today())
    revenue_by_project = conn.execute(select(a.order_id, func.sum(a.amount)).where(
        *active_rows(s.revenue_actual), a.status == "diakui", a.order_id.is_not(None), a.recognized_on.between(month, last),
    ).group_by(a.order_id)).all()
    complete = {row.order_id: row for row in conn.execute(select(review.order_id, review.direct_complete,
        review.operating_complete).where(*active_rows(s.project_cost_review), review.month == month))}
    costs = {(row.order_id, row.kind): row.amount for row in conn.execute(select(cost.order_id,
        cost.kind, func.sum(cost.amount).label("amount")).where(*active_rows(s.project_cost), cost.status == "divalidasi",
        cost.incurred_on.between(month, last)).group_by(cost.order_id, cost.kind))}
    rows = []
    order_names = dict(conn.execute(select(o.id, o.erp_no).where(visible(s.order), o.id.in_([x[0] for x in revenue_by_project]))).all())
    for order_id, revenue in revenue_by_project:
        declaration = complete.get(order_id)
        direct = costs.get((order_id, "langsung"), ZERO) if declaration and declaration.direct_complete else None
        operating = costs.get((order_id, "operasi"), ZERO) if declaration and declaration.operating_complete else None
        contribution = revenue - direct if direct is not None else None
        profit = revenue - direct - operating if direct is not None and operating is not None else None
        rows.append({"id": order_id, "number": order_names.get(order_id), "revenue": revenue,
                     "direct_cost": direct, "direct_contribution": contribution, "direct_margin": money_rate(contribution, revenue),
                     "operating_profit": profit, "operating_margin": money_rate(profit, revenue)})
    backlog = sorted((row for row in total if row["remaining"]), key=lambda row: (-(row["remaining"]), row["id"]))
    return as_json({
        "month": month, "actual_cutoff": last if month <= last else None, "currency": "IDR",
        "backlog_total": sum_present([row["remaining"] for row in total]),
        "unknown_contract": sum(row["remaining"] is None for row in total),
        "backlog_items": [{key: row[key] for key in ("id", "erp_no", "title", "contract_value", "booked", "remaining", "from_on", "to_on")}
                          for row in backlog[:100]], "backlog_count": len(backlog),
        "contributions": sorted(rows, key=lambda row: (-(row["revenue"] or ZERO), row["id"]))[:100],
    })

@router.get("/forecast/snapshots/{snapshot_id}/evaluation")
def evaluate_snapshot(snapshot_id: int, conn=Depends(connection), user=Depends(current_user)):
    allowed(s.RESOURCES["forecast_snapshots"], user)
    allowed(s.RESOURCES["revenue_actuals"], user)
    row = one(conn, s.forecast_snapshot, snapshot_id)
    if (row["scope_unit_id"], row["scope_portfolio_id"]) != (user.get("scope_unit_id"), user.get("scope_portfolio_id")):
        fail("Evaluasi snapshot memerlukan cakupan yang sama.")
    if user.get("scope_personal") or row["scope_unit_id"] or row["scope_portfolio_id"]:
        if row["user_id"] != user["id"]:
            fail("Evaluasi snapshot terbatas ke pembuat pada cakupan ini.", 403)
    first, cutoff = row["month"], min(local_today(), month_end(row["month"]))
    report = row["result"]
    actual = period_total(conn, first, cutoff)
    benchmark = report["statistical"]["value"]
    bottom = report["bottom_up"]
    closed = cutoff == month_end(first)
    return as_json({"id": snapshot_id, "month": first, "cutoff": cutoff if cutoff >= first else None,
                    "currency": "IDR", "actual": actual, "statistical": benchmark, "bottom_up": bottom,
                    "statistical_variance": actual - Decimal(benchmark) if closed and actual is not None and benchmark is not None else None,
                    "bottom_up_variance": actual - Decimal(bottom) if closed and actual is not None and bottom is not None else None})
