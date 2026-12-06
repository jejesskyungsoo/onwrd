from sqlalchemy import Date, String, and_, case, cast, exists, func, or_, select
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.sql.functions import FunctionElement

from . import schema as s
from .common import new_id

SEMARANG = "Cabang Semarang"
PORTFOLIO_SEGMENTS = {"11": "PIK", "12": "LSI", "16": "MIN", "17": "BTBR", "19": "KSP"}
TKDN_PAIR = ("11", "014")
TKDN_SERVICE = "PIK-TKDN"
STAFF_FTE_DATASET = "biu-staff-workload"
BIU_WORKFLOW = "BIU – alur non-TKDN"
TKDN_WORKFLOW = "TKDN – alur operasional"
BIU_STEPS = (
    ("Open ERP", "open_order", False),
    ("Penerbitan SPH", "persiapan", False),
    ("Penentuan personel", "persiapan", False),
    ("Pelaksanaan pekerjaan", "pelaksanaan", False),
    ("Draf report/sertifikat", "draft_report", False),
    ("Report/sertifikat terbit", "final_result", False),
    ("Proforma PAD/Invoice", "umum", True),
    ("PAD/Invoice terbit", "invoicing", False),
    ("Selesai (close order)", "close_order", False),
)
TKDN_STEPS = (
    ("Open ERP dan pencatatan SIINas", "open_order", False),
    ("Penerbitan SPH", "persiapan", False),
    ("Pemeriksaan DP atau pelunasan awal", "persiapan", True),
    ("Verifikasi lingkup dan produk", "persiapan", False),
    ("Penentuan personel dan surat tugas", "persiapan", False),
    ("Opening meeting", "pelaksanaan", False),
    ("QC kelengkapan cabang", "pelaksanaan", False),
    ("Pemeriksaan identitas perusahaan", "pelaksanaan", False),
    ("Survei lapangan", "pelaksanaan", False),
    ("Assessment dan draf laporan", "draft_report", False),
    ("QC pusat", "umum", False),
    ("Persetujuan pusat dan kelengkapan dokumen", "umum", False),
    ("Dokumen siap unggah SIINas", "siap_unggah", False),
    ("Unggah SIINas", "unggah_siinas", False),
    ("Pemeriksaan Kemenperin", "umum", False),
    ("Sertifikat terbit", "final_result", False),
    ("PAD/Invoice terbit", "invoicing", False),
    ("Selesai (close order)", "close_order", False),
)
EVIDENCE_KINDS = {"invoice": ("INVOICE", "CM-INVOICE"), "pad": ("PAD", "CM-PAD")}


def biu_portfolio_ids():
    return select(s.portfolio.c.id).where(s.portfolio.c.code.in_(tuple(PORTFOLIO_SEGMENTS.values())))


def biu_roster_scope():
    roster = s.employee.alias("verified_biu_roster").c
    return or_(s.employee.c.biu_roster.is_(True), ~exists(select(roster.id).where(roster.biu_roster.is_(True))))


def latest_staff_fte():
    runs = s.imports.c
    return select(func.max(runs.id)).where(runs.dataset == STAFF_FTE_DATASET).correlate(None).scalar_subquery()


def current_fte_scope():
    latest = latest_staff_fte()
    return or_(latest.is_(None), s.fte_observation.c.import_id == latest)


def ledger_included(ledger, review):
    return case((review.decision.is_(None), ledger.duplicate_candidate.is_(False)),
                else_=review.decision == "masukkan")


def ledger_order_match(ledger, order):
    unit_name = select(s.unit.c.name).where(s.unit.c.id == order.unit_id).correlate_except(s.unit).scalar_subquery()
    same_unit = or_(
        ledger.unit_id == order.unit_id,
        and_(ledger.unit_id.is_(None), func.lower(ledger.unit) == func.lower(func.coalesce(unit_name, SEMARANG))),
        and_(order.unit_id.is_(None), func.lower(ledger.unit) == SEMARANG.lower()),
    )
    return and_(ledger.order_no == order.erp_no, same_unit, ledger.customer_id == order.customer_id)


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
    formal_invoice = exists(select(invoice.id).where(
        invoice.order_id == order.id, invoice.status == "terbit", invoice.kind != "dp",
    ))
    return or_(formal_invoice, positive_ledger)


class JakartaDate(FunctionElement):
    type = Date()
    inherit_cache = True


@compiles(JakartaDate, "postgresql")
def _postgres_jakarta_date(element, compiler, **kwargs):
    stamp, = element.clauses
    return compiler.process(func.date(func.timezone("Asia/Jakarta", stamp)), **kwargs)


@compiles(JakartaDate, "sqlite")
def _sqlite_jakarta_date(element, compiler, **kwargs):
    stamp, = element.clauses
    return compiler.process(func.date(stamp, "+07:00"), **kwargs)


def order_period(order=s.order.c):
    return func.coalesce(order.received_on, order.source_seen_on, order.erp_registered_on,
                         case((order.draft_no.is_not(None), JakartaDate(order.created_at))))


def order_number(order=s.order.c):
    return func.coalesce(order.erp_no, order.draft_no, cast(order.id, String))


def result_order_id(result=s.certificate.c):
    product = s.product.c
    parent = select(product.order_id).where(product.id == result.product_id).correlate_except(s.product)
    return func.coalesce(result.order_id, parent.scalar_subquery())


def stage_phase(step=s.workflow_step.c):
    # Existing published workflows retain their original names and IDs.
    name = func.lower(step.name)
    return case(
        (step.milestone != "umum", step.milestone),
        (or_(name.like("pelaksanaan%"), name.like("%survey%"), name.like("%survei%"), name.like("opening meeting%")), "pelaksanaan"),
        (or_(name.like("%draft%"), name.like("%draf%"), name.like("penyusunan report%"), name.like("assessment%")), "draft_report"),
        (or_(name.like("report/sertifikat terbit%"), name.like("terbit sertifikat%")), "final_result"),
        else_="umum",
    )


def phase_reached(order=s.order.c, phases=("pelaksanaan", "draft_report", "final_result")):
    st, step = s.stage.c, s.workflow_step.c
    return exists(select(st.id).select_from(s.stage.join(s.workflow_step)).where(
        st.order_id == order.id, st.status.in_(("berjalan", "selesai")),
        stage_phase(step).in_(phases),
        or_(st.started_on.is_not(None), st.completed_on.is_not(None)),
    ))


def progress_state(order=s.order.c):
    return case(
        (order.status == "batal", "batal"),
        (order.status == "selesai", "selesai"),
        (order.erp_no.is_(None), "draf"),
        (phase_reached(order), "aktif"),
        (and_(order.source_seen_on.is_not(None), order.erp_registered_on.is_(None)), "historis"),
        else_="belum_mulai",
    )


def operational_position(order=s.order.c):
    st, ref = s.stage.c, s.source_reference.c
    current = select(st.name).where(
        st.order_id == order.id, st.status == "berjalan",
    ).order_by(st.sequence.desc()).limit(1).scalar_subquery()
    last = select(st.name).where(
        st.order_id == order.id, st.status == "selesai",
    ).order_by(st.sequence.desc()).limit(1).scalar_subquery()
    reported = select(ref.source_data["phase"].as_string()).where(
        ref.dataset == "biu-tkdn-progress", ref.source_data["order_id"].as_integer() == order.id,
    ).limit(1).scalar_subquery()
    return case(
        (order.status == "selesai", "Selesai"),
        (order.status == "batal", "Batal"),
        (current.is_not(None), current),
        (order.erp_no.is_(None), func.coalesce(last, "Draf ERP")),
        (progress_state(order) == "historis", func.coalesce(reported, "Progres belum tercatat")),
        else_=func.coalesce(last, "Open ERP, belum mulai"),
    )


def position(order=s.order.c):
    """Keep the legacy combined badge on existing API consumers."""
    return case(
        (order.status == "selesai", "Selesai"),
        (order.status == "batal", "Batal"),
        (invoice_issued(order), "Invoicing"),
        else_=operational_position(order),
    )


def standard_workflow(conn, service_id):
    service = conn.execute(select(s.service).where(s.service.c.id == service_id).with_for_update()).mappings().one()
    w = s.workflow.c
    current = conn.execute(select(s.workflow).where(
        w.service_id == service_id, w.status == "aktif", w.archived.is_(False),
    ).order_by(w.revision.desc())).mappings().first()
    tkdn = service["code"] == TKDN_SERVICE
    if current:
        built_in = current["name"] == BIU_WORKFLOW and not tkdn
        revised = conn.scalar(select(s.workflow_step.c.id).where(
            s.workflow_step.c.workflow_id == current["id"], s.workflow_step.c.milestone == "draft_report",
        ).limit(1))
        if not built_in or revised is not None:
            return current["id"]
    if service["requires_application"] and not tkdn:
        return None
    last = conn.scalar(select(func.max(w.revision)).where(w.service_id == service_id))
    workflow_id = new_id(conn, s.workflow, {
        "service_id": service_id, "name": TKDN_WORKFLOW if tkdn else BIU_WORKFLOW,
        "revision": (last or 0) + 1, "status": "aktif",
        "source_notes": "Alur BIU operasional. Target internal draf dan target unggah SIINas memakai kalender kerja.",
    })
    predecessor = None
    for sequence, (name, milestone, optional) in enumerate(TKDN_STEPS if tkdn else BIU_STEPS, 1):
        predecessor = new_id(conn, s.workflow_step, {
            "workflow_id": workflow_id, "name": name, "sequence": sequence, "predecessor_id": predecessor,
            "optional": optional, "milestone": milestone,
        })
    if current:
        templates = conn.execute(select(s.document_master).where(
            s.document_master.c.workflow_id == current["id"], s.document_master.c.archived.is_(False),
        )).mappings()
        for template in templates:
            new_id(conn, s.document_master, {
                "workflow_id": workflow_id, "name": template["name"], "scope": template["scope"],
                "required": template["required"],
            })
        conn.execute(s.workflow.update().where(w.id == current["id"]).values(
            status="digantikan", version=w.version + 1,
        ))
    return workflow_id
