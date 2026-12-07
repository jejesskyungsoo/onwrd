"""Supply synthetic examples for customer legal files, TKDN letters, and FTE history."""

from datetime import timedelta
from hashlib import sha256

from sqlalchemy import delete, select

from onwrd import schema as s
from onwrd.auth import check_password, password_hash
from onwrd.biu import STAFF_FTE_DATASET, TKDN_SERVICE
from onwrd.common import local_today, log, new_id
from onwrd.config import settings
from onwrd.db import transaction
from onwrd.personnel_history import LETTERS
from onwrd.records import create, update_row
from scripts.intelligence_demo import LOGIN

MARKER = sha256(b"onwrd-synthetic-customer-tkdn-personnel-v1").hexdigest()
NEW_CUSTOMERS = ("DEMO | Sentra Rekayasa", "DEMO | Reka Kemasan", "DEMO | Pabrik Contoh Nusantara")
ERP = "00000000000001"


def sample_pdf(title):
    """Return a printable one-page attachment marked as a simulation."""
    body = f"BT /F1 22 Tf 60 710 Td ({title}) Tj /F1 12 Tf 0 -32 Td (SIMULASI - tidak berlaku sebagai dokumen resmi) Tj ET".encode()
    objects = (
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        f"<< /Length {len(body)} >>".encode() + b"\nstream\n" + body + b"\nendstream",
    )
    data = bytearray(b"%PDF-1.4\n")
    positions = []
    for index, obj in enumerate(objects, 1):
        positions.append(len(data))
        data.extend(f"{index} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref = len(data)
    data.extend(b"xref\n0 6\n0000000000 65535 f \n")
    for position in positions:
        data.extend(f"{position:010d} 00000 n \n".encode())
    data.extend(f"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return bytes(data)


def attachment(conn, parent, record_id, title, revision=1):
    content = sample_pdf(f"{title} - revisi {revision}")
    new_id(conn, s.record_file, {
        parent: record_id, "revision": revision, "filename": f"{title.replace(' ', '-').lower()}-v{revision}.pdf",
        "content": content, "size": len(content), "sha256": sha256(content).hexdigest(), "uploaded_by": LOGIN,
    })


def seed_examples(conn):
    today = local_today()
    workday = today - timedelta(days=1)
    while workday.weekday() >= 5:
        workday -= timedelta(days=1)

    def add(resource, **fields):
        return create(conn, s.RESOURCES[resource], fields, LOGIN)

    for name in NEW_CUSTOMERS:
        customer = add("customers", name=name, location="Semarang, alamat simulasi")
        for kind, label in (("kantor pusat", "Kantor pusat"), ("pabrik", "Pabrik")):
            add("customer_sites", customer_id=customer["id"], kind=kind, name=label,
                address=f"{label} simulasi, Semarang", province="Jawa Tengah", city="Semarang", source_ref="DEMO")
        for kind in ("NIB", "NPWP"):
            doc = add("customer_legal_documents", customer_id=customer["id"], kind=kind,
                      title=f"DEMO | {kind}", issued_on=workday, source_ref="DEMO")
            attachment(conn, "legal_document_id", doc["id"], f"{kind} DEMO")
            if kind == "NIB":
                attachment(conn, "legal_document_id", doc["id"], "NIB DEMO", revision=2)
                update_row(conn, s.customer_legal_document, doc, {"status": "terverifikasi"})

    first_customer = conn.scalar(select(s.customer.c.id).where(s.customer.c.name == NEW_CUSTOMERS[0]))
    tkdn = conn.execute(select(s.service).where(s.service.c.code == TKDN_SERVICE)).mappings().first()
    if tkdn is None:
        portfolio = conn.scalar(select(s.portfolio.c.id).where(s.portfolio.c.code == "PIK"))
        tkdn = add("services", portfolio_id=portfolio, code=TKDN_SERVICE, name="DEMO | Verifikasi TKDN",
                   requires_application=True)
    people = conn.execute(select(s.employee).where(s.employee.c.name.in_(
        ("DEMO | Personel A", "DEMO | Personel B"),
    )).order_by(s.employee.c.name)).mappings().all()
    order = add("orders", erp_no=ERP, title="DEMO | Verifikasi TKDN", customer_id=first_customer,
                portfolio_id=tkdn["portfolio_id"], service_id=tkdn["id"], coordinator_id=people[0]["id"],
                received_on=workday, target_on=today + timedelta(days=14))
    assignments = [
        add("assignments", order_id=order["id"], employee_id=person["id"], assignment_role="Verifikator",
            start_on=workday, end_on=today + timedelta(days=5))
        for person in people
    ]
    for code, phase, day in (("OM", "Opening Meeting", workday), ("VL", "Verifikasi Lapangan", today + timedelta(days=5))):
        letter = add("task_letters", order_id=order["id"], phase=phase, letter_no=f"DEMO-ST-{code}-001",
                     subject=phase, issued_on=workday, start_on=day, end_on=day)
        conn.execute(s.task_letter_verifier.insert(), [
            {"task_letter_id": letter["id"], "assignment_id": assignment["id"]} for assignment in assignments
        ])
        attachment(conn, "task_letter_id", letter["id"], f"Surat Tugas {phase} DEMO")

    batch = new_id(conn, s.imports, {
        "dataset": STAFF_FTE_DATASET, "sha256": MARKER, "filename": "DEMO | Riwayat FTE personel",
        "summary": {"state": "synthetic"},
    })
    for index, person in enumerate(people, 1):
        observation = new_id(conn, s.fte_observation, {
            "source_key": f"DEMO-TKDN-{index}", "import_id": batch, "source_row": index,
            "source_person": person["name"], "employee_id": person["id"], "month": workday.replace(day=1),
            "source_orders": ERP, "source_customer": NEW_CUSTOMERS[0], "work": order["title"],
            "basis": "workbook", "hours": 8,
        })
        conn.execute(s.fte_order_link.insert().values(observation_id=observation, order_id=order["id"]))
    new_id(conn, s.source_reference, {
        "source_key": "DEMO-LETTER-VL", "dataset": LETTERS, "sheet": "DEMO", "row_no": 1,
        "label": "DEMO-ST-VL-001", "source_data": {
            "recipient": NEW_CUSTOMERS[0], "letter_date": workday.isoformat(), "order_id": order["id"],
            "letter_no": "DEMO-ST-VL-001", "subject": "Verifikasi Lapangan",
        },
    })
    log(conn, LOGIN, "seed-demo", "import_runs", batch)


def configure_viewer(conn, password):
    account = conn.execute(select(s.users).where(s.users.c.username == "testing")).mappings().first()
    if account is None:
        account_id = new_id(conn, s.users, {
            "username": "testing", "name": "Viewer Demo", "password_hash": password_hash(password),
            "role": "viewer", "active": True,
        })
        log(conn, LOGIN, "create", "users", account_id)
    elif account["role"] != "viewer" or not account["active"]:
        raise ValueError("Akun testing yang tersedia harus merupakan Viewer aktif.")
    elif not check_password(account["password_hash"], password):
        conn.execute(s.users.update().where(s.users.c.id == account["id"]).values(password_hash=password_hash(password)))
        conn.execute(delete(s.sessions).where(s.sessions.c.user_id == account["id"]))
        log(conn, LOGIN, "password", "users", account["id"])


def prepare_corrections(viewer_password=None):
    if not settings().synthetic_demo:
        raise ValueError("Contoh hanya dapat dimuat pada database sintetis demo.")
    with transaction() as conn:
        if not conn.scalar(select(s.imports.c.id).where(s.imports.c.sha256 == MARKER)):
            seed_examples(conn)
        if viewer_password:
            configure_viewer(conn, viewer_password)
