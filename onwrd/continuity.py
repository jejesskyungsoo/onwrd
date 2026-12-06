"""Certificate renewal and customer history backed by the existing records."""

from collections import defaultdict
from datetime import date, timedelta

from fastapi import APIRouter, Body, Depends, Query
from sqlalchemy import case, func, or_, select

from . import schema as s
from .access import visible
from .auth import current_user
from .biu import ledger_included, order_number, order_period, result_order_id
from .common import allowed, as_json, can_access, fail, local_today, one
from .db import connection, transaction
from .imports import normalized
from .records import create

router = APIRouter(prefix="/intelligence", tags=["business continuity"])


def active_rows(table):
    return (table.c.archived.is_(False), visible(table))


def expiry_status(row, current, rules):
    if row["revoked_on"] and row["revoked_on"] <= current:
        return None, "dicabut", "tinggi"
    if row["validity"] == "tanpa_masa_berlaku":
        return None, "tanpa_masa_berlaku", None
    if not row["expires_on"]:
        return None, "belum_diketahui", None
    days = (row["expires_on"] - current).days
    if days < 0:
        return days, "kedaluwarsa", "tinggi"
    selected = next((rule for rule in rules if days <= rule["days"]), None)
    return (days, selected["status"], selected["priority"]) if selected else (days, "aktif", None)


def expiry_rules(conn):
    rule = s.expiry_rule.c
    return conn.execute(select(s.expiry_rule).where(rule.archived.is_(False)).order_by(rule.days)).mappings().all()


@router.get("/results-register")
def results_register(
    q: str = Query("", max_length=120), kind: str | None = None, order_id: int | None = Query(None, ge=1),
    offset: int = Query(0, ge=0, le=1000000), limit: int = Query(25, ge=1, le=100),
    conn=Depends(connection), user=Depends(current_user),
):
    allowed(s.RESOURCES["certificates"], user)
    if kind and kind not in {"sertifikat", "laporan"}:
        fail("Jenis hasil pekerjaan tidak tersedia.")
    c, o, company = s.certificate.c, s.order.c, s.customer.c
    predicates = [*active_rows(s.certificate), *active_rows(s.order), visible(s.customer)]
    if kind:
        predicates.append(c.result_type == kind)
    if order_id:
        predicates.append(o.id == order_id)
    if search := q.strip():
        predicates.append(or_(c.number.icontains(search, autoescape=True),
                             company.name.icontains(search, autoescape=True),
                             order_number(o).icontains(search, autoescape=True)))
    source = s.certificate.join(s.order, result_order_id(c) == o.id).join(s.customer, company.id == o.customer_id)
    today = local_today()
    upcoming = (c.expires_on >= today) & c.revoked_on.is_(None)
    sort_band = case((upcoming, 0), (c.expires_on.is_not(None), 1), else_=2)
    rows = conn.execute(select(
        c.id, c.number, c.issued_on, c.expires_on, c.validity, c.revoked_on, c.result_type,
        o.id.label("order_id"), order_number(o).label("order_no"), order_period(o).label("order_date"),
        company.name.label("customer"), func.coalesce(o.company_address, company.location).label("company_address"),
        o.project_address,
    ).select_from(source).where(*predicates).order_by(
        sort_band, case((upcoming, c.expires_on)).asc().nulls_last(), c.expires_on.desc().nulls_last(), c.id.desc(),
    ).limit(limit).offset(offset)).mappings()
    rules = expiry_rules(conn)
    items = []
    for row in rows:
        days, status, priority = expiry_status(row, today, rules)
        items.append(dict(row, days_to_expiry=days, status=status, priority=priority))
    return as_json({
        "items": items, "total": conn.scalar(select(func.count()).select_from(source).where(*predicates)),
    })


@router.get("/certificate-calendar")
def certificate_calendar(
    start: date | None = Query(None, alias="from"), end: date | None = Query(None, alias="to"),
    customer: int | None = Query(None, ge=1), include_undated: bool = False,
    offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100),
    conn=Depends(connection), user=Depends(current_user),
):
    allowed(s.RESOURCES["certificates"], user)
    t = local_today()
    first, last = start or t - timedelta(days=90), end or t + timedelta(days=180)
    if first > last:
        fail("Tanggal awal melebihi akhir periode.")
    c, o, company = s.certificate.c, s.order.c, s.customer.c
    predicates = [*active_rows(s.certificate), c.result_type == "sertifikat", visible(s.order)]
    if customer:
        predicates.append(o.customer_id == customer)
    dated = c.expires_on.between(first, last)
    predicates.append(dated | c.expires_on.is_(None) if include_undated else dated)
    base = s.certificate.join(s.order, result_order_id(c) == o.id).join(s.customer, company.id == o.customer_id)
    select_rows = select(c.id, c.number, c.certificate_type, c.issued_on, c.expires_on, c.validity, c.revoked_on,
                         o.id.label("order_id"), o.customer_id, company.name.label("customer"), order_number(o).label("order_no"))
    total = conn.scalar(select(func.count()).select_from(base).where(*predicates))
    items = [dict(row) for row in conn.execute(select_rows.select_from(base).where(*predicates)
        .order_by(c.expires_on.nulls_last(), c.id).limit(limit).offset(offset)).mappings()]
    rules = expiry_rules(conn)
    can_pipeline = can_access(s.RESOURCES["prospects"], user)
    links = {}
    if items and can_pipeline:
        p = s.prospect.c
        links = dict(conn.execute(select(p.certificate_id, p.id).where(
            *active_rows(s.prospect), p.certificate_id.in_([row["id"] for row in items]), p.renewal_cycle == 1,
        )).all())
    for item in items:
        days, status, priority = expiry_status(item, t, rules)
        item.update(days_to_expiry=days, status=status, priority=priority, opportunity_id=links.get(item["id"]))
    return as_json({"from": first, "to": last, "as_of": t, "items": items, "total": total})


@router.post("/certificates/{certificate_id}/renewal", status_code=201)
def create_renewal(certificate_id: int, body: dict = Body(), user=Depends(current_user)):
    r = s.RESOURCES["prospects"]
    allowed(r, user, True)
    allowed(s.RESOURCES["certificates"], user)
    if set(body) - {"follow_up_on", "amount", "renewal_cycle", "next_action"}:
        fail("Field renewal tidak tersedia.")
    cycle = body.get("renewal_cycle", 1)
    if type(cycle) is not int or not 1 <= cycle <= 100:
        fail("Siklus renewal harus berupa bilangan 1–100.")
    with transaction() as conn:
        cert = one(conn, s.certificate, certificate_id, lock=True)
        if cert["result_type"] != "sertifikat" or cert["revoked_on"] or cert["validity"] != "berlaku_sampai":
            fail("Renewal membutuhkan sertifikat dengan masa berlaku bertanggal dan belum dicabut.", 409)
        linked = cert["order_id"] or one(conn, s.product, cert["product_id"])["order_id"]
        source = one(conn, s.order, linked)
        p = s.prospect.c
        previous = conn.scalar(select(p.id).where(p.certificate_id == certificate_id, p.renewal_cycle == cycle, visible(s.prospect)))
        if previous:
            return {"id": previous, "existing": True}
        saved = create(conn, r, {
            **body, "renewal_cycle": cycle, "certificate_id": certificate_id, "source_kind": "renewal",
            "customer_id": source["customer_id"], "service_id": source["service_id"], "site_id": source["site_id"],
            "title": ("Renewal " + cert["number"])[:255], "status": "prospek",
            "pic_id": cert["account_owner_id"],
        }, user["username"])
        return {"id": saved["id"], "existing": False}


@router.get("/customers/{customer_id}/profile")
def customer_profile(customer_id: int, conn=Depends(connection), user=Depends(current_user)):
    allowed(s.RESOURCES["customers"], user)
    company = one(conn, s.customer, customer_id)
    o, service, p = s.order.c, s.service.c, s.prospect.c
    orders = [dict(row) for row in conn.execute(select(
        o.id, order_number(o).label("number"), o.title, o.received_on, o.status, service.name.label("service"), o.site_id,
    ).select_from(s.order.join(s.service, o.service_id == service.id)).where(
        *active_rows(s.order), o.customer_id == customer_id,
    ).order_by(o.received_on.desc().nulls_last(), o.id.desc()).limit(50)).mappings()]
    count = conn.scalar(select(func.count()).select_from(s.order).where(*active_rows(s.order), o.customer_id == customer_id))
    sites = s.customer_site.c
    locs = [dict(row) for row in conn.execute(select(
        sites.id, sites.name, sites.kind, sites.address, sites.province, sites.city, sites.geo_status,
    ).where(*active_rows(s.customer_site), sites.customer_id == customer_id).order_by(sites.name).limit(100)).mappings()]
    result = {
        "customer": {key: company.get(key) for key in ("id", "name", "sector", "location", "kbli", "group_name", "owner_id")},
        "orders": orders, "order_count": count, "sites": locs, "services": [], "certificates": [], "opportunities": [], "plans": [],
    }
    result["services"] = [dict(row) for row in conn.execute(select(
        service.id, service.name, s.portfolio.c.code.label("portfolio"), func.count().label("orders"),
        func.max(o.received_on).label("last_order"),
    ).select_from(s.order.join(s.service, o.service_id == service.id).join(s.portfolio, o.portfolio_id == s.portfolio.c.id))
      .where(*active_rows(s.order), o.customer_id == customer_id)
      .group_by(service.id, service.name, s.portfolio.c.code).order_by(service.name)).mappings()]
    if can_access(s.RESOURCES["contacts"], user):
        t = s.contact.c
        result["contacts"] = [dict(row) for row in conn.execute(select(t.name, t.position, t.email, t.phone)
            .where(*active_rows(s.contact), t.customer_id == customer_id).order_by(t.name).limit(50)).mappings()]
    if can_access(s.RESOURCES["certificates"], user):
        c = s.certificate.c
        rules = expiry_rules(conn)
        for row in conn.execute(select(c.id, c.number, c.result_type, c.issued_on, c.expires_on, c.validity, c.revoked_on)
            .select_from(s.certificate.join(s.order, result_order_id(c) == o.id))
            .where(*active_rows(s.certificate), visible(s.order), o.customer_id == customer_id)
            .order_by(c.issued_on.desc(), c.id.desc()).limit(50)).mappings():
            status = expiry_status(row, local_today(), rules)[1] if row["result_type"] == "sertifikat" else "laporan"
            result["certificates"].append(dict(row, status=status))
    if can_access(s.RESOURCES["prospects"], user):
        f = s.followup.c
        last_touch = select(func.max(f.day)).where(f.prospect_id == p.id, f.archived.is_(False)).scalar_subquery()
        result["opportunities"] = [dict(row) for row in conn.execute(select(
            p.id, p.title, p.status, p.source_kind, p.follow_up_on, p.next_action, last_touch.label("last_follow_up"),
        ).where(*active_rows(s.prospect), p.customer_id == customer_id).order_by(p.id.desc()).limit(50)).mappings()]
        ap = s.account_plan.c
        result["plans"] = [dict(row) for row in conn.execute(select(ap.id, ap.title, ap.status, ap.due_on, ap.next_action)
            .where(*active_rows(s.account_plan), ap.customer_id == customer_id).order_by(ap.due_on.nulls_last()).limit(50)).mappings()]
    if can_access(s.RESOURCES["revenue_ledger"], user):
        ledger = s.ledger.c
        result["source_revenue"] = [dict(row) for row in conn.execute(select(
            ledger.currency, func.sum(ledger.amount).label("amount"), func.max(ledger.invoice_on).label("cutoff"),
        ).select_from(s.ledger.outerjoin(s.ledger_review)).where(
            visible(s.ledger), ledger.customer_id == customer_id, ledger_included(ledger, s.ledger_review.c),
        ).group_by(ledger.currency)).mappings()]
    if can_access(s.RESOURCES["revenue_actuals"], user):
        journal = s.revenue_actual.c
        real = conn.execute(select(func.sum(journal.amount).label("amount"), func.max(journal.recognized_on).label("cutoff"))
            .select_from(s.revenue_actual.join(s.order, journal.order_id == o.id)).where(
                *active_rows(s.revenue_actual), visible(s.order), o.customer_id == customer_id, journal.status == "diakui",
            )).mappings().one()
        result["recognized_revenue"] = dict(real, currency="IDR")
    return as_json(result)


@router.get("/customer-duplicates")
def customer_duplicates(conn=Depends(connection), user=Depends(current_user)):
    allowed(s.RESOURCES["customer_identity_reviews"], user)
    t, review = s.customer.c, s.customer_identity_review.c
    reviewed = {(a, b) for a, b in conn.execute(select(review.customer_id, review.candidate_id).where(
        *active_rows(s.customer_identity_review),
    ))}
    groups = defaultdict(list)
    for ident, name in conn.execute(select(t.id, t.name).where(*active_rows(s.customer)).order_by(t.id)):
        groups[normalized(name)].append({"id": ident, "name": name})
    items = []
    for group in groups.values():
        for i, company in enumerate(group):
            for candidate in group[i + 1:]:
                if (company["id"], candidate["id"]) not in reviewed:
                    items.append({"first": company, "candidate": candidate})
                    if len(items) == 100:
                        return items
    return items
