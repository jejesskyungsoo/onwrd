"""Actual employee time and unique work orders within the selected period."""

from calendar import monthrange
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import case, func, or_, select

from . import schema as s
from .access import visible
from .auth import current_user
from .biu import TKDN_SERVICE, biu_roster_scope, order_number
from .common import allowed, as_json, fail, local_today
from .db import connection
from .workdays import count_workdays, workday_deadline

router = APIRouter(prefix="/personnel", tags=["personnel"])
ZERO = Decimal(0)


def period(start, end):
    now = local_today()
    anchor = end or start or now
    first = start or anchor.replace(day=1)
    last = end or anchor.replace(day=monthrange(anchor.year, anchor.month)[1])
    if first > last or (last - first).days > 730:
        fail("Pilih periode workload yang valid hingga 731 hari.")
    return first, last


def actual_work(conn, start, end, *, person=None, unit=None, portfolio=None, q="", order_filter=None, biu_staff=False):
    cutoff = min(end, local_today())
    a, h, e, o = s.assignment.c, s.activity.c, s.employee.c, s.order.c
    employee_terms = [e.archived.is_(False), visible(s.employee)]
    if biu_staff:
        employee_terms.append(biu_roster_scope())
    if person:
        employee_terms.append(e.id == person)
    if q.strip():
        employee_terms.append(e.name.icontains(q.strip(), autoescape=True))

    people = conn.execute(select(e.id, e.name, e.position, e.staff_portfolio, e.service_area)
                          .where(*employee_terms).order_by(e.name, e.id)).mappings().all()
    potential = {row["id"] for row in people}

    terms = [
        visible(s.assignment), visible(s.order), a.archived.is_(False), o.archived.is_(False),
        a.status.in_(("disetujui", "berakhir")), a.employee_id.in_(potential),
    ]
    if unit:
        terms.append(o.unit_id == unit)
    if portfolio:
        terms.append(o.portfolio_id == portfolio)
    if order_filter is not None:
        terms.append(a.order_id.in_(order_filter))
    base = s.assignment.join(s.order)
    row_kind = (a.employee_id, a.order_id)
    totals = {}
    for row in conn.execute(select(
        *row_kind, order_number().label("order_number"), o.status, o.title, func.min(a.worked_on).label("worked_on"),
    ).select_from(base).where(*terms, a.worked_on.between(start, cutoff))
      .group_by(*row_kind, o.erp_no, o.draft_no, o.id, o.status, o.title)).mappings():
        totals[(row["employee_id"], row["order_id"])] = dict(row, hours=None, pending=0)

    for row in conn.execute(select(
        *row_kind, order_number().label("order_number"), o.status, o.title,
        func.sum(case((h.status == "disetujui", h.hours))).label("hours"),
        func.sum(case((h.status != "disetujui", 1), else_=0)).label("pending"), func.min(h.work_day).label("work_day"),
    ).select_from(base.join(s.activity, h.assignment_id == a.id)).where(
        *terms, h.archived.is_(False), h.work_day.between(start, cutoff),
    ).group_by(*row_kind, o.erp_no, o.draft_no, o.id, o.status, o.title)).mappings():
        item = totals.setdefault((row["employee_id"], row["order_id"]), dict(row, worked_on=row["work_day"]))
        item["hours"], item["pending"] = row["hours"], row["pending"]

    details = defaultdict(list)
    for item in totals.values():
        details[item["employee_id"]].append(item)
    workdays = count_workdays(conn, start, end)
    capacity = workdays * 8 if workdays is not None else None
    summary = []
    for row in people:
        orders = details[row["id"]]
        hours = [item["hours"] for item in orders if item["hours"] is not None]
        recorded = sum(hours, ZERO) if hours else None
        summary.append(dict(row, order_count=len(orders), actual_hours=recorded,
                            incomplete_orders=sum(item["hours"] is None or bool(item["pending"]) for item in orders),
                            actual_fte=recorded / capacity if recorded is not None and capacity else None))
    summary.sort(key=lambda row: (row["actual_fte"] is None, -(row["actual_fte"] or ZERO),
                                  -row["order_count"], row["name"].casefold(), row["id"]))
    return {
        "from": start, "to": end, "workdays": workdays, "standard_hours": capacity, "people": summary,
        "orders": sorted(details.get(person, []), key=lambda row: (row["worked_on"], row["order_id"]), reverse=True),
    }


@router.get("/actual-workload")
def actual_workload(
    start: date | None = Query(None, alias="from"), end: date | None = Query(None, alias="to"),
    person: int | None = Query(None, ge=1), unit: int | None = Query(None, ge=1),
    portfolio: int | None = Query(None, ge=1), q: str = Query("", max_length=120),
    unit_name: str = Query("", max_length=120), portfolio_code: str = Query("", max_length=12),
    service_name: str = Query("", max_length=120), work_name: str = Query("", max_length=120),
    product_name: str = Query("", max_length=120), status: str = Query("", max_length=30),
    biu_staff: bool = Query(False), conn=Depends(connection), user=Depends(current_user),
):
    allowed(s.RESOURCES["activities"], user)
    start, end = period(start, end)
    o, catalog, product = s.order.c, s.work_catalog.c, s.product.c
    order_query = select(o.id)
    for text, column, table, ref in (
        (unit_name, s.unit.c.name, s.unit, o.unit_id),
        (portfolio_code, s.portfolio.c.code, s.portfolio, o.portfolio_id),
        (service_name, s.service.c.name, s.service, o.service_id),
        (work_name, catalog.name, s.work_catalog, o.work_type_id),
    ):
        if text.strip():
            order_query = order_query.where(ref.in_(select(table.c.id).where(column.icontains(text.strip(), autoescape=True))))
    if product_name.strip():
        term = product_name.strip()
        order_query = order_query.where(or_(
            o.catalog_product_id.in_(select(catalog.id).where(catalog.name.icontains(term, autoescape=True))),
            o.id.in_(select(product.order_id).where(
                product.archived.is_(False), product.name.icontains(term, autoescape=True),
            )),
        ))
    if status.strip():
        state = status.strip().casefold()
        if state not in {"baru", "berjalan", "selesai", "batal"}:
            fail("Gunakan status baru, berjalan, selesai, atau batal.")
        order_query = order_query.where(o.status == state)
    return as_json(actual_work(conn, start, end, person=person, unit=unit, portfolio=portfolio, q=q,
                               order_filter=order_query, biu_staff=biu_staff))


@router.get("/schedule")
def schedule(
    start: date | None = Query(None, alias="from"), end: date | None = Query(None, alias="to"),
    person: int | None = Query(None, ge=1), conn=Depends(connection), user=Depends(current_user),
):
    allowed(s.RESOURCES["assignments"], user)
    first, last = period(start, end)
    if (last - first).days > 92:
        fail("Jadwal mendukung maksimal 93 hari.")
    a, e, o, team = s.assignment.c, s.employee.c, s.order.c, s.order_team.c
    jobs = select(
        a.id, a.order_id, a.employee_id, e.name, order_number().label("order_number"),
        a.assignment_role.label("role"), a.start_on, a.end_on, a.letter_no,
    ).select_from(s.assignment.join(s.employee, a.employee_id == e.id).join(s.order, a.order_id == o.id)).where(
        visible(s.assignment), visible(s.employee), visible(s.order),
        a.status == "disetujui", a.archived.is_(False), o.archived.is_(False),
        o.status.in_(("baru", "berjalan")), o.report_ready_on.is_(None),
        a.start_on <= last, a.end_on >= first,
    )
    if person:
        jobs = jobs.where(a.employee_id == person)
    events = []
    for kind, begin, finish in (
        ("Opening meeting", o.meeting_on, o.meeting_on),
        ("Pelaksanaan", o.execution_start_on, func.coalesce(o.execution_end_on, o.execution_start_on)),
        ("Survei akhir TKDN", o.survey_end_planned_on, o.survey_end_planned_on),
    ):
        query = select(
            o.id.label("order_id"), team.employee_id, e.name, order_number().label("order_number"), team.role,
            begin.label("start_on"), finish.label("end_on"),
        ).select_from(s.order.join(s.order_team).join(s.employee, e.id == team.employee_id)).where(
            visible(s.order), visible(s.employee), team.released_on.is_(None),
            o.archived.is_(False), o.report_ready_on.is_(None), o.status.in_(("baru", "berjalan")),
            begin <= last, finish >= first,
        )
        if person:
            query = query.where(team.employee_id == person)
        events.extend(dict(row, kind=kind) for row in conn.execute(query).mappings())
    survey = func.coalesce(o.survey_end_actual_on, o.survey_end_planned_on).label("survey")
    service = s.service.c
    targets = select(o.id.label("order_id"), team.employee_id, e.name, order_number().label("order_number"),
                     team.role, survey).select_from(s.order.join(s.service).join(s.order_team).join(
                         s.employee, e.id == team.employee_id,
                     )).where(
        visible(s.order), visible(s.employee), o.archived.is_(False), team.released_on.is_(None),
        o.status.in_(("baru", "berjalan")), o.report_ready_on.is_(None), service.code == TKDN_SERVICE,
        survey.between(first - timedelta(days=90), last),
    )
    if person:
        targets = targets.where(team.employee_id == person)
    deadlines = {}
    for row in conn.execute(targets).mappings():
        survey_date = row["survey"]
        if survey_date not in deadlines:
            deadlines[survey_date] = workday_deadline(conn, survey_date)
        deadline = deadlines[survey_date]
        if deadline and first <= deadline <= last:
            events.append(dict(row, kind="Target draf TKDN", start_on=deadline, end_on=deadline))
    events.extend(dict(row, kind="Surat tugas") for row in conn.execute(jobs).mappings())
    events.sort(key=lambda row: (row["start_on"], row["name"], row["order_id"], row["kind"]))
    return as_json({"from": first, "to": last, "events": events})
