"""Actionable warnings and reconciled data-quality counts."""

from datetime import timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends
from sqlalchemy import exists, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from . import schema as s
from .access import visible
from .auth import current_user
from .capacity import capacity_report
from .commercial import OPEN_PIPELINE
from .common import allowed, as_json, can_access, local_today, log
from .continuity import active_rows, expiry_rules, expiry_status
from .db import connection, transaction
from .forecast import forecast_report

router = APIRouter(prefix="/intelligence", tags=["governance"])


def settings_for_alerts(conn):
    defaults = {"capacity_load_pct": 100, "deadline_days": 7, "competency_expiry_days": 30}
    c = s.intelligence_setting.c
    defaults.update(dict(conn.execute(select(c.key, c.value).where(c.archived.is_(False))).all()))
    return defaults


def alert(alert_type, entity, ident, reason, due=None, owner=None, priority="sedang", discriminator=None):
    return {
        "alert_type": alert_type, "entity": entity, "entity_id": ident, "reason": reason,
        "due_on": due, "owner_id": owner, "priority": priority,
        "rule_key": f"{alert_type}:{entity}:{ident}:{discriminator or due or ''}",
        "source_ref": "Pemeriksaan ONWRD",
    }


def customer_warnings(conn, user, day):
    if can_access(s.RESOURCES["certificates"], user):
        rules = expiry_rules(conn)
        if rules:
            c = s.certificate.c
            for row in conn.execute(select(s.certificate).where(
                *active_rows(s.certificate), c.result_type == "sertifikat", c.revoked_on.is_(None),
                c.expires_on.between(day - timedelta(days=90), day + timedelta(days=max(x["days"] for x in rules))),
            ).order_by(c.expires_on).limit(500)).mappings():
                distance, state, priority = expiry_status(row, day, rules)
                if priority:
                    yield alert("certificate_expiry", "certificates", row["id"],
                                f"Sertifikat {row['number']} · {state.replace('_', ' ')} ({distance} hari).",
                                row["expires_on"], row["account_owner_id"], priority)
    if can_access(s.RESOURCES["prospects"], user):
        p = s.prospect.c
        for row in conn.execute(select(p.id, p.title, p.pic_id, p.follow_up_on, p.source_kind).where(
            *active_rows(s.prospect), p.status.in_(OPEN_PIPELINE), p.converted_order_id.is_(None), p.follow_up_on < day,
        ).order_by(p.follow_up_on).limit(500)):
            kind = "renewal_overdue" if row.source_kind == "renewal" else "opportunity"
            yield alert(kind, "prospects", row.id, "Tindak lanjut terlambat · " + row.title,
                        row.follow_up_on, row.pic_id, "tinggi")


def operational_warnings(conn, user, day, config):
    if can_access(s.RESOURCES["orders"], user):
        o = s.order.c
        for row in conn.execute(select(o.id, o.title, o.target_on, o.pic_id).where(
            *active_rows(s.order), o.erp_no.is_not(None), o.status.in_(("baru", "berjalan")),
            o.target_on.between(day - timedelta(days=30), day + timedelta(days=config["deadline_days"])),
        ).order_by(o.target_on).limit(500)):
            yield alert("deadline", "orders", row.id, "Periksa tenggat pekerjaan · " + row.title,
                        row.target_on, row.pic_id, "tinggi" if row.target_on < day else "sedang")
    if can_access(s.RESOURCES["competencies"], user):
        c = s.competency.c
        for row in conn.execute(select(c.id, c.employee_id, c.expires_on, c.name).where(
            *active_rows(s.competency), c.certificate_no.is_not(None),
            (c.validation_state.is_(None) | (c.validation_state == "tervalidasi")),
            c.expires_on.between(day - timedelta(days=90), day + timedelta(days=config["competency_expiry_days"])),
        ).order_by(c.expires_on).limit(500)):
            yield alert("competency_expiry", "competencies", row.id, "Periksa masa berlaku brevet · " + row.name,
                        row.expires_on, row.employee_id, "tinggi" if row.expires_on < day else "sedang")
    if can_access(s.RESOURCES["activities"], user) and can_access(s.RESOURCES["workload_estimates"], user):
        report = capacity_report(day.replace(day=1), None, None, None, None, None, "", Decimal(1), conn, user)
        for row in report["people"]:
            if row["projected_load"] is not None and Decimal(row["projected_load"]) > config["capacity_load_pct"]:
                yield alert("capacity", "employees", row["id"], "Proyeksi beban melampaui ambang kapasitas.",
                            day.replace(day=1), row["id"], "tinggi")


def financial_warnings(conn, user, day):
    if can_access(s.RESOURCES["invoices"], user):
        i, p = s.invoice.c, s.payment.c
        paid = select(func.sum(p.amount)).where(p.invoice_id == i.id, p.archived.is_(False), p.paid_on <= day).scalar_subquery()
        for row in conn.execute(select(i.id, i.number, i.due_on).where(
            visible(s.invoice), i.status == "terbit", i.due_on < day, i.amount > func.coalesce(paid, 0),
        ).order_by(i.due_on).limit(500)):
            yield alert("invoice", "invoices", row.id, "Invoice lewat jatuh tempo · " + row.number, row.due_on, priority="tinggi")
    if can_access(s.RESOURCES["revenue_targets"], user):
        t = s.revenue_target.c
        month = day.replace(day=1)
        targets = conn.execute(select(t.id, t.amount).where(
            *active_rows(s.revenue_target), t.month == month,
        ).order_by(t.id)).all()
        if len(targets) == 1 and can_access(s.RESOURCES["revenue_actuals"], user):
            model = forecast_report(conn, month, None, user)
            combined = model["bottom_up"]
            if combined is not None and combined < targets[0].amount:
                yield alert("forecast_gap", "revenue_targets", targets[0].id,
                            "Total komponen forecast terukur di bawah target. Tinjau cakupan data.", month, priority="sedang")
    if can_access(s.RESOURCES["ledger_reviews"], user):
        l, r = s.ledger.c, s.ledger_review.c
        candidates = conn.scalars(select(l.id).where(
            visible(s.ledger), l.duplicate_candidate.is_(True), ~exists(select(r.id).where(r.ledger_id == l.id)),
        ).order_by(l.id).limit(10))
        for ident in candidates:
            yield alert("reconciliation", "revenue_ledger", ident, "Kandidat duplikasi ledger belum ditinjau.")


@router.post("/action-center/refresh")
def refresh_actions(user=Depends(current_user)):
    allowed(s.RESOURCES["action_items"], user, True)
    day = local_today()
    with transaction() as conn:
        params = settings_for_alerts(conn)
        created = 0
        writer = pg_insert if conn.dialect.name == "postgresql" else sqlite_insert
        candidates = [
            *customer_warnings(conn, user, day), *operational_warnings(conn, user, day, params),
            *financial_warnings(conn, user, day),
        ]
        for item in candidates:
            result = conn.execute(writer(s.action_item).values(
                **item, status="terbuka", created_by=user["username"], updated_by=user["username"],
            ).on_conflict_do_nothing(index_elements=[s.action_item.c.rule_key]))
            created += result.rowcount
        log(conn, user["username"], "refresh", "action_items", detail={"created": created, "candidates": len(candidates)})
        return {"created": created, "candidates": len(candidates)}


@router.get("/data-quality")
def data_quality(conn=Depends(connection), user=Depends(current_user)):
    allowed(s.RESOURCES["import_runs"], user)
    o, site, c, l, r, a = s.order.c, s.customer_site.c, s.certificate.c, s.ledger.c, s.ledger_review.c, s.assignment.c
    known = [
        ("draft_orders", s.order, [*active_rows(s.order), o.erp_no.is_(None)]),
        ("orders_without_site", s.order, [*active_rows(s.order), o.site_id.is_(None), o.erp_no.is_not(None)]),
        ("sites_unverified", s.customer_site, [*active_rows(s.customer_site), site.geo_status != "tervalidasi"]),
        ("unknown_expiry", s.certificate, [*active_rows(s.certificate), c.result_type == "sertifikat", c.validity == "belum_diketahui"]),
        ("ledger_duplicates_pending", s.ledger, [visible(s.ledger), l.duplicate_candidate.is_(True),
                                 ~exists(select(r.id).where(r.ledger_id == l.id))]),
        ("worked_without_logs", s.assignment, [*active_rows(s.assignment), a.worked_on.is_not(None),
                                               ~exists(select(s.activity.c.id).where(
            s.activity.c.assignment_id == a.id, s.activity.c.archived.is_(False), s.activity.c.status == "disetujui",
        ))]),
    ]
    counts = {key: conn.scalar(select(func.count()).select_from(table).where(*terms))
              for key, table, terms in known if can_access(s.RESOURCES[table.name], user)}
    ledger = []
    if can_access(s.RESOURCES["revenue_ledger"], user):
        ledger = [dict(row) for row in conn.execute(select(l.currency, func.count().label("rows"),
            func.sum(l.amount).label("signed_total")).where(visible(s.ledger)).group_by(l.currency)).mappings()]
    return as_json({"as_of": local_today(), "checks": counts, "source_ledger": ledger})
