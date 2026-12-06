"""Order-level DP, claims, receivable eligibility, and PAD age."""

from calendar import monthrange
from collections import defaultdict
from decimal import Decimal

from sqlalchemy import func, select

from . import schema as s
from .access import visible
from .biu import TKDN_SERVICE, phase_reached

ZERO = Decimal(0)


def after_months(day, months):
    year, month = divmod(day.year * 12 + day.month - 1 + months, 12)
    month += 1
    return day.replace(year=year, month=month, day=min(day.day, monthrange(year, month)[1]))


def aging_bucket(issued, day):
    if issued is None or day < issued:
        return None
    for months, label in (
        (3, "0–<3 bulan"), (6, "3–<6 bulan"), (12, "6–<12 bulan"),
        (24, "1–<2 tahun"), (36, "2–3 tahun"),
    ):
        boundary = after_months(issued, months)
        if day < boundary or (months == 36 and day == boundary):
            return label
    return ">3 tahun"


def billing_for_orders(conn, orders, today):
    ids = {row["id"] for row in orders}
    if not ids:
        return {}
    i, p, a = s.invoice.c, s.payment.c, s.pad.c
    paid = select(p.invoice_id, func.sum(p.amount).label("paid")).where(
        p.archived.is_(False), p.paid_on <= today,
    ).group_by(p.invoice_id).subquery()
    invoices, pads = defaultdict(list), defaultdict(list)
    for row in conn.execute(select(i.id, i.order_id, i.number, i.kind, i.amount, i.issued_on, paid.c.paid)
                            .select_from(s.invoice.outerjoin(paid, i.id == paid.c.invoice_id)).where(
        i.order_id.in_(ids), visible(s.invoice), i.status == "terbit", i.issued_on <= today,
    ).order_by(i.issued_on, i.id)).mappings():
        invoices[row["order_id"]].append(dict(row))
    for row in conn.execute(select(a.id, a.order_id, a.reference, a.issued_on, a.actual_amount, a.status).where(
        a.order_id.in_(ids), visible(s.pad), a.archived.is_(False),
    ).order_by(a.issued_on, a.id)).mappings():
        issue = row["issued_on"]
        age = (today - issue).days if issue and issue <= today else None
        pads[row["order_id"]].append(dict(
            row, age_days=age, aging_bucket=aging_bucket(issue, today),
            review_required=bool(row["status"] == "disetujui" and age is not None and today >= after_months(issue, 6)),
        ))
    o, srv, cert, prod = s.order.c, s.service.c, s.certificate.c, s.product.c
    flags = dict((row.id, row) for row in conn.execute(select(
        o.id, srv.code,
        phase_reached(o, ("draft_report", "final_result", "invoicing")).label("draft_reached"),
        phase_reached(o, ("invoicing",)).label("invoice_stage"),
    ).select_from(s.order.join(s.service)).where(o.id.in_(ids), visible(s.order))))
    cert_order = func.coalesce(cert.order_id, prod.order_id)
    claims = dict(conn.execute(select(cert_order, func.max(cert.issued_on)).select_from(
        s.certificate.outerjoin(s.product, cert.product_id == prod.id)
    ).where(
        cert_order.in_(ids), cert.archived.is_(False), cert.result_type == "sertifikat",
        cert.issued_on <= today,
    ).group_by(cert_order)).all())

    result = {}
    for row in orders:
        ident, total = row["id"], row["contract_value"]
        flags_for_order = flags.get(ident)
        if flags_for_order is None:
            continue
        bills = invoices[ident]
        dp = sum((item["paid"] or ZERO for item in bills if item["kind"] == "dp"), ZERO)
        received = sum((item["paid"] or ZERO for item in bills), ZERO)
        remaining = max(ZERO, total - received) if total is not None else None
        tkdn = flags_for_order.code == TKDN_SERVICE
        claim_on = claims.get(ident) if tkdn else None
        eligible_bill_dates = [item["issued_on"] for item in bills if item["kind"] != "dp"]
        first_invoice = min(eligible_bill_dates, default=None)
        open_bill_dates = [item["issued_on"] for item in bills if item["kind"] != "dp" and (item["paid"] or ZERO) < item["amount"]]
        invoice_on = min(open_bill_dates, default=first_invoice)
        recognized = row["status"] != "batal" and (
            bool(claim_on) if tkdn else bool(flags_for_order.invoice_stage and first_invoice and first_invoice < today)
        )
        aging_on = invoice_on if recognized and remaining and invoice_on and invoice_on < today else None
        ready = flags_for_order.draft_reached or row["report_ready_on"] is not None
        result[ident] = {
            "tkdn": tkdn, "ready_to_bill": bool(ready and row["status"] != "batal"),
            "dp_received": dp, "payments_received": received, "contract_remaining": remaining,
            "claim_on": claim_on, "invoice_on": invoice_on,
            "receivable": remaining if recognized and (not tkdn or invoice_on) else None,
            "tkdn_claim": remaining if tkdn and recognized and not invoice_on else None,
            "invoice_age_days": (today - aging_on).days if aging_on else None,
            "aging_bucket": aging_bucket(aging_on, today), "pads": pads[ident], "invoices": bills,
        }
    return result
