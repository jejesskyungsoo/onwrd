"""Actual hours, planned capacity, and traceable activity estimates."""

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select

from . import schema as s
from .access import visible
from .actual_workload import actual_work, period
from .auth import current_user
from .common import allowed, as_json, fail, local_today
from .db import connection
from .personnel import assignment_requirements, competence_rows, evaluate_competence
from .workdays import calendar_overrides, is_workday

router = APIRouter(prefix="/intelligence", tags=["workforce"])
ZERO = Decimal(0)
STANDARD = Decimal(8)


def workload_inequality(values):
    ranked = sorted(values)
    count = len(ranked)
    total = sum(ranked, ZERO)
    if not count or not total:
        return {"gini": None, "cv": None, "comparable": count}
    average = total / count
    variance = sum((value - average) ** 2 for value in ranked) / count
    gini = sum((2 * rank - count - 1) * value for rank, value in enumerate(ranked, 1)) / (count * total)
    return {"gini": gini, "cv": variance.sqrt() / average, "comparable": count}


def hours_per_employee(conn, entity, date_field, base, conditions, first, last):
    a, fields = s.assignment.c, entity.c
    query = select(a.employee_id, fields[date_field], func.sum(fields.hours)).select_from(
        base.join(entity, fields.assignment_id == a.id)
    ).where(*conditions, fields.archived.is_(False), visible(entity),
            fields[date_field].between(first, last)).group_by(a.employee_id, fields[date_field])
    result = defaultdict(dict)
    for ident, day, hours in conn.execute(query):
        result[ident][day] = hours
    return result


def capacity_on(days, daily_hours, exceptions):
    if any(flag is None for flag in days.values()):
        return None
    return sum((max(ZERO, daily_hours - exceptions.get(day, ZERO)) for day, working in days.items()
                if working), ZERO)


def used_hours(days):
    return sum(days.values(), ZERO) if days else None


def percent(value, divisor):
    return 100 * value / divisor if value is not None and divisor else None


def coverage_for(conn, assignments, employees):
    requirements = {}
    certificates = competence_rows(conn, employees)
    eligible = matched = incomplete = unmapped = 0
    for row in assignments:
        key = (row.order_id, row.product_id, row.assignment_role)
        if key not in requirements:
            scope = (row.product_work_catalog, row.product_name) if row.product_id else None
            requirements[key] = assignment_requirements(conn, row.order_id, row.service_id, row.work_type_id,
                                                        row.catalog_product_id, row.assignment_role, assigned_product=scope)
        required = requirements[key]
        if not required:
            unmapped += 1
            continue
        eligible += 1
        result = evaluate_competence(required, certificates.get(row.employee_id, []), row.start_on, row.end_on)
        if result["score"] is None:
            incomplete += 1
        elif not result["missing"]:
            matched += 1
    return {"requiring": eligible, "matched": matched, "incomplete": incomplete, "unmapped": unmapped,
            "rate": percent(matched, eligible) if not incomplete and not unmapped else None}


@router.get("/capacity")
def capacity_report(
    start: date | None = Query(None, alias="from"), end: date | None = Query(None, alias="to"),
    portfolio: int | None = Query(None, ge=1), service: int | None = Query(None, ge=1),
    unit: int | None = Query(None, ge=1), coordinator: int | None = Query(None, ge=1),
    q: str = Query("", max_length=120), factor: Decimal = Query(Decimal(1), ge=Decimal("0.25"), le=3),
    conn=Depends(connection), user=Depends(current_user),
):
    allowed(s.RESOURCES["activities"], user)
    allowed(s.RESOURCES["workload_estimates"], user)
    first, last = period(start, end)
    if (last - first).days > 366:
        fail("Gunakan periode perencanaan maksimal 367 hari.")
    today = local_today()
    seen_until = min(last, today)
    a, o, e, p = s.assignment.c, s.order.c, s.employee.c, s.product.c
    order_filters = [o.archived.is_(False), visible(s.order)]
    order_filters.extend(col == value for col, value in (
        (o.portfolio_id, portfolio), (o.service_id, service), (o.unit_id, unit), (o.coordinator_id, coordinator),
    ) if value)
    selector = select(o.id).where(*order_filters).correlate(None)
    actual = actual_work(conn, first, last, q=q, order_filter=selector)
    person_ids = {row["id"] for row in actual["people"]}
    roster = dict(conn.execute(select(e.id, e.daily_hours).where(e.id.in_(person_ids))).all())
    base = s.assignment.join(s.order, a.order_id == o.id)
    conditions = [*order_filters, a.employee_id.in_(person_ids), a.archived.is_(False), visible(s.assignment)]
    authorized = [*conditions, a.status.in_(("disetujui", "berakhir"))]
    open_order = o.status.in_(("baru", "berjalan"))
    planned = hours_per_employee(conn, s.workload_plan, "work_day", base, [*authorized, open_order], first, last)
    ac, est = s.workload_allocation.c, s.workload_estimate.c
    estimated = hours_per_employee(conn, s.workload_allocation, "work_day",
        base.join(s.workload_estimate, est.order_id == o.id),
        [*conditions, open_order, est.archived.is_(False), ac.estimate_id == est.id], first, last)
    actual_daily = hours_per_employee(conn, s.activity, "work_day", base,
                                      [*authorized, s.activity.c.status == "disetujui"], first, seen_until)
    avail = s.availability.c
    exceptions = defaultdict(dict)
    for employee, day, lost in conn.execute(select(avail.employee_id, avail.day, func.max(avail.unavailable_hours)).where(
        avail.archived.is_(False), avail.employee_id.in_(person_ids), avail.day.between(first, last),
        visible(s.availability),
    ).group_by(avail.employee_id, avail.day)):
        exceptions[employee][day] = lost
    calendar = calendar_overrides(conn, first, last)
    days = {first + timedelta(days=i): is_workday(first + timedelta(days=i), calendar)
            for i in range((last - first).days + 1)}
    actual_days = {day: working for day, working in days.items() if day <= seen_until}
    standard = capacity_on(days, STANDARD, {})
    actual_standard = capacity_on(actual_days, STANDARD, {})
    assigned = conn.execute(select(
        a.employee_id, a.order_id, a.product_id, a.status, a.start_on, a.end_on, a.assignment_role,
        o.service_id, o.work_type_id, o.catalog_product_id, o.status.label("order_status"),
        p.catalog_product_id.label("product_work_catalog"), p.name.label("product_name"),
    ).select_from(base.outerjoin(s.product, p.id == a.product_id)).where(
        *authorized, a.start_on <= last, a.end_on >= first,
    )).all()
    assignments_by_person = defaultdict(list)
    for assignment in assigned:
        assignments_by_person[assignment.employee_id].append(assignment)
    summary = []
    for row in actual["people"]:
        ident = row["id"]
        capacity = capacity_on(days, roster[ident] or STANDARD, exceptions[ident])
        actual_capacity = capacity_on(actual_days, roster[ident] or STANDARD, exceptions[ident])
        planned_hours, estimate_hours = used_hours(planned[ident]), used_hours(estimated[ident])
        scaled = estimate_hours * factor if estimate_hours is not None else None
        hours = row["actual_hours"]
        month_values = defaultdict(lambda: defaultdict(Decimal))
        for field, inputs in (("estimated", estimated[ident]), ("planned", planned[ident]), ("actual", actual_daily[ident])):
            for day, value in inputs.items():
                month_values[day.strftime("%Y-%m")][field] += value
        person_assignments = assignments_by_person[ident]
        summary.append(dict(row, capacity_hours=capacity, actual_capacity_hours=actual_capacity,
                            capacity_assumed=roster[ident] is None,
                            planned_hours=planned_hours, estimated_hours=estimate_hours,
                            remaining_estimated_hours=used_hours({day: h for day, h in estimated[ident].items() if day > today}),
                            estimated_fte=estimate_hours / standard if estimate_hours is not None and standard else None,
                            actual_fte=hours / actual_standard if hours is not None and actual_standard else None,
                            projected_load=percent(scaled, capacity), planned_load=percent(planned_hours, capacity),
                            utilization=percent(hours, actual_capacity),
                            product_count=len({r.product_id for r in person_assignments if r.product_id}),
                            active_assignments=sum(r.status == "disetujui" and r.order_status in {"baru", "berjalan"}
                                                   for r in person_assignments),
                            monthly={month: dict(values) for month, values in month_values.items()}))
    summary.sort(key=lambda row: (row["projected_load"] is None, -(row["projected_load"] or ZERO), row["name"]))
    return as_json({
        "from": first, "to": last, "actual_cutoff": seen_until if actual_days else None,
        "standard_hours": standard, "actual_standard_hours": actual_standard, "sensitivity_factor": factor,
        "people": summary, "coverage": coverage_for(conn, assigned, person_ids),
        "distribution": workload_inequality([row["projected_load"] for row in summary if row["projected_load"] is not None]),
    })
