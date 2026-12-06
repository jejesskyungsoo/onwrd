"""Monthly personnel FTE derived from the BIU consolidation workbook."""

from collections import defaultdict
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select

from . import schema as s
from .access import visible
from .auth import current_user
from .biu import latest_staff_fte
from .biu_import import DATASET
from .biu_staff import order_numbers
from .common import allowed, as_json, fail
from .db import connection

router = APIRouter(prefix="/analytics", tags=["analytics"])
BASES = ("aktual", "estimasi", "workbook")
ZERO = Decimal(0)
PRECISION = Decimal("0.000001")


def month_key(raw):
    if not raw:
        return None
    try:
        month = date.fromisoformat(raw + "-01")
    except ValueError:
        fail("Isi periode dengan format YYYY-MM, misalnya 2026-10.")
    return month


def identity(row):
    return ("employee", row["employee_id"]) if row["employee_id"] is not None else ("source", row["source_person"].casefold())


def fte_value(row):
    days, capacity = row["person_days"], row["effective_days"]
    if row["month"] and row["basis"] in BASES and days is not None and days >= 0 and capacity and capacity > 0:
        return days / capacity
    return None


def count_orders(rows):
    return len({(identity(row), erp) for row in rows for erp in order_numbers(row["source_orders"])})


def summarize(rows):
    values = [(row, fte_value(row)) for row in rows]
    usable = [(row, value) for row, value in values if value is not None]
    totals = {basis: [value for row, value in usable if row["basis"] == basis] for basis in BASES}
    verified = [(row, value) for row, value in usable if row["employee_id"] is not None]
    missing_people = [row for row in rows if row["employee_id"] is None]

    def display_sum(items):
        return sum(items, ZERO).quantize(PRECISION) if items else None

    capacities = {row["effective_days"] for row, _ in usable}
    return {
        "fte": display_sum([value for _, value in usable]),
        "actual_fte": display_sum(totals["aktual"]),
        "estimated_fte": display_sum(totals["estimasi"]),
        "workbook_fte": display_sum(totals["workbook"]),
        "workbook_hours": display_sum([row["hours"] for row, _ in usable
                                        if row["basis"] == "workbook" and row["hours"] is not None]),
        "order_count": count_orders(rows),
        "linked_fte": display_sum([value for _, value in verified]),
        "unlinked_fte": display_sum([value for row, value in usable if row["employee_id"] is None]),
        "person_days": display_sum([row["person_days"] for row, _ in usable]),
        "effective_days": next(iter(capacities)) if len(capacities) == 1 else None,
        "people": len({identity(row) for row, _ in usable}),
        "linked_people": len({row["employee_id"] for row, _ in verified}),
        "row_count": len(rows),
        "calculated_rows": len(usable),
        "unlinked_rows": len(missing_people),
    }


@router.get("/personnel-fte")
def personnel_fte(
    q: str = Query("", max_length=120), month: str | None = Query(None, max_length=7),
    position: str = Query("", max_length=120), portfolio: str = Query("", max_length=120),
    service_area: str = Query("", max_length=120), conn=Depends(connection), user=Depends(current_user),
):
    allowed(s.RESOURCES["fte_observations"], user)
    requested_month = month_key(month)
    f, e, run = s.fte_observation.c, s.employee.c, s.imports.c
    staff_batch = conn.scalar(select(latest_staff_fte()))
    terms = [visible(s.fte_observation), run.id == staff_batch if staff_batch else run.dataset == DATASET]
    if staff_batch:
        terms.extend((e.biu_roster.is_(True), e.archived.is_(False), visible(s.employee)))
    for term, column in ((position, e.position), (portfolio, e.staff_portfolio), (service_area, e.service_area)):
        if term.strip():
            terms.append(column.icontains(term.strip(), autoescape=True))
    rows = conn.execute(select(
        f.employee_id, e.name.label("employee"), f.source_person, f.month, f.basis, f.hours, f.source_orders,
        e.position, e.staff_portfolio, e.service_area, f.person_days, f.effective_days, run.filename,
    ).select_from(s.fte_observation.join(s.imports).outerjoin(s.employee, f.employee_id == e.id))
        .where(*terms).order_by(f.id)).mappings().all()

    dated = [row["month"] for row in rows if row["month"]]
    measured = [row["month"] for row in rows if fte_value(row) is not None]
    latest = max(measured or dated, default=None)
    chosen = requested_month or latest
    needle = q.casefold().strip()
    matching_people = {identity(row) for row in rows if needle in row["source_person"].casefold()
                       or needle in (row["employee"] or "").casefold()} if needle else None
    matches = [row for row in rows if matching_people is None or identity(row) in matching_people]
    by_month = defaultdict(list)
    by_person = defaultdict(list)
    history = defaultdict(list)
    for row in matches:
        history[identity(row)].append(row)
        if row["month"]:
            by_month[row["month"]].append(row)
            if row["month"] == chosen:
                by_person[identity(row)].append(row)
    employees = []
    for group in by_person.values():
        first = group[0]
        employees.append({
            "employee_id": first["employee_id"],
            "name": first["employee"] or first["source_person"],
            "source_name": first["source_person"], "position": first["position"],
            "staff_portfolio": first["staff_portfolio"], "service_area": first["service_area"],
            "total_orders": count_orders(history[identity(first)]),
            **summarize(group),
        })
    employees.sort(key=lambda row: (row["fte"] is None, -(row["fte"] or ZERO), row["name"].casefold(),
                                    row["employee_id"] or 0))
    return as_json({
        "month": chosen, "latest_month": latest, "query": q,
        "summary": summarize(by_month.get(chosen, [])),
        "months": [dict(month=period, **summarize(group)) for period, group in sorted(by_month.items())],
        "people": employees,
        "source": {"filename": rows[0]["filename"] if rows else None, "portfolio": "PIK", "service": "TKDN",
                   "biu_staff": bool(staff_batch), "rows": len(matches), "order_count": count_orders(matches),
                   "without_month": sum(row["month"] is None for row in matches)},
    })
