from calendar import monthrange
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from fastapi import APIRouter, Body, Depends, Query, Request
from sqlalchemy import String, and_, cast, case, exists, func, literal_column, or_, select

from . import schema as s
from .access import visible
from .actual_workload import actual_work, period
from .biu import operational_position, order_number, order_period, progress_state
from .auth import current_user
from .biu import biu_portfolio_ids, current_fte_scope, ledger_included
from .common import allowed, as_json, can_access, fail, local_today, log, new_id, one, required_text
from .db import connection, transaction
from .personnel import is_order_pic
from .finance import invoice_amounts
from .operations import workday_age
from .records import criteria, resource_for

router = APIRouter(prefix="/analytics", tags=["analytics"])
FINANCIAL = {"admin", "manager", "finance"}
DEFAULT_UNIT = "Cabang Semarang"


@dataclass(frozen=True)
class Scope:
    start: date | None
    end: date | None
    portfolio: str | None
    pic_id: int | None
    customer_id: int | None
    status: str | None
    unit: str | None
    biu_only: bool = False


def scope(from_date: date | None = Query(None, alias="from"), to_date: date | None = Query(None, alias="to"),
          portfolio: str | None = Query(None, max_length=12), pic_id: int | None = Query(None, ge=1),
          customer_id: int | None = Query(None, ge=1), status: str | None = None,
          unit: str | None = Query(DEFAULT_UNIT, max_length=120), biu_only: bool = False):
    if from_date and to_date and from_date > to_date:
        fail("Awal periode melebihi akhir periode.")
    if status and status not in {"baru", "berjalan", "selesai", "batal"}:
        fail("Status order tidak tersedia.")
    return Scope(from_date, to_date, portfolio, pic_id, customer_id, status,
                 None if unit == "semua" else unit, biu_only)


def dates(column, sc):
    return [*([column >= sc.start] if sc.start else []), *([column <= sc.end] if sc.end else [])]


def port_ids(sc):
    return select(s.portfolio.c.id).where(s.portfolio.c.code == sc.portfolio)


def order_terms(sc, use_date=True):
    t = s.order.c
    terms = [t.archived.is_(False), visible(s.order)]
    if sc.unit:
        unit_filter = t.unit_id.in_(select(s.unit.c.id).where(s.unit.c.name == sc.unit))
        terms.append(or_(unit_filter, t.unit_id.is_(None)) if sc.unit == DEFAULT_UNIT else unit_filter)
    if sc.pic_id:
        terms.append(is_order_pic(t, sc.pic_id))
    for column, value in ((t.customer_id, sc.customer_id), (t.status, sc.status)):
        if value:
            terms.append(column == value)
    if sc.portfolio:
        terms.append(t.portfolio_id.in_(port_ids(sc)))
    if use_date and (sc.start or sc.end):
        w = s.workload_reference.c
        baseline_scope = Scope(
            sc.start.replace(day=1) if sc.start else None, sc.end.replace(day=1) if sc.end else None,
            None, None, None, None, None,
        )
        terms.append(or_(
            and_(*dates(order_period(t), sc)),
            and_(t.received_on.is_(None), exists(select(w.id).where(w.order_id == t.id, *dates(w.month, baseline_scope)))),
        ))
    return terms


def order_ids(sc, use_date=True):
    return select(s.order.c.id).where(*order_terms(sc, use_date))


def operational_scope(sc):
    return any([sc.customer_id, sc.pic_id, sc.status, sc.unit not in {None, DEFAULT_UNIT}])


def month_key(column):
    return func.substr(cast(column, String), literal_column("1"), literal_column("7"))


def month_keys(start, end):
    keys = []
    if not start or not end:
        return keys
    year, month = start.year, start.month
    while (year, month) <= (end.year, end.month):
        keys.append(f"{year:04d}-{month:02d}")
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
        if len(keys) > 144:
            fail("Gunakan rentang maksimal 12 tahun untuk perbandingan.")
    return keys


def financial_order_filter(column, sc):
    return [column.in_(order_ids(sc, False))] if operational_scope(sc) else []


def ledger_selection(sc):
    l, m, r = s.ledger.c, s.account.c, s.ledger_review.c
    joined = s.ledger.outerjoin(s.ledger_review, r.ledger_id == l.id).outerjoin(
        s.account, and_(m.account_code == l.account_code, m.source_type == l.kind, m.archived.is_(False)),
    )
    terms = [*dates(l.invoice_on, sc), visible(s.ledger)]
    if sc.unit:
        terms.append(l.unit == sc.unit)
    if sc.customer_id:
        terms.append(l.customer_id == sc.customer_id)
    if sc.portfolio:
        terms.append(m.portfolio_id.in_(port_ids(sc)))
    elif sc.biu_only:
        terms.append(m.portfolio_id.in_(biu_portfolio_ids()))
    if sc.pic_id or sc.status:
        terms.append(l.order_no.in_(select(s.order.c.erp_no).where(*order_terms(sc, False))))
    return joined, terms, ledger_included(l, r)


def historical(conn, sc):
    l, m = s.ledger.c, s.account.c
    joined, terms, include = ledger_selection(sc)
    month = month_key(l.invoice_on)
    source = conn.execute(select(
        month.label("period"), l.currency.label("currency"),
        func.count().label("rows"), func.sum(l.amount).label("source_total"),
        func.sum(case((include, l.amount))).label("retained_total"),
        func.sum(case((~include, 1), else_=0)).label("excluded"),
        func.sum(case((and_(include, m.id.is_(None)), 1), else_=0)).label("unclassified"),
    ).select_from(joined).where(*terms).group_by(month, l.currency).order_by(month, l.currency)).mappings().all()
    return [dict(row) for row in source]


def sums_by_month(conn, table, day, amount, terms):
    month = month_key(day)
    return dict(conn.execute(select(month, func.sum(amount)).select_from(table).where(
        *terms,
    ).group_by(month).order_by(month)).all())


def target_terms(sc):
    t = s.revenue_target.c
    first = sc.start.replace(day=1) if sc.start else None
    last = sc.end.replace(day=1) if sc.end else None
    return [
        t.archived.is_(False), visible(s.revenue_target), *([t.month >= first] if first else []), *([t.month <= last] if last else []),
        *([t.portfolio_id.in_(port_ids(sc))] if sc.portfolio else []),
    ]


def target_complete(sc, targets, series_keys, count):
    if not sc.start or not sc.end or sc.start.day != 1 or sc.end.day != monthrange(sc.end.year, sc.end.month)[1]:
        return False
    return bool(series_keys) and len(targets) == len(series_keys) and count == len(series_keys) * (1 if sc.portfolio else 5)


def annual_target(conn, sc):
    if (operational_scope(sc) or not sc.start or not sc.end
            or sc.start != date(sc.end.year, 1, 1) or sc.end != date(sc.start.year, 12, 31)):
        return None
    t = s.annual_target.c
    return conn.execute(select(func.count(), func.sum(t.amount)).where(
        t.archived.is_(False), t.year == sc.start.year, visible(s.annual_target),
        *([t.portfolio_id.in_(port_ids(sc))] if sc.portfolio else []),
    )).one()


def earlier(value):
    return value.replace(year=value.year - 1, day=min(value.day, monthrange(value.year - 1, value.month)[1]))


def financial(conn, sc, basis="official"):
    a, t, f = s.revenue_actual.c, s.revenue_target.c, s.revenue_forecast.c
    source = historical(conn, sc)
    if basis == "historical":
        l, m = s.ledger.c, s.account.c
        joined, terms, include = ledger_selection(sc)
        actual_table, actual_day, actual_amount, portfolio = joined, l.invoice_on, l.amount, m.portfolio_id
        actual_terms = [*terms, include, l.currency == "IDR", m.recognized_revenue.is_(True)]
        cost = None
    else:
        actual_table, actual_day, actual_amount, portfolio = s.revenue_actual, a.recognized_on, a.amount, a.portfolio_id
        actual_terms = [
            a.archived.is_(False), a.status == "diakui", visible(s.revenue_actual), *dates(a.recognized_on, sc),
            *([a.portfolio_id.in_(port_ids(sc))] if sc.portfolio else []), *financial_order_filter(a.order_id, sc),
        ]
        total_rows, counted, total_cost = conn.execute(select(
            func.count(), func.count(a.cost_amount), func.sum(a.cost_amount),
        ).select_from(s.revenue_actual).where(*actual_terms)).one()
        cost = total_cost if total_rows and total_rows == counted else None
    actual_by_month = sums_by_month(conn, actual_table, actual_day, actual_amount, actual_terms)
    actual_sum = sum(actual_by_month.values()) if actual_by_month else None
    portfolio_sum = dict(conn.execute(select(portfolio, func.sum(actual_amount)).select_from(actual_table).where(
        *actual_terms,
    ).group_by(portfolio)).all())
    targets = {} if operational_scope(sc) else sums_by_month(conn, s.revenue_target, t.month, t.amount, target_terms(sc))
    target_count = conn.scalar(select(func.count()).select_from(s.revenue_target).where(*target_terms(sc))) if targets else 0
    active_forecasts = [] if basis == "historical" else [
        f.archived.is_(False), f.status == "divalidasi", visible(s.revenue_forecast), *dates(f.forecast_on, sc),
        *([f.portfolio_id.in_(port_ids(sc))] if sc.portfolio else []), *financial_order_filter(f.order_id, sc),
    ]
    forecasts = sums_by_month(conn, s.revenue_forecast, f.forecast_on, f.amount, active_forecasts) if active_forecasts else {}
    ids = dict(conn.execute(select(s.portfolio.c.code, s.portfolio.c.id)).all())
    keys = month_keys(sc.start, sc.end)
    complete = target_complete(sc, targets, keys, target_count)
    target_sum = sum(targets.values()) if targets else None
    target_basis = "bulanan"
    annual = annual_target(conn, sc)
    if annual and annual[0]:
        target_sum = annual[1]
        target_basis = "tahunan"
        complete = annual[0] == (1 if sc.portfolio else len(s.PORTFOLIOS))
    comparable = actual_sum is not None and complete and target_sum is not None
    previous = None
    if sc.start and sc.end and basis == "official" and sc.start.year > 1:
        sc_previous = Scope(earlier(sc.start), earlier(sc.end), sc.portfolio, sc.pic_id, sc.customer_id, sc.status, sc.unit)
        previous = conn.scalar(select(func.sum(a.amount)).where(
            a.archived.is_(False), a.status == "diakui", visible(s.revenue_actual), *dates(a.recognized_on, sc_previous),
            *([a.portfolio_id.in_(port_ids(sc))] if sc.portfolio else []), *financial_order_filter(a.order_id, sc_previous),
        ))
    return {
        "basis": basis, "actual": actual_sum, "forecast": sum(forecasts.values()) if forecasts else None,
        "target": target_sum, "target_complete": complete, "target_basis": target_basis,
        "actual_month_count": len(actual_by_month),
        "gap": actual_sum - target_sum if comparable else None,
        "achievement": actual_sum / target_sum * 100 if comparable and target_sum else None,
        "growth": (actual_sum - previous) / abs(previous) * 100 if actual_sum is not None and previous else None,
        "profit": actual_sum - cost if cost is not None and actual_sum is not None else None,
        "portfolios": [
            {"code": k, "amount": portfolio_sum.get(ident)}
            for k, ident in sorted(ids.items()) if not sc.portfolio or sc.portfolio == k
        ],
        "months": [{
            "period": key, "actual": actual_by_month.get(key), "target": targets.get(key), "forecast": forecasts.get(key),
        } for key in sorted(set(keys) | set(actual_by_month) | set(targets) | set(forecasts))],
        "source": source,
    }


def pad_projection(conn, sc):
    p = s.pad.c
    conditions = [p.archived.is_(False), p.order_id.in_(order_ids(sc, False)), visible(s.pad)]
    forecasting = [*conditions, p.status.in_(("diajukan", "ditinjau", "disetujui")), p.actual_on.is_(None), p.forecast_on.is_not(None), *dates(p.forecast_on, sc)]
    recognized = [*conditions, p.status == "disetujui", p.actual_on.is_not(None), *dates(p.actual_on, sc)]
    forecast = sums_by_month(conn, s.pad, p.forecast_on, p.forecast_amount, forecasting)
    actual = sums_by_month(conn, s.pad, p.actual_on, p.actual_amount, recognized)
    return {
        "forecast": sum(v for v in forecast.values() if v is not None) if any(v is not None for v in forecast.values()) else None,
        "actual": sum(v for v in actual.values() if v is not None) if any(v is not None for v in actual.values()) else None,
        "months": [{"period": key, "forecast": forecast.get(key), "actual": actual.get(key)} for key in sorted(
            (set(forecast) | set(actual)) - {None}
        )],
    }


def operations(conn, sc, include_priorities=True):
    today = local_today()
    t, p, st = s.order.c, s.product.c, s.stage.c
    base = order_ids(sc)
    counts = dict(conn.execute(select(t.status, func.count()).where(
        *order_terms(sc),
    ).group_by(t.status)).all())
    state = progress_state(t)
    states = dict(conn.execute(select(state.label("registration_state"), func.count()).select_from(s.order).where(
        *order_terms(sc),
    ).group_by("registration_state")).all())
    active_term = state == "aktif"
    late, upcoming = conn.execute(select(
        func.count().filter(t.target_on < today),
        func.count().filter(t.target_on.between(today, today + timedelta(days=7))),
    ).where(*order_terms(sc), active_term)).one()
    products = conn.scalar(select(func.count()).select_from(s.product).where(p.archived.is_(False), p.order_id.in_(base)))
    verified_steps = select(s.workflow_step.c.id).where(s.workflow_step.c.sla_verified.is_(True))
    clause = [st.order_id.in_(base), st.completed_on.is_not(None), st.target_on.is_not(None), st.step_id.in_(verified_steps)]
    total, on_time = conn.execute(select(
        func.count(), func.sum(case((st.completed_on <= st.target_on, 1), else_=0)),
    ).select_from(s.stage).where(*clause)).one()
    overdue = conn.scalar(select(func.count()).select_from(s.stage).where(
        st.order_id.in_(base), st.status != "selesai", st.target_on < today,
    ))
    d = s.document.c
    docs_total, docs_ok = conn.execute(select(
        func.count(), func.sum(case((d.status == "disetujui", 1), else_=0)),
    ).select_from(s.document).where(d.order_id.in_(base), d.archived.is_(False), d.required.is_(True),
                                   d.applicable.is_(True))).one()
    i = s.issue.c
    priorities = conn.execute(select(
        i.id, i.title, order_number().label("erp_no"), i.due_on, i.order_id,
    ).select_from(s.issue.join(s.order)).where(
        i.order_id.in_(base), i.archived.is_(False), i.status == "terbuka",
    ).order_by(i.due_on.asc().nulls_last(), i.id.desc()).limit(8)).mappings().all() if include_priorities else []
    port = s.portfolio.c
    coverage = dict(conn.execute(select(port.code, func.count()).select_from(
        s.order.join(s.portfolio, t.portfolio_id == port.id)
    ).where(*order_terms(sc)).group_by(port.code)).all())
    return {
        "orders": sum(counts.values()), "orders_by_status": counts, "products": products,
        "registration_counts": states, "active_overdue": late, "active_due_soon": upcoming,
        "stage_overdue": overdue, "on_time": on_time, "verified_completions": total,
        "sla_rate": round(on_time / total * 100, 2) if total else None,
        "documents_required": docs_total, "documents_approved": docs_ok,
        "priorities": [dict(row) for row in priorities], "orders_by_portfolio": coverage,
    }


def source_fte_terms(sc, person=None):
    f = s.fte_observation.c
    if sc.portfolio and sc.portfolio != "PIK":
        return [f.id < 0]
    terms = [visible(s.fte_observation), current_fte_scope(),
             *([f.month >= sc.start.replace(day=1)] if sc.start else [])]
    if sc.end:
        terms.append(f.month <= sc.end.replace(day=1))
    if person or sc.pic_id:
        terms.append(f.employee_id == (person or sc.pic_id))
    if sc.customer_id or sc.status:
        link = s.fte_order_link.c
        terms.append(exists(select(link.order_id).where(
            link.observation_id == f.id, link.order_id.in_(order_ids(sc, False)),
        )))
    return terms


@router.get("/source-fte")
def source_fte(request: Request, sc: Scope = Depends(scope), person: int | None = Query(None, ge=1),
               conn=Depends(connection), user=Depends(current_user)):
    resource = resource_for("fte_observations", user)
    filters = {key: value for key, value in request.query_params.items() if key not in {"from", "to"}}
    f = s.fte_observation.c
    groups = conn.execute(select(
        f.month, f.basis, func.count().label("rows"), func.count(f.fte).label("fte_rows"),
        func.sum(f.person_days).label("person_days"), func.sum(f.hours).label("hours"), func.sum(f.fte).label("fte"),
    ).where(*source_fte_terms(sc, person), *criteria(resource, filters)).group_by(f.month, f.basis).order_by(
        f.month.desc().nulls_last(), f.basis,
    )).mappings().all()
    return as_json([dict(group) for group in groups])


def workload_summary(conn, sc):
    plan, act, assign, emp = s.workload_plan.c, s.activity.c, s.assignment.c, s.employee.c
    selection = [
        assign.archived.is_(False), emp.archived.is_(False), assign.status.in_(("disetujui", "berakhir")),
        visible(s.assignment), visible(s.employee),
        assign.order_id.in_(order_ids(sc, False)),
    ]
    result = {}
    for entity, c, key, extra in (
        (s.workload_plan, plan, "planned", []), (s.activity, act, "actual", [act.status == "disetujui"]),
    ):
        result[key] = conn.scalar(select(func.sum(c.hours)).select_from(
            entity.join(s.assignment).join(s.employee, assign.employee_id == emp.id)
        ).where(c.archived.is_(False), *selection, *dates(c.work_day, sc), *extra))
    w = s.workload_reference.c
    result["reference_hours"] = conn.scalar(select(func.sum(w.reported_hours)).where(
        w.order_id.in_(order_ids(sc, False)),
        *([w.month >= sc.start.replace(day=1)] if sc.start else []),
        *([w.month <= sc.end.replace(day=1)] if sc.end else []),
    ))
    f = s.fte_observation.c
    result["fte_estimated_hours"] = conn.scalar(select(func.sum(f.hours)).where(
        f.basis == "estimasi", *source_fte_terms(sc),
    ))
    return result


def personnel_report(conn, sc):
    first, last = period(sc.start, sc.end)
    return actual_work(conn, first, last, order_filter=order_ids(sc, False))


@router.get("/personnel-report")
def report_personnel(sc: Scope = Depends(scope), conn=Depends(connection), user=Depends(current_user)):
    allowed(s.RESOURCES["activities"], user)
    return as_json(personnel_report(conn, sc))


def invoice_balance(conn, sc):
    bill, payment = s.invoice.c, s.payment.c
    cutoff = min(sc.end or local_today(), local_today())
    paid = select(payment.invoice_id, func.sum(payment.amount).label("amount")).where(
        payment.archived.is_(False), payment.paid_on <= cutoff,
    ).group_by(payment.invoice_id).subquery()
    return conn.scalar(select(func.sum(bill.amount - func.coalesce(paid.c.amount, 0)))
                       .select_from(s.invoice.outerjoin(paid, paid.c.invoice_id == bill.id)).where(
        visible(s.invoice), bill.order_id.in_(order_ids(sc, False)),
        bill.status == "terbit", bill.issued_on <= cutoff, *dates(bill.issued_on, sc),
    ))


@router.get("/dashboard")
def dashboard(sc: Scope = Depends(scope), detail_ops: bool = False, conn=Depends(connection), user=Depends(current_user)):
    allowed(s.RESOURCES["orders"], user)
    all_financial = can_access(s.RESOURCES["revenue_actuals"], user) and can_access(s.RESOURCES["revenue_ledger"], user)
    metrics = {
        "operations": operations(conn, sc, can_access(s.RESOURCES["issues"], user)), "workload": None,
    }
    if detail_ops and can_access(s.RESOURCES["project_stages"], user):
        o, c = s.order.c, s.customer.c
        active = [*order_terms(sc), progress_state(o) == "aktif"]
        position = operational_position(o).label("stage")
        metrics["operations"]["by_stage"] = [dict(row) for row in conn.execute(select(
            position, func.count().label("count"),
        ).select_from(s.order).where(*active).group_by("stage").order_by(func.count().desc(), "stage")).mappings()]
        today = local_today()
        metrics["operations"]["due_orders"] = [dict(row) for row in conn.execute(select(
            o.id, order_number(o).label("number"), o.title, o.target_on, c.name.label("customer"),
        ).select_from(s.order.join(s.customer)).where(
            *active, o.target_on.between(today, today + timedelta(days=7)),
        ).order_by(o.target_on, o.id).limit(8)).mappings()]
    if can_access(s.RESOURCES["activities"], user):
        metrics["workload"] = workload_summary(conn, sc)
        anchor = min(sc.end or local_today(), local_today())
        if not sc.start or sc.start <= anchor:
            first = max(sc.start or anchor.replace(day=1), anchor.replace(day=1))
            _, month_end = period(first, None)
            last = min(sc.end or month_end, month_end)
            port = conn.scalar(port_ids(sc)) if sc.portfolio else None
            unit_id = conn.scalar(select(s.unit.c.id).where(s.unit.c.name == sc.unit)) if sc.unit else None
            work = actual_work(conn, first, last, person=sc.pic_id, unit=unit_id, portfolio=port,
                               order_filter=order_ids(sc, False))
            metrics["workload_rank_period"] = {"from": first, "to": last}
            metrics["top_workload"] = [person for person in work["people"] if person["actual_fte"] is not None][:3]
    if can_access(s.RESOURCES["competencies"], user):
        c = s.competency.c
        today = local_today()
        upcoming, unknown = conn.execute(select(
            func.count().filter(c.expires_on.between(today, today + timedelta(days=30))),
            func.count().filter(c.expires_on.is_(None)),
        ).where(c.archived.is_(False), visible(s.competency))).one()
        e = s.employee.c
        expiring = conn.execute(select(c.id, c.name, c.expires_on, e.name.label("employee")).select_from(
            s.competency.join(s.employee, e.id == c.employee_id),
        ).where(
            c.archived.is_(False), visible(s.competency), e.archived.is_(False), visible(s.employee),
            c.expires_on.between(today, today + timedelta(days=30)),
        ).order_by(c.expires_on, c.id).limit(5)).mappings()
        metrics["competency_expiration"] = {
            "upcoming": upcoming, "unknown": unknown,
            "items": [dict(row, remaining_days=(row["expires_on"] - today).days) for row in expiring],
        }
    if all_financial:
        metrics["financial"] = financial(conn, sc)
    if can_access(s.RESOURCES["invoices"], user):
        metrics["invoice_balance"] = invoice_balance(conn, sc)
    if can_access(s.RESOURCES["pad"], user):
        metrics["pad"] = pad_projection(conn, sc)
    return as_json(metrics)


@router.get("/revenue")
def revenue(basis: str = "official", sc: Scope = Depends(scope), conn=Depends(connection), user=Depends(current_user)):
    resource_for("revenue_actuals", user)
    if basis not in {"official", "historical"}:
        fail("Basis pendapatan tidak tersedia.")
    return as_json(financial(conn, sc, basis))


@router.get("/ledger-groups")
def ledger_groups(sc: Scope = Depends(scope), offset: int = Query(0, ge=0),
                  conn=Depends(connection), user=Depends(current_user)):
    resource_for("revenue_ledger", user)
    l, m = s.ledger.c, s.account.c
    joined, terms, include = ledger_selection(sc)
    rows = conn.execute(select(
        l.account_code.label("account_code"), l.kind.label("source_type"), l.currency,
        func.count().label("rows"), func.sum(l.amount).label("signed_total"),
    ).select_from(joined).where(
        *terms, include, m.id.is_(None),
    ).group_by(l.account_code, l.kind, l.currency).order_by(func.count().desc(), l.account_code).limit(100).offset(offset)).mappings()
    return as_json([dict(row) for row in rows])


@router.get("/pad")
def forecasts(sc: Scope = Depends(scope), conn=Depends(connection), user=Depends(current_user)):
    resource_for("pad", user)
    return as_json(pad_projection(conn, sc))


@router.post("/pad/snapshot", status_code=201)
def snapshot(sc: Scope = Depends(scope), body: dict = Body(), user=Depends(current_user)):
    if user["role"] not in {"admin", "finance", "manager"}:
        fail("Akses snapshot dibatasi.", 403)
    if not sc.start or not sc.end:
        fail("Pilih awal dan akhir periode snapshot.")
    with transaction() as conn:
        data = as_json(pad_projection(conn, sc))
        target = new_id(conn, s.pad_snapshot, {
            "name": required_text(body.get("name"), "Nama snapshot"), "start_on": sc.start, "end_on": sc.end,
            "snapshot": dict(data, scope=as_json(vars(sc))),
        })
        log(conn, user["username"], "snapshot", "pad_snapshots", target)
        return {"id": target, "snapshot": data}


@router.get("/invoices/{record_id}")
def invoice_summary(record_id: int, conn=Depends(connection), user=Depends(current_user)):
    resource_for("invoices", user)
    row = one(conn, s.invoice, record_id)
    data = invoice_amounts(conn, record_id)
    return as_json(dict(data, balance=row["amount"] - data["paid"] if row["status"] == "terbit" else None,
                        kind=row["kind"], status=row["status"]))


@router.get("/applications/{record_id}")
def application_sla(record_id: int, conn=Depends(connection), user=Depends(current_user)):
    resource_for("applications", user)
    row = one(conn, s.application, record_id)
    elapsed = (workday_age(conn, row["received_on"], row["uploaded_on"] or local_today())
               if row["received_on"] else None)
    reference = row["uploaded_on"] or local_today()
    on_time = reference <= row["target_on"] if row["target_on"] else None
    return {"elapsed": elapsed, "on_time": on_time, "complete": row["uploaded_on"] is not None}


@router.get("/certificate-reminders")
def certificate_reminders(days: int = Query(30, ge=1, le=365), conn=Depends(connection), user=Depends(current_user)):
    resource_for("certificates", user)
    now, c = local_today(), s.certificate.c
    horizon = now + timedelta(days=days)
    expired, due, unknown = conn.execute(select(
        func.count(case((c.expires_on < now, 1))),
        func.count(case((c.expires_on.between(now, horizon), 1))),
        func.count(case((and_(c.expires_on.is_(None), c.validity != "tanpa_masa_berlaku"), 1))),
    ).select_from(s.certificate).where(c.archived.is_(False), visible(s.certificate))).one()
    return as_json({"expired": expired, "upcoming": due, "unknown": unknown, "from": now, "to": horizon})


@router.get("/issues/{record_id}")
def issue_aging(record_id: int, conn=Depends(connection), user=Depends(current_user)):
    resource_for("issues", user)
    row = one(conn, s.issue, record_id)
    end = row["closed_on"] or local_today()
    aging = workday_age(conn, row["opened_on"], end)
    overdue = workday_age(conn, row["due_on"], end) if row["due_on"] else None
    return {"aging_workdays": aging, "overdue_workdays": overdue}


@router.get("/pipeline")
def pipeline(conn=Depends(connection), user=Depends(current_user)):
    resource_for("prospects", user)
    p = s.prospect.c
    probability = Decimal(100)
    sums = conn.execute(select(
        p.status, func.count().label("count"), func.sum(p.amount).label("amount"),
        func.sum(case((p.status.in_(("prospek", "penawaran", "negosiasi")), p.amount * p.probability / probability))).label("weighted"),
    ).select_from(s.prospect).where(p.archived.is_(False), visible(s.prospect)).group_by(p.status)).mappings()
    return as_json([dict(row) for row in sums])


@router.get("/workload")
def workload(sc: Scope = Depends(scope), person: int | None = Query(None, ge=1),
             person_name: str = Query("", max_length=120), conn=Depends(connection), user=Depends(current_user)):
    resource_for("workload_plans", user)
    end = sc.end or local_today()
    start = sc.start or end.replace(day=1)
    if start > end or (end - start).days > 92:
        fail("Heatmap mendukung maksimal 93 hari.")
    days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    cal = dict(conn.execute(select(s.calendar.c.day, s.calendar.c.is_workday).where(
        s.calendar.c.archived.is_(False), s.calendar.c.day.between(start, end),
    )).all())
    a, e = s.assignment.c, s.employee.c
    assign_filter = [
        a.archived.is_(False), a.status.in_(("disetujui", "berakhir")), visible(s.assignment),
        a.order_id.in_(order_ids(sc, False)), a.start_on <= end, a.end_on >= start,
    ]
    people = conn.execute(select(e.id, e.name, e.daily_hours).where(
        e.archived.is_(False), visible(s.employee), *([e.id == person] if person else [e.id.in_(select(a.employee_id).where(*assign_filter))]),
        *([e.name.icontains(person_name.strip(), autoescape=True)] if person_name.strip() else []),
    ).order_by(e.name).limit(100)).mappings().all()
    ids = [r["id"] for r in people]
    past = {}
    for table, key, extra in (
        (s.workload_plan, "planned", []), (s.activity, "actual", [s.activity.c.status == "disetujui"]),
        (s.availability, "unavailable", []),
    ):
        c = table.c
        if table is s.availability:
            day, worker, hours, source = c.day, c.employee_id, c.unavailable_hours, table
            conditions = []
        else:
            day, worker, hours, source = c.work_day, a.employee_id, c.hours, table.join(s.assignment)
            conditions = assign_filter
        past[key] = {
            (r[0], r[1]): r[2] for r in conn.execute(select(worker, day, func.sum(hours)).select_from(source).where(
                worker.in_(ids), c.archived.is_(False), day.between(start, end), *conditions, *extra,
            ).group_by(worker, day)).all()
        }
    fte = dict(conn.execute(select(s.fte_setting.c.month, s.fte_setting.c.monthly_hours).where(
        s.fte_setting.c.archived.is_(False),
        s.fte_setting.c.month.between(start.replace(day=1), end.replace(day=1)),
    )).all())
    result = []
    for worker in people:
        row = []
        for day in days:
            key = (worker["id"], day)
            plan, actual = (past[metric].get(key) for metric in ("planned", "actual"))
            workday = cal.get(day)
            base = worker["daily_hours"]
            capacity = None if workday is None else (
                Decimal(0) if not workday else (None if base is None else max(0, base - past["unavailable"].get(key, 0)))
            )
            row.append({
                "day": day, "planned": plan, "actual": actual, "capacity": capacity,
                "overload": capacity is not None and max(plan or 0, actual or 0) > capacity,
                "remaining": capacity - plan if capacity is not None and plan is not None else None,
                "utilization": actual / capacity * 100 if capacity and actual is not None else None,
            })
        monthly = []
        for key, denominator in fte.items():
            observations = [point["actual"] for point in row if point["day"].replace(day=1) == key and point["actual"] is not None]
            monthly.append({"month": key, "fte": sum(observations) / denominator if observations else None})
        result.append({
            "id": worker["id"], "name": worker["name"], "days": row, "fte": monthly,
        })
    effective = Scope(start, end, sc.portfolio, sc.pic_id, sc.customer_id, sc.status, sc.unit)
    reference = workload_summary(conn, effective)
    return as_json({"people": result, "summary": reference, "calendar_complete": len(cal) == len(days)})
