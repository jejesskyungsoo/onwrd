from datetime import timedelta

from sqlalchemy import func, or_, select, update

from . import schema as s
from .biu import TKDN_SERVICE, standard_workflow
from .workdays import count_workdays, workday_deadline
from .common import fail, local_today, new_id, one
from .personnel import competence_rows, evaluate_competence, requirements_for, validate_catalog
from .schema import (
    activity, application, assignment, calendar, certificate, competency, document, document_master,
    employee, issue, order, product, service, service_requirement, stage, workflow, workflow_step,
    workload_plan, work_catalog,
)


def ordered_dates(row, first, last, label):
    if row.get(first) and row.get(last) and row[last] < row[first]:
        fail(f"Urutan tanggal {label} tidak valid.")


def same_order(conn, row, field, table):
    if row.get(field) and one(conn, table, row[field])["order_id"] != row["order_id"]:
        fail("Record terkait harus berasal dari order yang sama.")


def add_workdays(conn, start, amount):
    if amount == 0:
        return start
    days = conn.execute(
        select(calendar.c.day, calendar.c.is_workday).where(
            calendar.c.day > start, calendar.c.archived.is_(False),
        ).order_by(calendar.c.day).limit(740)
    ).all()
    previous = start
    for day, enabled in days:
        if day != previous + timedelta(days=1):
            break
        previous = day
        if enabled:
            amount -= 1
        if amount == 0:
            return day
    return None


def workday_age(conn, start, end, days=None):
    if end <= start:
        return 0
    if days is None:
        days = dict(conn.execute(
            select(calendar.c.day, calendar.c.is_workday).where(
                calendar.c.day > start, calendar.c.day <= end, calendar.c.archived.is_(False),
            ),
        ).all())
    values = [days[day] for day in days if start < day <= end]
    return sum(values) if len(values) == (end - start).days else None


def require_draft_workflow(conn, workflow_id):
    ver = one(conn, workflow, workflow_id, lock=True)
    if ver["status"] != "draf":
        fail("Versi yang telah dipublikasikan bersifat tetap. Salin menjadi draf baru.", 409)
    return ver


def validate_ops(conn, table, r, old):
    if table is order:
        current_service = one(conn, service, r["service_id"], lock=True)
        if r["portfolio_id"] != current_service["portfolio_id"]:
            fail("Layanan harus termasuk dalam portofolio order.")
        if old and (any(r[key] != old[key] for key in ("service_id", "portfolio_id"))
                    or (old["erp_no"] and r.get("erp_no") != old["erp_no"])):
            fail("ERP yang sudah tercatat, layanan, dan portofolio melekat pada histori.", 409)
        if r.get("erp_no") and r["erp_no"].upper().startswith("DRAFT-"):
            fail("Gunakan nomor ERP yang diterbitkan. Nomor draf dibuat otomatis.")
        if r.get("subportfolio_id") and r["subportfolio_id"] != current_service["subportfolio_id"]:
            fail("Subportofolio harus sesuai dengan master jasa.")
        ordered_dates(r, "execution_start_on", "execution_end_on", "rencana pelaksanaan")
        ordered_dates(r, "survey_end_actual_on", "documents_ready_on", "kesiapan SIINas")
        for date_key in ("survey_end_actual_on", "documents_ready_on"):
            if r.get(date_key) and r[date_key] > local_today():
                fail("Tanggal aktual atau kesiapan dokumen belum tercapai.")
        if current_service["code"] != TKDN_SERVICE and any(
            r.get(key) for key in ("survey_end_planned_on", "survey_end_actual_on", "documents_ready_on")
        ):
            fail("Tanggal survei akhir dan kesiapan SIINas tersedia pada layanan TKDN.")
        if not old or any(r.get(key) != old[key] for key in ("work_type_id", "catalog_product_id")):
            validate_catalog(conn, r["service_id"], r.get("work_type_id"), r.get("catalog_product_id"))
        ordered_dates(r, "received_on", "target_on", "order")
        if r["status"] == "selesai":
            if not old:
                fail("Buat order sebelum menandainya selesai.")
            pending = conn.scalar(select(func.count()).select_from(stage).where(
                stage.c.order_id == old["id"], stage.c.status.not_in(("selesai", "dilewati")),
                or_(stage.c.optional.is_(False), stage.c.status == "berjalan"),
            ))
            if pending:
                fail("Selesaikan semua tahap workflow terlebih dahulu.", 409)
    elif table is service and r.get("subportfolio_id"):
        if one(conn, s.subportfolio, r["subportfolio_id"])["portfolio_id"] != r["portfolio_id"]:
            fail("Subportofolio harus berasal dari portofolio yang sama.")
    elif table is application:
        parent = one(conn, order, r["order_id"])
        if not one(conn, service, parent["service_id"])["requires_application"]:
            fail("Layanan order belum dikonfigurasi untuk SIINas.")
        ordered_dates(r, "received_on", "uploaded_on", "SIINas")
        ordered_dates(r, "received_on", "target_on", "target SIINas")
    elif table is work_catalog:
        if old and any(r[key] != old[key] for key in ("kind", "service_id")):
            fail("Jenis katalog dan layanan melekat pada histori. Buat entri lain untuk klasifikasi baru.")
        if r.get("group_name") and r["kind"] != "produk":
            fail("Kelompok hanya digunakan pada katalog produk.")
    elif table is service_requirement:
        if not old or any(r.get(key) != old[key] for key in ("service_id", "work_type_id", "catalog_product_id")):
            validate_catalog(conn, r["service_id"], r.get("work_type_id"), r.get("catalog_product_id"))
    elif table is product:
        parent = one(conn, order, r["order_id"], lock=True)
        if not old or any(r.get(key) != old[key] for key in ("order_id", "catalog_product_id")):
            validate_catalog(conn, parent["service_id"], None, r.get("catalog_product_id"))
        same_order(conn, r, "application_id", application)
        match = select(product.c.id).where(
            product.c.archived.is_(False), product.c.order_id == r["order_id"],
            func.lower(product.c.name) == r["name"].lower(),
            func.lower(func.coalesce(product.c.brand, "")) == (r.get("brand") or "").lower(),
            func.lower(func.coalesce(product.c.model, "")) == (r.get("model") or "").lower(),
            func.lower(func.coalesce(product.c.location, "")) == (r.get("location") or "").lower(),
        )
        if old:
            match = match.where(product.c.id != old["id"])
            if (old["order_id"], old["application_id"]) != (r["order_id"], r.get("application_id")) and conn.scalar(
                select(func.count()).select_from(document).where(document.c.product_id == old["id"])
            ):
                fail("Lingkup produk sudah digunakan oleh checklist.", 409)
        if conn.scalar(match) is not None:
            fail("Produk dengan lingkup yang sama sudah terdaftar pada order ini.", 409)
    elif table is stage:
        if old["status"] in {"selesai", "dilewati"}:
            fail("Buka kembali tahap sebelum mengubah data.", 409)
        ordered_dates(r, "started_on", "completed_on", "tahap")
    elif table is document:
        same_order(conn, r, "product_id", product)
        same_order(conn, r, "stage_id", stage)
        ordered_dates(r, "requested_on", "received_on", "penerimaan dokumen")
        ordered_dates(r, "requested_on", "due_on", "deadline dokumen")
        if old and old["template_id"] and any(r[k] != old[k] for k in ("order_id", "product_id", "name", "required")):
            fail("Lingkup dan jenis checklist berasal dari versi workflow.", 409)
        if old and old["status"] == "disetujui":
            fail("Unggah versi baru untuk merevisi dokumen yang telah disetujui.", 409)
    elif table is issue:
        same_order(conn, r, "stage_id", stage)
        ordered_dates(r, "opened_on", "due_on", "kendala")
    elif table in (certificate, competency):
        ordered_dates(r, "issued_on", "expires_on", "masa berlaku")
        if table is certificate:
            product_order = one(conn, product, r["product_id"])["order_id"] if r.get("product_id") else None
            if not (r.get("order_id") or product_order):
                fail("Pilih order atau produk hasil pekerjaan.")
            if r.get("order_id") and product_order and r["order_id"] != product_order:
                fail("Produk hasil harus berasal dari order yang sama.")
            parent = one(conn, order, r.get("order_id") or product_order)
            if r.get("result_type") == "sertifikat" and not product_order and one(conn, service, parent["service_id"])["code"] == TKDN_SERVICE:
                fail("Pilih produk untuk sertifikat TKDN.")
            if (r.get("validity") == "berlaku_sampai") != bool(r.get("expires_on")):
                fail("Tanggal berlaku sampai wajib diisi hanya untuk masa berlaku bertanggal.")
    elif table is workflow:
        if old:
            require_draft_workflow(conn, old["id"])
            if r["service_id"] != old["service_id"]:
                fail("Layanan pada versi workflow bersifat tetap.")
        if r["revision"] < 1:
            fail("Nomor versi minimal 1.")
    elif table in (workflow_step, document_master):
        require_draft_workflow(conn, r["workflow_id"])
        if old and old["workflow_id"] != r["workflow_id"]:
            fail("Tahap atau template harus tetap pada versi workflow asal.")
        if table is workflow_step:
            if r["sequence"] < 1 or (r.get("sla_days") is not None and not 0 <= r["sla_days"] <= 365):
                fail("Gunakan urutan positif dan SLA 0–365 hari kerja.")
            if r["sla_verified"] and r.get("sla_days") is None:
                fail("Isi jumlah hari kerja sebelum menandai SLA terverifikasi.")
            if r.get("predecessor_id"):
                prev = one(conn, workflow_step, r["predecessor_id"])
                if prev["workflow_id"] != r["workflow_id"] or prev["sequence"] >= r["sequence"]:
                    fail("Pendahulu harus berada sebelumnya pada versi workflow yang sama.")
    elif table is assignment:
        ordered_dates(r, "start_on", "end_on", "penugasan")
        same_order(conn, r, "product_id", product)
        if old and old["status"] != "draf":
            fail("Penugasan yang sudah disetujui bersifat tetap. Akhiri penugasan untuk menggantinya.", 409)
    elif table in (workload_plan, activity):
        linked = one(conn, assignment, r["assignment_id"])
        if linked["status"] not in {"disetujui", "berakhir"}:
            fail("Penugasan harus disetujui sebelum mengisi jam kerja.", 409)
        if not linked["start_on"] <= r["work_day"] <= linked["end_on"]:
            fail("Tanggal kerja di luar periode penugasan.")
        if table is activity and old and old["status"] == "disetujui":
            fail("Aktivitas yang disetujui bersifat tetap. Gunakan aksi Kembalikan.", 409)


def generate_documents(conn, order_id, workflow_id, scope, product_id=None):
    if not workflow_id:
        return
    templates = conn.execute(select(document_master).where(
        document_master.c.workflow_id == workflow_id, document_master.c.scope == scope,
        document_master.c.archived.is_(False),
    )).mappings()
    rows = [{
        "order_id": order_id, "product_id": product_id, "template_id": t["id"],
        "name": t["name"], "required": t["required"],
    } for t in templates]
    if rows:
        conn.execute(document.insert(), rows)


def order_setup(conn, values):
    service_row = one(conn, service, values["service_id"])
    company_address = values.get("company_address") or one(conn, s.customer, values["customer_id"])["location"]
    return dict(values, workflow_id=standard_workflow(conn, values["service_id"]),
                subportfolio_id=service_row["subportfolio_id"], company_address=company_address,
                erp_registered_on=(values.get("received_on") or local_today()) if values.get("erp_no") else None)


def register_open_step(conn, row, day):
    conn.execute(stage.update().where(
        stage.c.order_id == row["id"],
        stage.c.step_id.in_(select(workflow_step.c.id).where(workflow_step.c.milestone == "open_order")),
        stage.c.status == "menunggu",
    ).values(status="selesai", completed_on=day, evidence="ERP tercatat", version=stage.c.version + 1))


def tkdn_schedule(conn, row):
    if one(conn, service, row["service_id"])["code"] != TKDN_SERVICE:
        return None
    survey = row["survey_end_actual_on"] or row["survey_end_planned_on"]
    return {
        "survey_end_planned_on": row["survey_end_planned_on"],
        "survey_end_actual_on": row["survey_end_actual_on"],
        "draft_target_on": workday_deadline(conn, survey),
        "draft_target_basis": "Aktual survei" if row["survey_end_actual_on"] else "Rencana survei" if survey else None,
        "documents_ready_on": row["documents_ready_on"],
        "upload_target_on": workday_deadline(conn, row["documents_ready_on"]),
    }


def generate_stages(conn, row_id, values):
    if not values["workflow_id"]:
        return
    already = set(conn.scalars(select(stage.c.step_id).where(stage.c.order_id == row_id)).all())
    rows = conn.execute(select(workflow_step).where(
        workflow_step.c.workflow_id == values["workflow_id"], workflow_step.c.archived.is_(False),
    ).order_by(workflow_step.c.sequence)).mappings()
    stages = [{
        "order_id": row_id, "step_id": r["id"], "name": r["name"],
        "sequence": r["sequence"], "pic_id": values.get("pic_id"), "optional": r["optional"],
        "status": "selesai" if r["milestone"] == "open_order" and values.get("erp_no") else "menunggu",
        "completed_on": (values.get("erp_registered_on") or values.get("received_on"))
        if r["milestone"] == "open_order" and values.get("erp_no") else None,
        "evidence": "Nomor order tercatat" if r["milestone"] == "open_order" and values.get("erp_no") else None,
    } for r in rows if r["id"] not in already]
    if stages:
        conn.execute(stage.insert(), stages)
    if not already:
        generate_documents(conn, row_id, values["workflow_id"], "order")


def publish(conn, row):
    one(conn, service, row["service_id"], lock=True)
    row = require_draft_workflow(conn, row["id"])
    steps = conn.execute(select(workflow_step).where(
        workflow_step.c.workflow_id == row["id"], workflow_step.c.archived.is_(False),
    )).mappings().all()
    if not steps:
        fail("Isi setidaknya satu tahap sebelum mempublikasikan workflow.")
    sequences = {step["id"]: step["sequence"] for step in steps}
    for step in steps:
        before = step["predecessor_id"]
        if before and sequences.get(before, float("inf")) >= step["sequence"]:
            fail("Periksa urutan dan pendahulu pada seluruh tahap.")
    conn.execute(update(workflow).where(
        workflow.c.service_id == row["service_id"], workflow.c.status == "aktif",
    ).values(status="digantikan", version=workflow.c.version + 1))
    return {"status": "aktif"}


def clone_workflow(conn, row):
    one(conn, service, row["service_id"], lock=True)
    revision = conn.scalar(select(func.max(workflow.c.revision)).where(
        workflow.c.service_id == row["service_id"],
    )) + 1
    target = new_id(conn, workflow, {
        "service_id": row["service_id"], "revision": revision, "name": row["name"], "source_notes": row["source_notes"],
    })
    step_ids = {}
    for step in conn.execute(select(workflow_step).where(
        workflow_step.c.workflow_id == row["id"], workflow_step.c.archived.is_(False),
    ).order_by(workflow_step.c.sequence)).mappings().all():
        step_ids[step["id"]] = new_id(conn, workflow_step, {
            "workflow_id": target, "sequence": step["sequence"], "name": step["name"],
            "predecessor_id": step_ids.get(step["predecessor_id"]), "sla_days": step["sla_days"],
            "sla_verified": step["sla_verified"], "annotation": step["annotation"],
            "optional": step["optional"], "milestone": step["milestone"],
        })
    for t in conn.execute(select(document_master).where(
        document_master.c.workflow_id == row["id"], document_master.c.archived.is_(False),
    )).mappings().all():
        new_id(conn, document_master, {
            "workflow_id": target, "name": t["name"], "scope": t["scope"], "required": t["required"],
        })
    return target


def stage_action(conn, row, action):
    parent = one(conn, order, row["order_id"], lock=True)
    step = one(conn, workflow_step, row["step_id"], include_archived=True)
    today = local_today()
    if step["milestone"] == "open_order":
        fail("Tahap Open ERP mengikuti nomor ERP pada order.", 409)
    if action == "reopen":
        if row["status"] not in {"selesai", "dilewati"}:
            fail("Hanya tahap selesai atau dilewati yang dapat dibuka kembali.", 409)
        started_next = conn.scalar(select(func.count()).select_from(stage.join(workflow_step)).where(
            stage.c.order_id == row["order_id"], workflow_step.c.predecessor_id == step["id"],
            stage.c.status != "menunggu",
        ))
        if started_next:
            fail("Buka kembali tahap penerus yang sudah dimulai terlebih dahulu.", 409)
        if parent["status"] == "selesai":
            conn.execute(order.update().where(order.c.id == parent["id"]).values(
                status="berjalan", version=order.c.version + 1,
            ))
        if step["milestone"] == "draft_report":
            conn.execute(order.update().where(order.c.id == parent["id"]).values(
                report_ready_on=None, updated_at=s.utcnow(), version=order.c.version + 1,
            ))
        return {"status": "menunggu" if row["status"] == "dilewati" else "berjalan",
                "completed_on": None}
    if parent["status"] in {"batal", "selesai"}:
        fail("Order tidak terbuka untuk perubahan tahap.", 409)
    pred = step["predecessor_id"]
    while pred:
        previous = conn.execute(select(
            stage.c.status, workflow_step.c.optional, workflow_step.c.predecessor_id, workflow_step.c.milestone,
        ).select_from(stage.join(workflow_step)).where(
            stage.c.order_id == row["order_id"], stage.c.step_id == pred,
        )).one_or_none()
        if previous and previous.status in {"selesai", "dilewati"}:
            break
        if previous and previous.milestone == "open_order" and not parent["erp_no"]:
            break
        if not previous or not previous.optional or previous.status != "menunggu":
            fail("Tahap pendahulu belum selesai.", 409)
        pred = previous.predecessor_id
    if action == "skip" and step["optional"] and row["status"] in {"menunggu", "berjalan"}:
        return {"status": "dilewati", "completed_on": None}
    if action == "start" and row["status"] == "menunggu":
        started = row["started_on"] or today
        target = row["target_on"]
        if target is None and step["sla_verified"] and step["sla_days"] is not None:
            target = add_workdays(conn, started, step["sla_days"])
        if parent["status"] == "baru" and step["milestone"] in ("pelaksanaan", "draft_report", "final_result"):
            conn.execute(order.update().where(order.c.id == parent["id"]).values(
                status="berjalan", version=order.c.version + 1,
            ))
        return {"status": "berjalan", "started_on": started, "target_on": target}
    if action == "complete" and row["status"] == "berjalan":
        completed = row["completed_on"] or today
        if row["started_on"] and completed < row["started_on"]:
            fail("Tanggal selesai mendahului tanggal mulai.")
        if step["milestone"] == "draft_report":
            conn.execute(order.update().where(order.c.id == parent["id"]).values(
                report_ready_on=completed, updated_at=s.utcnow(), version=order.c.version + 1,
            ))
        if step["milestone"] == "siap_unggah" and not parent["documents_ready_on"]:
            conn.execute(order.update().where(order.c.id == parent["id"]).values(
                documents_ready_on=completed, updated_at=s.utcnow(), version=order.c.version + 1,
            ))
        if step["milestone"] == "final_result" and not has_issued_result(conn, parent):
            fail("Catat nomor dan tanggal hasil pekerjaan sebelum menandai tahap terbit.", 409)
        if step["milestone"] == "close_order":
            if not parent["erp_no"]:
                fail("Catat ERP sebelum menutup pekerjaan.", 409)
            remaining = conn.scalar(select(func.count()).select_from(stage).where(
                stage.c.order_id == parent["id"], stage.c.id != row["id"],
                stage.c.status.not_in(("selesai", "dilewati")),
                or_(stage.c.optional.is_(False), stage.c.status == "berjalan"),
            ))
            if remaining:
                fail("Selesaikan tahap wajib sebelum menutup order.", 409)
            conn.execute(order.update().where(order.c.id == parent["id"]).values(
                status="selesai", version=order.c.version + 1,
            ))
        return {"status": "selesai", "completed_on": completed}
    fail("Aksi tidak dapat diterapkan pada status tahap saat ini.", 409)


def has_issued_result(conn, parent):
    result = certificate.c
    order_id = parent["id"]
    tkdn = one(conn, service, parent["service_id"])["code"] == TKDN_SERVICE
    return conn.scalar(select(result.id).where(
        result.archived.is_(False), result.issued_on <= local_today(),
        *([result.result_type == "sertifikat"] if tkdn else []),
        or_(result.order_id == order_id, result.product_id.in_(select(product.c.id).where(
            product.c.order_id == order_id, product.c.archived.is_(False),
        ))),
    ).limit(1)) is not None


def assignment_check(conn, row, lock=False):
    person = one(conn, employee, row["employee_id"], lock=lock)
    linked = one(conn, order, row["order_id"])
    product_id = linked["catalog_product_id"]
    if row["product_id"]:
        scope_product = one(conn, product, row["product_id"], include_archived=True)
        product_id = scope_product["catalog_product_id"] or product_id
    requirements = requirements_for(conn, linked["service_id"], linked["work_type_id"], product_id, row["assignment_role"])
    skill = evaluate_competence(requirements, competence_rows(conn, [person["id"]]).get(person["id"], []),
                                row["start_on"], row["end_on"])
    missing = skill["missing"]
    overlap = conn.execute(select(assignment.c.id, assignment.c.letter_no, assignment.c.start_on, assignment.c.end_on).where(
        assignment.c.employee_id == person["id"], assignment.c.id != row["id"], assignment.c.archived.is_(False),
        assignment.c.status == "disetujui", assignment.c.start_on <= row["end_on"],
        assignment.c.end_on >= row["start_on"],
    ).limit(100)).mappings().all()
    start, end = row["start_on"], row["end_on"]
    days = count_workdays(conn, start, end)
    capacity = days * 8 if days is not None else None
    existing_plans = conn.scalar(select(func.sum(workload_plan.c.hours)).select_from(
        workload_plan.join(assignment)
    ).where(
        assignment.c.employee_id == person["id"], assignment.c.archived.is_(False),
        assignment.c.status.in_(("disetujui", "berakhir")), assignment.c.id != row["id"],
        workload_plan.c.work_day.between(start, end), workload_plan.c.archived.is_(False),
    ))
    remaining = capacity - (existing_plans or 0) if capacity is not None else None
    return {
        "missing": missing, "conflicts": [dict(r) for r in overlap], "daily_hours": 8,
        "remaining": remaining, "over_capacity": remaining is not None and row["estimated_hours"] is not None
        and row["estimated_hours"] > remaining,
    }
