"""Personnel order history from workbook evidence and the TKDN letter register."""

from collections import defaultdict
from datetime import date
from decimal import Decimal
import re

from fastapi import APIRouter, Depends, Query
from sqlalchemy import and_, select

from . import schema as s
from .access import restriction, visible
from .auth import current_user
from .biu import latest_staff_fte
from .biu_import import DATASET, exact_person
from .biu_staff import order_numbers
from .common import allowed, as_json, can_access, one
from .db import connection

router = APIRouter(prefix="/analytics/personnel-fte", tags=["analytics"])
LETTERS = "biu-tkdn-nomor-surat"
SURVEY = re.compile(r"\bsurve[yi]\b|verifikasi lapangan", re.IGNORECASE)


def company_key(value):
    return re.sub(r"^(?:perseroan terbatas(?: badan)?|pt|cv)\s+|\s+(?:pt|cv)$", "", exact_person(value)).strip()


def observation_rows(conn, employees=None):
    f, run = s.fte_observation.c, s.imports.c
    batch = conn.scalar(select(latest_staff_fte()))
    clauses = [run.id == batch if batch else run.dataset == DATASET, f.employee_id.is_not(None)]
    if employees is not None:
        clauses += [f.employee_id.in_(employees), visible(s.fte_observation)]
    return conn.execute(select(
        f.id, f.employee_id, f.source_orders, f.source_customer, f.work, f.month, f.hours, f.basis,
    ).select_from(s.fte_observation.join(s.imports)).where(*clauses)).mappings().all()


def order_records(conn, observations):
    l, o, c = s.fte_order_link.c, s.order.c, s.customer.c
    joins = s.fte_order_link.join(s.order, l.order_id == o.id).outerjoin(
        s.customer, and_(o.customer_id == c.id, visible(s.customer)),
    )
    stmt = select(l.observation_id, o.id, o.erp_no, o.title, c.name.label("customer")).select_from(joins)
    linked = defaultdict(dict)
    for row in conn.execute(stmt.where(l.observation_id.in_([x["id"] for x in observations]), visible(s.order))).mappings():
        linked[row["observation_id"]][row["erp_no"]] = row
    return linked


def histories(observations, linked, scoped, customer_access):
    history = defaultdict(dict)
    for row in observations:
        orders = linked.get(row["id"], {})
        erps = set(orders)
        erps.discard(None)
        if not scoped:
            erps.update(order_numbers(row["source_orders"]))
        if not erps and scoped:
            continue
        person = history[row["employee_id"]]
        for erp in sorted(erps) if erps else (None,):
            order = orders.get(erp)
            customer = (order["customer"] if order else None)
            if not customer and customer_access and not scoped:
                customer = row["source_customer"]
            key = erp or "row-" + str(row["id"])
            item = person.setdefault(key, {
                "erp_no": erp, "order_id": None, "customer": customer, "work": row["work"],
                "periods": set(), "assigned_on": None, "letter_no": None,
            })
            if order:
                item.update(order_id=order["id"], work=order["title"] or item["work"])
                if order["customer"]:
                    item["customer"] = order["customer"]
            if row["month"]:
                item["periods"].add(row["month"])
    return history


def letter_candidates(conn):
    r = s.source_reference.c
    by_company = defaultdict(set)
    for info in conn.scalars(select(r.source_data).where(r.dataset == LETTERS)):
        recipient = company_key(info.get("recipient"))
        try:
            day = date.fromisoformat(info.get("letter_date") or "")
        except (TypeError, ValueError):
            continue
        if recipient and info.get("letter_no") and SURVEY.search(info.get("subject") or ""):
            by_company[recipient, day.replace(day=1)].add((day, info["letter_no"], info.get("order_id")))
    return by_company


def find_dates(conn, items):
    if not items:
        return
    # Count every reported ERP in a company/month before choosing a letter. Filtering
    # the directory to one person must not make a competing order disappear.
    all_rows = observation_rows(conn)
    by_company = defaultdict(set)
    unnumbered_work = defaultdict(set)
    for row in all_rows:
        company = company_key(row["source_customer"])
        if company and row["month"]:
            key = company, row["month"]
            numbers = order_numbers(row["source_orders"])
            if numbers:
                by_company[key].update(numbers)
            elif row["work"]:
                unnumbered_work[key].add(exact_person(row["work"]))
    letters = letter_candidates(conn)
    for item in items:
        company = company_key(item["customer"])
        candidates = set()
        for month in item["periods"]:
            key = (company, month)
            for day, number, order_id in letters[key]:
                if order_id is not None:
                    matched = order_id == item["order_id"]
                else:
                    work = exact_person(item["work"])
                    if item["erp_no"] is not None:
                        matched = by_company[key] == {item["erp_no"]} and unnumbered_work[key] <= {work}
                    else:
                        matched = bool(work) and not by_company[key] and unnumbered_work[key] == {work}
                if matched:
                    candidates.add((day, number))
        days = {day for day, _ in candidates}
        if len(days) == 1:
            item["assigned_on"] = next(iter(days))
            numbers = {number for _, number in candidates}
            if len(numbers) == 1:
                item["letter_no"] = next(iter(numbers))


@router.get("/order-counts")
def workbook_order_counts(
    employee_id: list[int] = Query(max_length=100), conn=Depends(connection), user=Depends(current_user),
):
    allowed(s.RESOURCES["employees"], user)
    allowed(s.RESOURCES["fte_observations"], user)
    e = s.employee.c
    employees = conn.scalars(select(e.id).where(e.id.in_(employee_id), visible(s.employee))).all()
    rows = observation_rows(conn, employees)
    data = histories(rows, order_records(conn, rows), bool(restriction(user)), False)
    return {str(person): {"orders": sum(item["erp_no"] is not None for item in items.values()),
                          "without_erp": sum(item["erp_no"] is None for item in items.values())}
            for person, items in data.items()}


@router.get("/history/{employee_id}")
def workbook_history(
    employee_id: int, limit: int = Query(10, ge=1, le=50), offset: int = Query(0, ge=0),
    conn=Depends(connection), user=Depends(current_user),
):
    allowed(s.RESOURCES["employees"], user)
    allowed(s.RESOURCES["fte_observations"], user)
    one(conn, s.employee, employee_id, include_archived=True)
    scoped = bool(restriction(user))
    customer_access = can_access(s.RESOURCES["customers"], user)
    rows = observation_rows(conn, [employee_id])
    items = list(histories(rows, order_records(conn, rows), scoped, customer_access).get(employee_id, {}).values())
    find_dates(conn, items)
    for item in items:
        item["periods"] = sorted(item["periods"])
    items.sort(key=lambda row: (row["assigned_on"] or max(row["periods"], default=date.min),
                                row["periods"], row["erp_no"] or ""), reverse=True)
    hours = [row["hours"] for row in rows if row["hours"] is not None and row["basis"] == "workbook"]
    return as_json({
        "orders": sum(item["erp_no"] is not None for item in items),
        "without_erp": sum(item["erp_no"] is None for item in items),
        "workbook_hours": sum(hours, Decimal(0)) if hours and not scoped else None,
        "total": len(items), "items": items[offset:offset + limit],
    })
