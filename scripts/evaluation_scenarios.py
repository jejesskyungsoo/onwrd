"""Connected examples for evaluating the existing ONWRD menus."""

from calendar import monthrange
from datetime import timedelta
from decimal import Decimal
from hashlib import sha256

from sqlalchemy import func, select

from onwrd import schema as s
from onwrd.actions import dispatch
from onwrd.analytics import Scope, pad_projection
from onwrd.biu import TKDN_SERVICE, ledger_included, ledger_order_match, standard_workflow
from onwrd.common import as_json, log, new_id, one
from onwrd.operations import clone_workflow
from onwrd.records import create, pad_history, update_row

ACTOR = "admin-evaluasi"
DEMO = "DEMO | khusus evaluasi"

# Existing service codes from the BIU snapshot. The labels describe examples.
EXAMPLES = (
    ("PIK-TKDN", "Verifikasi TKDN", "Panel distribusi tegangan rendah", "Peralatan listrik", "PT Demo Panel Nusantara", "Semarang"),
    ("PIK-011", "Inspeksi barang perdagangan", "Komponen mekanik", "Komponen industri", "PT Demo Logistik Kendal", "Kendal"),
    ("LSI-021", "Inspeksi fasilitas publik", "Instalasi pengolahan air", "Sarana layanan publik", "PT Demo Sarana Tirta", "Salatiga"),
    ("KSP-094", "Fumigasi muatan ekspor", "Kontainer komoditas agri", "Kargo curah kemasan", "PT Demo Higiene Pesisir", "Demak"),
    ("BTBR-072", "Survei kuantitas batubara", "Batubara curah", "Bahan bakar padat", "PT Demo Energi Pantura", "Jepara"),
    ("MIN-061", "Inspeksi kuantitas bahan tambang", "Batuan andesit", "Mineral dan batuan", "PT Demo Mineral Jawa", "Rembang"),
)
PEOPLE = (
    ("Demo Damar Prasetya", "Koordinator", 5),
    ("Demo Nadia Saraswati", "PIC", 3),
    ("Demo Bagas Pranoto", "Assessor", 2),
    ("Demo Laras Wulandari", "Assessor", 4),
    ("Demo Raka Wijaya", "PIC", 6),
    ("Demo Putri Amalia", "Assessor", 5),
    ("Demo Arif Hidayat", "PIC", 3),
    ("Demo Rini Kusuma", "Assessor", 6),
)


def add(conn, table, **data):
    return create(conn, s.RESOURCES[table.name], data, ACTOR)


def act(conn, table, row, action, **body):
    values, update = dispatch(conn, table, row, action, body, DEMO, ACTOR)
    if not update:
        return values
    result = update_row(conn, table, row, values)
    log(conn, ACTOR, action, table.name, row["id"], DEMO)
    if table is s.pad:
        pad_history(conn, result, ACTOR, DEMO)
    return result


def ids(conn, table, **matches):
    return conn.execute(select(table).filter_by(**matches)).mappings()


def file_sample(conn, table, key, parent, filename, line, **extra):
    content = (DEMO + "\n" + line + "\n").encode("utf-8")
    new_id(conn, table, {
        key: parent, "filename": filename, "content": content, "size": len(content),
        "sha256": sha256(content).hexdigest(), **extra,
    })


def typical_values(conn):
    """Use retained, signed IDR evidence per order, keeping the ledger intact."""
    o, l, r = s.order.c, s.ledger.c, s.ledger_review.c
    net = func.sum(l.amount)
    amounts = select(o.id, o.service_id, o.portfolio_id, net.label("amount")).select_from(
        s.order.join(s.ledger, ledger_order_match(l, o)).outerjoin(s.ledger_review)
    ).where(
        l.currency == "IDR", l.kind.in_(("INVOICE", "CM-INVOICE")),
        ledger_included(l, r), o.archived.is_(False),
    ).group_by(o.id, o.service_id, o.portfolio_id).having(net > 0).subquery()
    median = func.percentile_cont(0.5).within_group(amounts.c.amount)
    by_service = dict(conn.execute(select(amounts.c.service_id, median).group_by(amounts.c.service_id)).all())
    by_portfolio = dict(conn.execute(select(amounts.c.portfolio_id, median).group_by(amounts.c.portfolio_id)).all())
    return by_service, by_portfolio


def calendar_and_targets(conn, today):
    start, end = today - timedelta(days=70), today + timedelta(days=56)
    known = dict(conn.execute(select(s.calendar.c.day, s.calendar.c.is_workday)).all())
    for offset in range((end - start).days + 1):
        day = start + timedelta(days=offset)
        if day not in known:
            known[day] = day.weekday() < 5
            add(conn, s.calendar, day=day, is_workday=known[day], description=DEMO + " | Kalender evaluasi")
    month = today.replace(day=1)
    if not ids(conn, s.fte_setting, month=month).first():
        days = (month + timedelta(days=index) for index in range(monthrange(month.year, month.month)[1]))
        add(conn, s.fte_setting, month=month, monthly_hours=sum(8 for day in days if known[day]),
            name="DEMO | Jam per 1 FTE", notes="8 jam per hari kerja dari kalender evaluasi. Parameter provisional.")
    for annual in ids(conn, s.annual_target, year=month.year):
        if not ids(conn, s.revenue_target, portfolio_id=annual["portfolio_id"], month=month).first():
            add(conn, s.revenue_target, portfolio_id=annual["portfolio_id"], month=month,
                amount=(annual["amount"] / 12).quantize(Decimal("0.01")),
                source_reference=DEMO + " | ilustrasi 1/12 RKAP tahunan")
    return known


def demo_workflow(conn, service):
    flow = s.workflow.c
    original = conn.execute(select(s.workflow).where(
        flow.service_id == service["id"], flow.archived.is_(False),
    ).order_by((flow.status == "aktif").desc(), flow.revision.desc())).mappings().first()
    if original is None:
        flow_id = standard_workflow(conn, service["id"])
        if flow_id is None:
            raise ValueError("Referensi workflow TKDN tidak ada di snapshot.")
        original = one(conn, s.workflow, flow_id)
    draft = one(conn, s.workflow, clone_workflow(conn, original))
    draft = update_row(conn, s.workflow, draft, {"name": f"DEMO | {service['name']}"})
    steps = sorted(ids(conn, s.workflow_step, workflow_id=draft["id"]), key=lambda row: row["sequence"])
    if service["code"] == TKDN_SERVICE and not any(row["milestone"] == "close_order" for row in steps):
        first, last = steps[0], steps[-1]
        update_row(conn, s.workflow_step, first, {"milestone": "open_order"})
        # Insert invoicing before the source workflow's final payment step.
        payment = update_row(conn, s.workflow_step, last, {"sequence": last["sequence"] + 1})
        billing = new_id(conn, s.workflow_step, {
            "workflow_id": draft["id"], "sequence": last["sequence"], "name": "PAD/Invoicing",
            "milestone": "invoicing", "predecessor_id": last["predecessor_id"],
        })
        update_row(conn, s.workflow_step, payment, {"predecessor_id": billing})
        new_id(conn, s.workflow_step, {
            "workflow_id": draft["id"], "sequence": payment["sequence"] + 1,
            "name": "Selesai (close order)", "milestone": "close_order", "predecessor_id": payment["id"],
        })
    for scope, title in (("order", "Surat penugasan"), ("produk", "Laporan pemeriksaan")):
        name = "DEMO | " + title
        if not ids(conn, s.document_master, workflow_id=draft["id"], name=name, scope=scope).first():
            add(conn, s.document_master, workflow_id=draft["id"], name=name, scope=scope)
    return act(conn, s.workflow, draft, "publish")


def stage_progress(conn, order, scenario, today):
    t, w = s.stage, s.workflow_step
    rows = conn.execute(select(t, w.c.milestone).join(w).where(t.c.order_id == order["id"])
                        .order_by(t.c.sequence)).mappings().all()
    billing = next(row["sequence"] for row in rows if row["milestone"] == "invoicing")
    active = 3
    if scenario in {"baru", "batal"}:
        return None, None
    stop = {"berjalan": active, "tagihan": billing, "selesai": rows[-1]["sequence"]}[scenario]
    active_stage = None
    for record in rows:
        seq = record["sequence"]
        if seq > stop or record["status"] == "selesai":
            continue
        row = {column.name: record[column.name] for column in t.columns}
        started = min(order["received_on"] + timedelta(days=seq - 1), today)
        row = update_row(conn, t, row, {
            "started_on": started, "target_on": started + timedelta(days=3), "evidence": DEMO,
        })
        if row["optional"]:
            act(conn, t, row, "skip")
            continue
        row = act(conn, t, row, "start")
        if seq < stop or scenario == "selesai":
            row = update_row(conn, t, row, {"completed_on": started})
            act(conn, t, row, "complete")
        else:
            active_stage = row["id"]
    return active_stage, order["received_on"] + timedelta(days=billing - 1)


def seed_assignment(conn, order, product, member, scenario, key, today, workdays):
    start = order["received_on"] + timedelta(days=1)
    end = order["target_on"]
    days = [start + timedelta(days=n) for n in range((end - start).days + 1)
            if workdays.get(start + timedelta(days=n), False)]
    used_days = days[:3]
    assignment = add(conn, s.assignment, order_id=order["id"], product_id=product["id"],
                     employee_id=member["employee_id"], assignment_role=member["role"],
                     letter_no=f"DEMO-ST-{key}", start_on=start, end_on=end, estimated_hours=4 * len(used_days))
    assignment = act(conn, s.assignment, assignment, "approve")
    for index, day in enumerate(used_days):
        add(conn, s.workload_plan, assignment_id=assignment["id"], work_day=day, hours=4, notes=DEMO)
        if day <= today:
            activity = add(conn, s.activity, assignment_id=assignment["id"], work_day=day,
                           hours=4 if index == 0 else Decimal("3.5"),
                           description=DEMO + " | Persiapan, inspeksi dan pemeriksaan bukti")
            if scenario != "berjalan" or index < 2:
                act(conn, s.activity, activity, "approve")
    if scenario == "selesai":
        act(conn, s.assignment, assignment, "end")


def seed_finance(conn, order, scenario, key, bill_day, today):
    billing = scenario in {"tagihan", "selesai"}
    total = order["contract_value"]
    forecast_day = bill_day if billing else order["target_on"]
    pad = add(conn, s.pad, order_id=order["id"], reference=f"DEMO-PAD-{key}", potential=total,
              forecast_amount=total, forecast_on=forecast_day, actual_amount=total if billing else None,
              actual_on=bill_day if billing else None, evidence=DEMO)
    for action in (("submit", "review", "approve") if billing else ("submit",)):
        pad = act(conn, s.pad, pad, action)
    forecast = add(conn, s.revenue_forecast, portfolio_id=order["portfolio_id"], order_id=order["id"],
                   pad_id=pad["id"], reference=f"DEMO-FC-{key}", forecast_on=forecast_day, amount=total, evidence=DEMO)
    forecast = act(conn, s.revenue_forecast, forecast, "validate")
    if not billing:
        return
    invoice = add(conn, s.invoice, order_id=order["id"], number=f"DEMO-INV-{key}", kind="pelunasan",
                  amount=total, issued_on=bill_day, due_on=bill_day + timedelta(days=14))
    add(conn, s.allocation, invoice_id=invoice["id"], pad_id=pad["id"], amount=total)
    paid = total if scenario == "selesai" else (total * Decimal("0.4")).quantize(Decimal("0.01"))
    add(conn, s.payment, invoice_id=invoice["id"], reference=f"DEMO-BYR-{key}", amount=paid,
        paid_on=min(bill_day + timedelta(days=1), today), notes=DEMO)
    actual = add(conn, s.revenue_actual, order_id=order["id"], portfolio_id=order["portfolio_id"],
                 reference=f"DEMO-JR-{key}", recognized_on=bill_day, amount=total,
                 cost_amount=(total * Decimal("0.63")).quantize(Decimal("0.01")), evidence=DEMO)
    actual = act(conn, s.revenue_actual, actual, "recognize")
    act(conn, s.revenue_forecast, forecast, "reconcile", actual_id=actual["id"])


def seed_case(conn, service, product_catalog, work_type, customer, people, context, scenario, amount):
    today, workdays, key = context
    age = {"selesai": 49, "tagihan": 24, "berjalan": 6, "baru": 0, "batal": 10}[scenario]
    received = today - timedelta(days=age)
    duration = 22 if service["requires_application"] else 8
    target = received + timedelta(days=duration) if scenario == "selesai" else today + timedelta(days=12)
    team = [] if scenario in {"baru", "batal"} else [
        {"employee_id": employee, "role": role, "reason": DEMO}
        for employee, role in zip(people, ("PIC", "Assessor", "PIC", "Assessor"), strict=False)
    ]
    order = add(conn, s.order, erp_no=f"DEMO-{key}", customer_id=customer["id"],
                service_id=service["id"], portfolio_id=service["portfolio_id"],
                work_type_id=work_type["id"], catalog_product_id=product_catalog["id"],
                complexity="kompleks" if scenario == "tagihan" else "sedang", contract_value=amount,
                title=f"DEMO | {work_type['name']} – {scenario}", notes=DEMO, quotation_no=f"DEMO-SPH-{key}",
                received_on=received, target_on=target, team=team)
    order = update_row(conn, s.order, order, {"source_origin": "demo-evaluasi"})
    conn.execute(s.order_team.update().where(s.order_team.c.order_id == order["id"]).values(assigned_on=received))
    opportunity = add(conn, s.prospect, customer_id=customer["id"], service_id=service["id"], pic_id=order["pic_id"],
                      title=f"DEMO | {work_type['name']} – {scenario}", amount=amount, probability=100, status="menang")
    update_row(conn, s.prospect, opportunity, {"converted_order_id": order["id"]})
    add(conn, s.quotation, prospect_id=opportunity["id"], number=order["quotation_no"], day=received,
        amount=amount, evidence=DEMO)
    if scenario == "batal":
        update_row(conn, s.order, order, {"status": "batal"})
    if scenario in {"baru", "batal"}:
        return order["id"]

    finished_product = scenario in {"tagihan", "selesai"}
    case_product = product_catalog["name"]
    tkdn = service["requires_application"]
    application_id = None
    if tkdn:
        app = add(conn, s.application, order_id=order["id"], number=f"DEMO-SIINAS-{key}",
                  received_on=received, uploaded_on=received + timedelta(days=1), target_on=target,
                  regulator_status="Sertifikat terbit" if finished_product else "Verifikasi dokumen",
                  notes=DEMO)
        application_id = app["id"]
    product = add(conn, s.product, order_id=order["id"], application_id=application_id, name=case_product,
                  catalog_product_id=product_catalog["id"], brand="Demo Industri", model=f"DM-{key}",
                  location=customer["location"], target_on=target, target_tkdn=40 if tkdn else None,
                  actual_tkdn=Decimal("46.8") if tkdn and finished_product else None,
                  status="selesai" if finished_product else "berjalan")
    for index, member in enumerate(team, 1):
        seed_assignment(conn, order, product, member, scenario, f"{key}-{index}", today, workdays)
    active_stage, bill_day = stage_progress(conn, order, scenario, today)
    if finished_product:
        issued = bill_day - timedelta(days=1)
        certificate = add(conn, s.certificate, product_id=product["id"], number=f"DEMO-SERT-{key}",
                          tkdn=product["actual_tkdn"], issued_on=issued,
                          expires_on=today + timedelta(days=18 if scenario == "tagihan" else 250), evidence=DEMO)
        file_sample(conn, s.certificate_file, "certificate_id", certificate["id"],
                    "DEMO-bukti-penerbitan.txt", f"Simulasi penerbitan {certificate['number']} untuk {case_product}.")
    documents = list(ids(conn, s.document, order_id=order["id"]))
    for index, document in enumerate(documents):
        document = update_row(conn, s.document, document, {
            "requested_on": received, "due_on": received + timedelta(days=4), "reviewer_id": team[1]["employee_id"],
        })
        if finished_product or index == 0:
            file_sample(conn, s.revision, "document_id", document["id"], "DEMO-checklist-v1.txt",
                        f"Contoh pemeriksaan {document['name']} untuk {order['erp_no']}.", revision=1)
            document = update_row(conn, s.document, document, {"status": "diterima", "received_on": received + timedelta(days=2)})
            act(conn, s.document, document, "approve" if finished_product else "request-revision")
    if scenario in {"berjalan", "selesai"}:
        issue = add(conn, s.issue, order_id=order["id"], stage_id=active_stage, pic_id=order["pic_id"],
                    title="DEMO | Konfirmasi bukti pelaksanaan", category="Kelengkapan bukti",
                    cause="Perlu foto tambahan dari lokasi inspeksi.", action="Hubungi PIC lokasi dan cek ulang dokumen.",
                    opened_on=received + timedelta(days=1), due_on=received + timedelta(days=4))
        if scenario == "selesai":
            act(conn, s.issue, issue, "close")
    seed_finance(conn, order, scenario, key, bill_day, today)
    return order["id"]


def seed_examples(conn, today):
    workdays = calendar_and_targets(conn, today)
    by_service, by_portfolio = typical_values(conn)
    people = [add(conn, s.employee, name=name, npp=f"DEMO-{index:03}", unit="Bidang Inspeksi Umum",
                  position=role, daily_hours=8, workload_capacity=capacity)["id"]
              for index, (name, role, capacity) in enumerate(PEOPLE, 1)]
    next_workday = min(day for day, is_workday in workdays.items() if is_workday and day > today)
    add(conn, s.availability, employee_id=people[0], day=next_workday, unavailable_hours=4,
        reason="DEMO | tugas koordinasi internal")
    examples = []
    for index, (code, work, product, group, name, location) in enumerate(EXAMPLES):
        service = ids(conn, s.service, code=code).one()
        demo_workflow(conn, service)
        customer = add(conn, s.customer, name=name, location=location, sector=group, notes=DEMO)
        add(conn, s.contact, customer_id=customer["id"], name="Kontak Evaluasi", position="PIC pelanggan",
            email=f"evaluasi-{code.lower()}@contoh.invalid")
        kind = add(conn, s.work_catalog, service_id=service["id"], kind="jenis pekerjaan", name=work)
        catalog = add(conn, s.work_catalog, service_id=service["id"], kind="produk", name=product, group_name=group)
        competence = f"DEMO | {work}"
        add(conn, s.service_requirement, service_id=service["id"], name=competence, certificate_required=True)
        persons = [people[(2 * index + offset) % len(people)] for offset in range(4)]
        for person in persons:
            add(conn, s.competency, employee_id=person, name=competence, category="Sertifikasi evaluasi",
                issuer="Lembaga Evaluasi Fiktif", certificate_no=f"DEMO-KOMP-{code}-{person}",
                issued_on=today - timedelta(days=160), expires_on=today + timedelta(days=270), source_status=DEMO)
        typical = by_service.get(service["id"]) or by_portfolio.get(service["portfolio_id"])
        if typical is None:
            raise ValueError(f"Perlu transaksi IDR yang dapat dijadikan skala nilai demo {code}.")
        base = max(Decimal("250000"), Decimal(str(typical)).quantize(Decimal("1E+5")))
        stages = ("selesai", "tagihan", "berjalan", "baru", "batal") if code == TKDN_SERVICE else ("selesai", "tagihan", "berjalan")
        for number, scenario in enumerate(stages, 1):
            key = f"{code}-{number:02}"
            members = persons if code == TKDN_SERVICE and scenario == "berjalan" else persons[:2]
            amount = (base * (Decimal("0.75") + Decimal("0.15") * number)).quantize(Decimal("1E+4"))
            order_id = seed_case(conn, service, catalog, kind, customer, members, (today, workdays, key), scenario, amount)
            examples.append({"order_id": order_id, "erp_no": f"DEMO-{key}", "service_id": service["id"], "scenario": scenario})
        prospect = add(conn, s.prospect, service_id=service["id"], customer_id=customer["id"], pic_id=persons[0],
                       title=f"DEMO | Penawaran {work}", amount=base, probability=55 + index * 5,
                       follow_up_on=today + timedelta(days=4 + index), status="negosiasi")
        add(conn, s.followup, prospect_id=prospect["id"], day=today, description=DEMO + " | Ulas lingkup dan jadwal dengan pelanggan")
        add(conn, s.quotation, prospect_id=prospect["id"], number=f"DEMO-SPH-{code}", day=today, amount=base, evidence=DEMO)
    duplicate = conn.scalar(select(s.ledger.c.id).where(s.ledger.c.duplicate_candidate.is_(True)).order_by(s.ledger.c.id).limit(1))
    if duplicate and not ids(conn, s.ledger_review, ledger_id=duplicate).first():
        add(conn, s.ledger_review, ledger_id=duplicate, decision="keluarkan",
            reason=DEMO + " | Kandidat duplikat tetap dikecualikan.")
    start, end = today - timedelta(days=60), today + timedelta(days=40)
    scope = Scope(start, end, None, None, None, None, None)
    new_id(conn, s.pad_snapshot, {
        "name": "DEMO | Prognosa BIU", "start_on": start, "end_on": end,
        "snapshot": dict(as_json(pad_projection(conn, scope)), scope=as_json(vars(scope))),
    })
    return examples
