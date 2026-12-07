from datetime import timedelta

import re

from sqlalchemy import func, or_, select, update

from . import schema as s
from .biu import TKDN_SERVICE, standard_workflow
from .workdays import count_workdays, workday_deadline
from .common import fail, local_today, new_id, one
from .personnel import assignment_requirements, competence_rows, evaluate_competence, validate_catalog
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


SIINAS_SERVICE_CODES = (TKDN_SERVICE, "TKDN")


def siinas_service_ids():
    return select(service.c.id).where(service.c.code.in_(SIINAS_SERVICE_CODES), service.c.requires_application.is_(True))


def order_uses_siinas(conn, row):
    return conn.scalar(siinas_service_ids().where(service.c.id == row["service_id"])) is not None


def validate_ops(conn, table, r, old):
    if table is s.portfolio:
        if old and old["code"] != r["code"]:
            fail("Kode portofolio yang sudah tercatat bersifat tetap.", 409)
        if not re.fullmatch(r"[A-Z0-9][A-Z0-9_-]{0,11}", r["code"]):
            fail("Gunakan 1–12 karakter huruf kapital, angka, tanda hubung, atau garis bawah untuk kode portofolio.")
    elif table is s.customer_site:
        lat, lon = r.get("latitude"), r.get("longitude")
        if (lat is None) != (lon is None) or (lat is not None and not (-90 <= lat <= 90 and -180 <= lon <= 180)):
            fail("Masukkan pasangan lintang dan bujur yang valid.")
        if r["geo_status"] == "tervalidasi" and (lat is None or not r.get("source_ref")):
            fail("Koordinat tervalidasi memerlukan lintang, bujur, dan referensi.")
        if old and old["customer_id"] != r["customer_id"]:
            fail("Pelanggan pada site yang sudah tercatat bersifat tetap.", 409)
    elif table is s.role_policy:
        if r["resource_name"] not in s.RESOURCES:
            fail("Nama resource tidak ditemukan pada katalog API.")
    elif table is s.intelligence_setting:
        if not 0 <= r["value"] <= 1000:
            fail("Gunakan nilai ambang 0–1.000.")
    elif table is s.action_item:
        if r["status"] == "selesai" and not r.get("resolution"):
            fail("Catat penyelesaian sebelum menutup tindakan.")
    elif table is s.project_cost:
        if r["status"] == "divalidasi" and not r.get("source_ref"):
            fail("Biaya tervalidasi memerlukan referensi transaksi.")
        if old and old["status"] == "divalidasi":
            fail("Koreksi biaya tervalidasi dicatat sebagai transaksi penyesuaian.", 409)
    elif table is s.project_cost_review:
        if r["month"].day != 1:
            fail("Gunakan tanggal pertama bulan biaya.")
        if (r["direct_complete"] or r["operating_complete"]) and not r.get("source_ref"):
            fail("Sertakan bukti kelengkapan biaya.")
    elif table is s.backlog_recognition:
        ordered_dates(r, "from_on", "to_on", "pengakuan backlog")
        if not 0 < r["portion"] <= 100:
            fail("Bagian backlog harus lebih dari 0 sampai 100 persen.")
        if not one(conn, order, r["order_id"])["erp_no"]:
            fail("Asumsi backlog memerlukan order ERP.")
        if r["status"] == "divalidasi" and not r.get("source_ref"):
            fail("Sertakan acuan Finance untuk asumsi tervalidasi.")
    elif table is s.forecast_scenario:
        if not 0 <= r["backlog_factor"] <= 1 or not 0 <= r["pipeline_factor"] <= 2:
            fail("Gunakan faktor backlog 0–1 dan faktor pipeline 0–2.")
    elif table is s.service_eligibility:
        weights = [r[key] for key in s.SCORE_WEIGHTS]
        if any(value < 0 for value in weights) or sum(weights) != 100:
            fail("Total bobot eligibility harus 100 dengan nilai nonnegatif.")
        if r["decision"] == "layak" and not r.get("authorization_ref"):
            fail("Referensi kewenangan diperlukan untuk menandai jasa layak.")
    elif table is s.customer_service_review:
        customer = one(conn, s.customer, r["customer_id"])
        rule = one(conn, s.service_eligibility, r["rule_id"])
        if r.get("estimated_value") is not None and r["estimated_value"] < 0:
            fail("Nilai peluang harus nonnegatif.")
        if r["status"] in {"layak_potensial", "terkualifikasi"} and (
            customer["sector_id"] != rule["sector_id"] or rule["decision"] != "layak"
            or not rule["authorization_ref"] or not r["conflict_cleared"] or not r.get("evidence")
        ):
            fail("Kelayakan memerlukan sektor cocok, bukti kewenangan, review konflik, dan referensi.")
        if r["status"] == "terkualifikasi" and not (r["need_confirmed"] and r["resources_confirmed"]):
            fail("Konfirmasi kebutuhan dan kesiapan sumber daya sebelum kualifikasi.")
    elif table is s.expiry_rule:
        if not 0 <= r["days"] <= 730:
            fail("Ambang expiry harus berada pada rentang 0–730 hari.")
    elif table is s.customer_identity_review:
        if r["customer_id"] >= r["candidate_id"]:
            fail("Pilih dua ID pelanggan berbeda dan urutkan ID terkecil terlebih dahulu.")
    elif table is s.prospect:
        ordered_dates(r, "execution_from", "execution_to", "pelaksanaan peluang")
        ordered_dates(r, "recognition_from", "recognition_to", "pengakuan pendapatan peluang")
        if r.get("site_id") and one(conn, s.customer_site, r["site_id"])["customer_id"] != r["customer_id"]:
            fail("Site peluang harus berasal dari pelanggan yang dipilih.")
        if r.get("source_kind") == "renewal":
            if not r.get("certificate_id") or not 1 <= (r.get("renewal_cycle") or 0) <= 100:
                fail("Peluang renewal memerlukan sertifikat dan nomor siklus yang valid.")
            cert = one(conn, certificate, r["certificate_id"])
            cert_order = one(conn, order, cert["order_id"] or one(conn, product, cert["product_id"])["order_id"])
            if (cert["result_type"] != "sertifikat" or not cert["expires_on"] or
                    cert_order["customer_id"] != r["customer_id"] or cert_order["service_id"] != r["service_id"]):
                fail("Sertifikat renewal harus memiliki masa berlaku untuk pelanggan dan jasa yang sesuai.")
        elif r.get("certificate_id") or r.get("renewal_cycle"):
            fail("Sertifikat dan siklus hanya digunakan untuk peluang renewal.")
        if r.get("renewed_certificate_id"):
            newer = one(conn, certificate, r["renewed_certificate_id"])
            new_id = newer["order_id"] or one(conn, product, newer["product_id"])["order_id"]
            if (not r.get("certificate_id") or r.get("converted_order_id") != new_id
                    or newer["previous_id"] != r["certificate_id"] or not one(conn, order, new_id)["erp_no"]):
                fail("Sertifikat pengganti harus terbit dari order ERP hasil konversi dan terhubung dengan sertifikat lama.")
    elif table is s.training:
        ordered_dates(r, "start_on", "end_on", "pelatihan")
        if r["status"] == "selesai" and (not r.get("end_on") or r["end_on"] > local_today()):
            fail("Pelatihan selesai memerlukan tanggal selesai aktual.")
    elif table is s.workload_estimate:
        ordered_dates(r, "start_on", "end_on", "estimasi aktivitas")
        if r["person_hours"] <= 0 or (r.get("elapsed_days") is not None and r["elapsed_days"] < 0):
            fail("Kebutuhan jam harus positif dan durasi kalender tidak boleh negatif.")
        if not (r.get("assumption") or r.get("source_ref")):
            fail("Catat dasar estimasi atau referensi histori.")
        if old:
            allocation = s.workload_allocation.c
            used, first, last = conn.execute(select(
                func.sum(allocation.hours), func.min(allocation.work_day), func.max(allocation.work_day),
            ).where(allocation.estimate_id == old["id"], allocation.archived.is_(False))).one()
            if used and (r["person_hours"] < used or r["start_on"] > first or r["end_on"] < last or r["order_id"] != old["order_id"]):
                fail("Sesuaikan alokasi personel sebelum mengubah lingkup estimasi.", 409)
    elif table is s.workload_allocation:
        if old and r["estimate_id"] != old["estimate_id"]:
            fail("Estimasi pada alokasi tersimpan bersifat tetap.", 409)
        estimate = one(conn, s.workload_estimate, r["estimate_id"], lock=True)
        st = one(conn, assignment, r["assignment_id"])
        if st["order_id"] != estimate["order_id"]:
            fail("Penugasan dan estimasi harus berasal dari order yang sama.")
        if st["end_on"] is None:
            fail("Lengkapi tanggal berakhir penugasan sebelum mengisi alokasi.", 409)
        if not max(st["start_on"], estimate["start_on"]) <= r["work_day"] <= min(st["end_on"], estimate["end_on"]):
            fail("Hari alokasi harus berada pada periode estimasi dan ST.")
        a = s.workload_allocation.c
        terms = [a.estimate_id == estimate["id"], a.archived.is_(False)]
        if old:
            terms.append(a.id != old["id"])
        used = conn.scalar(select(func.sum(a.hours)).where(*terms)) or 0
        if used + r["hours"] > estimate["person_hours"]:
            fail("Jam alokasi melebihi kebutuhan aktivitas.", 409)
    elif table is order:
        if r.get("site_id"):
            site = one(conn, s.customer_site, r["site_id"])
            if site["customer_id"] != r["customer_id"] or (site["unit_id"] and r.get("unit_id") and site["unit_id"] != r["unit_id"]):
                fail("Site harus berasal dari pelanggan dan unit order yang sesuai.")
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
    elif table is service:
        if r.get("subportfolio_id") and one(conn, s.subportfolio, r["subportfolio_id"])["portfolio_id"] != r["portfolio_id"]:
            fail("Subportofolio harus berasal dari portofolio yang sama.")
        if r.get("requires_application") and r["code"] not in SIINAS_SERVICE_CODES and (
            not old or old["requires_application"] != r["requires_application"] or old["code"] != r["code"]
        ):
            fail("SIINas hanya dapat diaktifkan untuk layanan TKDN.")
    elif table is application:
        parent = one(conn, order, r["order_id"])
        if (not old or old["order_id"] != r["order_id"]) and not order_uses_siinas(conn, parent):
            fail("Pilih order TKDN yang dikonfigurasi untuk SIINas.")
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
        if r.get("application_id") and (not old or old["application_id"] != r["application_id"]
                                       or old["order_id"] != r["order_id"]) and not order_uses_siinas(conn, parent):
            fail("Permohonan SIINas hanya dapat ditautkan pada produk order TKDN.")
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
            ordered_dates(r, "issued_on", "revoked_on", "pencabutan sertifikat")
            if r.get("revoked_on") and (not r.get("revocation_reason") or r["revoked_on"] > local_today()):
                fail("Catat bukti pencabutan dan tanggal aktualnya.")
            if r.get("previous_id"):
                previous = one(conn, certificate, r["previous_id"])
                prev_order_id = previous["order_id"] or one(conn, product, previous["product_id"])["order_id"]
                if previous["issued_on"] >= r["issued_on"] or one(conn, order, prev_order_id)["customer_id"] != parent["customer_id"]:
                    fail("Sertifikat sebelumnya harus lebih lama dan berasal dari pelanggan yang sama.")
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
    elif table is s.task_letter:
        parent = one(conn, order, r["order_id"])
        if one(conn, service, parent["service_id"])["code"] not in SIINAS_SERVICE_CODES:
            fail("Surat Tugas Opening Meeting dan Verifikasi Lapangan tersedia untuk pekerjaan TKDN.")
        if old and (old["order_id"], old["phase"]) != (r["order_id"], r["phase"]):
            fail("Order dan kegiatan tetap mengikuti Surat Tugas asal.", 409)
        ordered_dates(r, "start_on", "end_on", "Surat Tugas")
    elif table is assignment:
        if old and any(r[key] != old[key] for key in ("order_id", "employee_id", "assignment_role")) and conn.scalar(
            select(s.task_letter_verifier.c.assignment_id)
            .where(s.task_letter_verifier.c.assignment_id == old["id"]).limit(1)
        ) is not None:
            fail("Lepaskan penugasan dari Surat Tugas TKDN sebelum mengubah order, personel, atau peran.", 409)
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
    linked = one(conn, order, row["order_id"], lock=lock)
    person = one(conn, employee, row["employee_id"], lock=lock)
    if row["end_on"] is None:
        return {"period_complete": False, "missing": [], "conflicts": [], "daily_hours": 8,
                "remaining": None, "over_capacity": False}
    assigned_product = None
    if row["product_id"]:
        scope_product = one(conn, product, row["product_id"], include_archived=True)
        assigned_product = (scope_product["catalog_product_id"], scope_product["name"])
    requirements = assignment_requirements(conn, linked["id"], linked["service_id"], linked["work_type_id"],
                                            linked["catalog_product_id"], row["assignment_role"],
                                            assigned_product=assigned_product)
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
        "period_complete": True, "missing": missing, "conflicts": [dict(r) for r in overlap], "daily_hours": 8,
        "remaining": remaining, "over_capacity": remaining is not None and row["estimated_hours"] is not None
        and row["estimated_hours"] > remaining,
    }
