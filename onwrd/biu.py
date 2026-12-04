from sqlalchemy import and_, case, exists, func, or_, select

from . import schema as s
from .common import new_id

SEMARANG = "Cabang Semarang"
PORTFOLIO_SEGMENTS = {"11": "PIK", "12": "LSI", "16": "MIN", "17": "BTBR", "19": "KSP"}
TKDN_PAIR = ("11", "014")
TKDN_SERVICE = "PIK-TKDN"
BIU_WORKFLOW = "BIU – alur non-TKDN"
BIU_STEPS = (
    ("Open order", "open_order", False),
    ("Penerbitan SPH", "umum", False),
    ("Pelaksanaan pekerjaan", "umum", False),
    ("Penyusunan report/sertifikat", "umum", False),
    ("Report/sertifikat terbit", "umum", False),
    ("Proforma PAD/Invoicing", "umum", True),
    ("PAD/Invoicing", "invoicing", False),
    ("Selesai (close order)", "close_order", False),
)
EVIDENCE_KINDS = {"invoice": ("INVOICE", "CM-INVOICE"), "pad": ("PAD", "CM-PAD")}


def biu_portfolio_ids():
    return select(s.portfolio.c.id).where(s.portfolio.c.code.in_(tuple(PORTFOLIO_SEGMENTS.values())))


def ledger_included(ledger, review):
    return case((review.decision.is_(None), ledger.duplicate_candidate.is_(False)),
                else_=review.decision == "masukkan")


def ledger_order_match(ledger, order):
    return and_(ledger.order_no == order.erp_no, ledger.unit == SEMARANG,
                ledger.customer_id == order.customer_id)


def evidence_for_biu(kind):
    ledger, order, review = s.ledger.c, s.order.c, s.ledger_review.c
    return (
        ledger.kind.in_(EVIDENCE_KINDS[kind]),
        exists(select(order.id).where(order.archived.is_(False), ledger_order_match(ledger, order))),
        ~exists(select(review.id).where(review.ledger_id == ledger.id, review.decision == "keluarkan")),
        or_(ledger.duplicate_candidate.is_(False),
            exists(select(review.id).where(review.ledger_id == ledger.id, review.decision == "masukkan"))),
    )


def invoice_issued(order=s.order.c):
    ledger, reviewed, invoice = s.ledger.c, s.ledger_review.c, s.invoice.c
    positive_ledger = exists(select(ledger.id).select_from(s.ledger.outerjoin(s.ledger_review)).where(
        ledger_order_match(ledger, order), ledger.kind == "INVOICE", ledger.amount > 0,
        ledger_included(ledger, reviewed),
    ))
    formal_invoice = exists(select(invoice.id).where(invoice.order_id == order.id, invoice.status == "terbit"))
    return or_(formal_invoice, positive_ledger)


def position(order=s.order.c):
    active = s.stage.c
    next_pending = select(active.name).where(
        active.order_id == order.id, active.status == "berjalan",
    ).order_by(active.sequence.desc()).limit(1).scalar_subquery()
    prior = select(active.name).where(
        active.order_id == order.id, active.status == "selesai",
    ).order_by(active.sequence.desc()).limit(1).scalar_subquery()
    ref = s.source_reference.c
    reported = select(ref.source_data["phase"].as_string()).where(
        ref.dataset == "biu-tkdn-progress", ref.source_data["order_id"].as_integer() == order.id,
    ).limit(1).scalar_subquery()
    return case(
        (order.status == "selesai", "Selesai"),
        (order.status == "batal", "Batal"),
        (invoice_issued(order), "Invoicing"),
        else_=func.coalesce(next_pending, prior, reported, "Open order"),
    )


def standard_workflow(conn, service_id):
    service = conn.execute(select(s.service).where(s.service.c.id == service_id).with_for_update()).mappings().one()
    workflow = s.workflow.c
    current = conn.scalar(select(workflow.id).where(
        workflow.service_id == service_id, workflow.status == "aktif", workflow.archived.is_(False),
    ))
    if current or service["requires_application"] or service["code"] == TKDN_SERVICE:
        return current
    last = conn.scalar(select(func.max(workflow.revision)).where(workflow.service_id == service_id))
    workflow_id = new_id(conn, s.workflow, {
        "service_id": service_id, "name": BIU_WORKFLOW, "revision": (last or 0) + 1, "status": "aktif",
        "source_notes": "Alur operasional BIU berdasarkan ketentuan pengguna. SLA diisi setelah kalender dan target tersedia.",
    })
    predecessor = None
    for sequence, (name, milestone, optional) in enumerate(BIU_STEPS, 1):
        predecessor = new_id(conn, s.workflow_step, {
            "workflow_id": workflow_id, "name": name, "sequence": sequence, "predecessor_id": predecessor,
            "optional": optional, "milestone": milestone,
        })
    return workflow_id
