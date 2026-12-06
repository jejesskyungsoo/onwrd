"""Customer trends, commercial eligibility, pipeline, and verified site geography."""

from collections import defaultdict
from datetime import UTC, date
from decimal import Decimal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select

from . import schema as s
from .access import visible
from .auth import current_user
from .biu import ledger_included, result_order_id
from .common import allowed, as_json, can_access, fail, local_today, one
from .continuity import active_rows
from .db import connection
from .order_finance import after_months

router = APIRouter(prefix="/intelligence", tags=["commercial intelligence"])
OPEN_PIPELINE = ("prospek", "dihubungi", "terkualifikasi", "penawaran", "negosiasi")
ZERO = Decimal(0)
JAKARTA = ZoneInfo("Asia/Jakarta")


def net_by_customer(conn, basis, year):
    a, o = s.revenue_actual.c, s.order.c
    l, m = s.ledger.c, s.account.c
    first, last = date(year, 1, 1), min(date(year, 12, 31), local_today())
    if basis == "official":
        customer, day, amount = o.customer_id, a.recognized_on, a.amount
        source = s.revenue_actual.join(s.order, a.order_id == o.id)
        terms = [*active_rows(s.revenue_actual), visible(s.order), a.status == "diakui"]
    else:
        customer, day, amount = l.customer_id, l.invoice_on, l.amount
        source = s.ledger.outerjoin(s.ledger_review).join(s.account, (m.account_code == l.account_code)
                                                        & (m.source_type == l.kind) & m.archived.is_(False))
        terms = [visible(s.ledger), l.currency == "IDR", m.recognized_revenue.is_(True),
                 ledger_included(l, s.ledger_review.c)]
    terms.append(customer.is_not(None))
    end = conn.scalar(select(func.max(day)).select_from(source).where(*terms, day.between(first, last)))
    if end is None:
        return None, {}, {}
    base_start, base_end = date(year - 1, 1, 1), after_months(end, -12)
    if end.month == 2 and end.day == 29:
        base_end = date(year - 1, 2, 28)

    def group(start, finish):
        return {row.id: {"net": row.amount, "count": row.count} for row in conn.execute(
            select(customer.label("id"), func.sum(amount).label("amount"), func.count().label("count"))
            .select_from(source).where(*terms, day.between(start, finish)).group_by(customer)
        )}

    return end, group(first, end), group(base_start, base_end)


@router.get("/customer-analytics")
def customer_analytics(
    basis: str = "official", year: int | None = Query(None, ge=2001, le=2100),
    cohort: str | None = None, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100),
    conn=Depends(connection), user=Depends(current_user),
):
    if basis not in {"official", "source"}:
        fail("Pilih jurnal resmi atau ledger yang terpetakan.")
    allowed(s.RESOURCES["revenue_actuals" if basis == "official" else "revenue_ledger"], user)
    requested = year or local_today().year
    cutoff, actual, prior = net_by_customer(conn, basis, requested)
    positive = {ident for ident, row in actual.items() if row["net"] > 0}
    base_positive = {ident for ident, row in prior.items() if row["net"] > 0}
    groups = {
        "berlanjut": positive & base_positive,
        "menjadi_nonpositif": base_positive - positive,
        "menjadi_positif": positive - base_positive,
    }
    if cohort and cohort not in groups:
        fail("Kelompok pelanggan tidak tersedia.")
    total = sum((row["net"] for row in actual.values()), ZERO) if actual else None
    ranked = sorted((actual[ident]["net"] for ident in positive), reverse=True)
    all_ids = (set(actual) | set(prior)) if not cohort else groups[cohort]
    result_ids = sorted(all_ids, key=lambda ident: (-(actual.get(ident, {}).get("net") or ZERO), ident))
    selection = result_ids[offset:offset + limit]
    t = s.customer.c
    names = dict(conn.execute(select(t.id, t.name).where(t.id.in_(selection), visible(s.customer))).all())
    return as_json({
        "year": requested, "cutoff": cutoff, "base_cutoff": after_months(cutoff, -12) if cutoff else None,
        "basis": basis, "currency": "IDR", "net_revenue": total,
        "cr5": sum(ranked[:5], ZERO) / total * 100 if total and total > 0 else None,
        "cr10": sum(ranked[:10], ZERO) / total * 100 if total and total > 0 else None,
        "continuity": Decimal(len(groups["berlanjut"])) / len(base_positive) * 100 if cutoff and base_positive else None,
        "cohorts": {key: len(value) for key, value in groups.items()}, "total": len(result_ids),
        "items": [{"id": ident, "name": names.get(ident), "current": actual.get(ident), "previous": prior.get(ident),
                   "cohort": next((key for key, group in groups.items() if ident in group), None),
                   "repeat": bool(actual.get(ident, {}).get("count", 0) > 1)}
                  for ident in selection if ident in names],
    })


@router.get("/customers/{customer_id}/service-matrix")
def service_matrix(customer_id: int, conn=Depends(connection), user=Depends(current_user)):
    allowed(s.RESOURCES["prospects"], user)
    customer = one(conn, s.customer, customer_id)
    t, e, r, svc, cert = s.order.c, s.service_eligibility.c, s.customer_service_review.c, s.service.c, s.certificate.c
    order_rows = conn.execute(select(t.service_id, t.status, func.count()).where(
        *active_rows(s.order), t.customer_id == customer_id, t.erp_no.is_not(None), t.status != "batal",
    ).group_by(t.service_id, t.status)).all()
    usage = defaultdict(dict)
    for service_id, status, count in order_rows:
        usage[service_id][status] = count
    expires = dict(conn.execute(select(t.service_id, func.min(cert.expires_on)).select_from(
        s.certificate.join(s.order, result_order_id(cert) == t.id)
    ).where(*active_rows(s.certificate), visible(s.order), t.customer_id == customer_id, cert.revoked_on.is_(None),
            cert.result_type == "sertifikat", cert.expires_on.is_not(None)).group_by(t.service_id)).all())
    reviews = dict((row["rule_id"], row) for row in conn.execute(select(s.customer_service_review).where(
        *active_rows(s.customer_service_review), r.customer_id == customer_id,
    )).mappings())
    rules = defaultdict(list)
    if customer["sector_id"]:
        for row in conn.execute(select(s.service_eligibility).where(
            *active_rows(s.service_eligibility), e.sector_id == customer["sector_id"],
        )).mappings():
            rules[row["service_id"]].append(row)
    output = []
    for service in conn.execute(select(svc.id, svc.name).where(*active_rows(s.service)).order_by(svc.name)).mappings():
        ident = service["id"]
        previous = usage.get(ident, {})
        current = sum(previous.get(status, 0) for status in ("baru", "berjalan"))
        for rule in rules.get(ident, [None]):
            review = reviews.get(rule["id"]) if rule else None
            valid = bool(rule and rule["decision"] == "layak" and rule["authorization_ref"] and review and
                         review["evidence"] and review["conflict_cleared"])
            review_status = review["status"] if valid else "belum_dinilai"
            if (rule and rule["decision"] == "tidak_layak") or (review and review["status"] == "tidak_layak"):
                review_status = "tidak_layak"
            if review_status == "terkualifikasi" and not (review["need_confirmed"] and review["resources_confirmed"]):
                review_status = "layak_potensial"
            expiry = expires.get(ident)
            score = None
            reasons = []
            if valid and review_status in {"layak_potensial", "terkualifikasi"}:
                days = (expiry - local_today()).days if expiry else None
                proximity = max(ZERO, min(Decimal(1), (Decimal(180) - days) / 180)) if days is not None else ZERO
                factors = (review["need_confirmed"], proximity, bool(previous),
                           review["estimated_value"] is not None and review["estimated_value"] > 0, review["resources_confirmed"])
                reasons = [{"factor": key, "weight": rule[key], "points": rule[key] * factor}
                           for key, factor in zip(s.SCORE_WEIGHTS, factors, strict=True)]
                score = sum((reason["points"] for reason in reasons), ZERO)
            output.append({"service_id": ident, "service": service["name"], "orders": sum(previous.values()),
                "active": current, "stage": rule["stage"] if rule else None,
                "rule_id": rule["id"] if rule else None, "review_id": review["id"] if review else None,
                "status": "sedang_aktif" if current else "pernah_digunakan" if previous and review_status == "belum_dinilai" else review_status,
                "review_status": review_status, "score": score, "components": reasons})
    return as_json(output)


@router.get("/pipeline")
def commercial_pipeline(conn=Depends(connection), user=Depends(current_user)):
    allowed(s.RESOURCES["prospects"], user)
    p = s.prospect.c
    rows = conn.execute(select(
        p.status, p.converted_order_id, p.amount, p.probability, p.probability_basis,
        p.follow_up_on, p.created_at, p.service_id,
    ).where(*active_rows(s.prospect))).mappings().all()
    opened = [row for row in rows if row["status"] in OPEN_PIPELINE and row["converted_order_id"] is None]
    won = sum(row["status"] == "menang" for row in rows)
    lost = sum(row["status"] == "kalah" for row in rows)
    as_of = local_today()
    age_ranges = [
        {"label": label, "max_days": days, "count": 0}
        for label, days in (("0–30 hari", 30), ("31–60 hari", 60), ("61–90 hari", 90), ("Lebih dari 90 hari", None))
    ]
    service_ids = {row["service_id"] for row in opened if row["service_id"]}
    service = s.service.c
    labels = dict(conn.execute(select(service.id, service.name).where(
        *active_rows(s.service), service.id.in_(service_ids),
    )).all())
    by_service = defaultdict(lambda: {"count": 0, "estimated": None, "weighted": None})
    values, weighted = [], []
    for row in opened:
        start = row["created_at"]
        if not start.tzinfo:
            start = start.replace(tzinfo=UTC)
        age = (as_of - start.astimezone(JAKARTA).date()).days
        bucket = next(band for band in age_ranges if band["max_days"] is None or age <= band["max_days"])
        bucket["count"] += 1
        ident = row["service_id"] if row["service_id"] in labels else None
        group = by_service[ident]
        group["count"] += 1
        amount = row["amount"]
        if amount is not None:
            values.append(amount)
            group["estimated"] = (group["estimated"] or ZERO) + amount
            if row["probability"] is not None and row["probability_basis"]:
                risk_adjusted = amount * row["probability"] / 100
                weighted.append(risk_adjusted)
                group["weighted"] = (group["weighted"] or ZERO) + risk_adjusted
    by_stage = [{"stage": stage, "count": sum(row["status"] == stage for row in opened)} for stage in OPEN_PIPELINE]
    return as_json({
        "as_of": as_of, "open": len(opened), "won": won, "lost": lost,
        "estimated_value": sum(values, ZERO) if values else None, "weighted": sum(weighted, ZERO) if weighted else None,
        "conversion_rate": Decimal(won) / (won + lost) * 100 if won + lost else None,
        "weightable": len(weighted), "stages": by_stage, "aging": age_ranges,
        "services": [{"id": ident, "name": labels.get(ident), **summary}
                     for ident, summary in sorted(by_service.items(), key=lambda item: (-item[1]["count"], item[0] or 0))],
        "overdue": sum(row["follow_up_on"] is not None and row["follow_up_on"] < as_of for row in opened),
    })


@router.get("/market-map")
def market_map(
    unit: int | None = Query(None, ge=1), sector: int | None = Query(None, ge=1),
    portfolio: int | None = Query(None, ge=1), service: int | None = Query(None, ge=1),
    province: str = Query("", max_length=80), city: str = Query("", max_length=80),
    start: date | None = Query(None, alias="from"), end: date | None = Query(None, alias="to"),
    conn=Depends(connection), user=Depends(current_user),
):
    allowed(s.RESOURCES["customer_sites"], user)
    if start and end and start > end:
        fail("Tanggal awal melebihi akhir periode.")
    site, c, o, a, p = s.customer_site.c, s.customer.c, s.order.c, s.revenue_actual.c, s.prospect.c
    geography = [*active_rows(s.customer_site), visible(s.customer)]
    order_filter = [*active_rows(s.order), o.erp_no.is_not(None), o.status != "batal"]
    order_filter.extend(column == value for column, value in (
        (o.portfolio_id, portfolio), (o.service_id, service),
    ) if value)
    for text, column in ((province, site.province), (city, site.city)):
        if text.strip():
            geography.append(column.icontains(text.strip(), autoescape=True))
    if unit:
        geography.append(site.unit_id == unit)
    if sector:
        geography.append(c.sector_id == sector)
    if portfolio or service:
        geography.append(site.id.in_(select(o.site_id).where(*order_filter).correlate(None)))
    base = s.customer_site.join(s.customer, site.customer_id == c.id)
    total = conn.scalar(select(func.count()).select_from(base).where(*geography))
    verified = [*geography, site.geo_status == "tervalidasi", site.latitude.is_not(None), site.longitude.is_not(None)]
    count = conn.scalar(select(func.count()).select_from(base).where(*verified))
    points = [dict(row) for row in conn.execute(select(
        site.id, site.name, site.customer_id, c.name.label("customer"), site.province, site.city, site.latitude, site.longitude,
    ).select_from(base).where(*verified).order_by(site.id).limit(500)).mappings()]
    all_sites = select(site.id).select_from(base).where(*geography)
    revenue, total_revenue, covered = {}, None, 0
    if can_access(s.RESOURCES["revenue_actuals"], user):
        posted = [*active_rows(s.revenue_actual), a.status == "diakui", *order_filter, o.site_id.in_(all_sites)]
        if start:
            posted.append(a.recognized_on >= start)
        if end:
            posted.append(a.recognized_on <= end)
        revenue = dict(conn.execute(select(o.site_id, func.sum(a.amount)).select_from(
            s.revenue_actual.join(s.order, a.order_id == o.id),
        ).where(*posted).group_by(o.site_id)).all())
        covered = len(revenue)
        total_revenue = sum(revenue.values(), ZERO) if revenue else None
    prospects = {}
    if can_access(s.RESOURCES["prospects"], user):
        prospects = dict(conn.execute(select(p.site_id, func.count()).where(
            *active_rows(s.prospect), p.site_id.in_(all_sites), p.status.in_(OPEN_PIPELINE), p.converted_order_id.is_(None),
            *([p.service_id == service] if service else []),
        ).group_by(p.site_id)).all())
    for point in points:
        amount = revenue.get(point["id"])
        point["revenues"] = amount
        point["share"] = amount / total_revenue * 100 if amount is not None and total_revenue and total_revenue > 0 else None
        point["opportunities"] = prospects.get(point["id"]) if can_access(s.RESOURCES["prospects"], user) else None
    return as_json({
        "points": points, "total_sites": total, "verified": count, "revenue_sites": covered,
        "recorded_revenue": total_revenue, "currency": "IDR", "from": start, "to": end,
        "market_share": None, "market_penetration": None,
    })
