from dataclasses import asdict
from datetime import date

from fastapi import APIRouter, Body, Depends, Query, Request
from sqlalchemy import String, cast, delete, exists, func, or_, select, update

from . import schema as s
from .access import actor as current_actor, restriction, visible
from .auth import current_user, password_hash, username_value
from .common import allowed, as_json, fail, local_today, log, new_id, one, parse_field, required_text, serialize, can_access, policy_allows
from .config import settings
from .db import connection, transaction
from .import_catalog import IMPORT_KEYS, UPDATE_ONLY, import_fields
from .finance import validate_finance
from .operations import generate_documents, generate_stages, order_setup, register_open_step, require_draft_workflow, order_uses_siinas, siinas_service_ids, validate_ops
from .personnel import (
    OPEN, is_order_pic, order_requirements, order_team_change, order_team_rows, parse_order_requirements,
    save_order_requirements, save_order_team, validate_policy,
)

router = APIRouter(prefix="/records", tags=["records"])
from .biu import (
    EVIDENCE_KINDS, biu_portfolio_ids, biu_roster_scope, current_fte_scope, evidence_for_biu, latest_staff_fte,
    order_number, order_period, progress_state, result_order_id,
)

NON_NEGATIVE = {
    "daily_hours", "contract_value", "estimated_hours", "unavailable_hours", "hours",
    "target_tkdn", "actual_tkdn", "tkdn", "probability", "monthly_hours",
}

def resource_for(name, user, write=False):
    r = s.RESOURCES.get(name)
    if not r:
        fail("Modul tidak ditemukan.", 404)
    allowed(r, user, write)
    return r


def public_fields(r):
    return [asdict(field) for field in r.fields if field.visible]


@router.get("/meta")
def meta(user=Depends(current_user), conn=Depends(connection)):
    return {
        "demo": settings().demo, "export_limit": s.RECORD_EXPORT_LIMIT,
        "biu_workbook": can_access(s.RESOURCES["fte_observations"], user) and bool(conn.scalar(select(latest_staff_fte()))),
        "resources": {
            k: {
                "title": r.title, "label": r.label, "fields": public_fields(r), "period": r.period,
                "archivable": r.archive and can_access(r, user, True) and k != "workload_reference",
                "writable": can_access(r, user, True),
                "importable": k in IMPORT_KEYS and can_access(r, user, True),
                "import_key": IMPORT_KEYS.get(k, ()),
                "import_fields": [asdict(field) for field in import_fields(r)] if k in UPDATE_ONLY else None,
                "import_update_only": k in UPDATE_ONLY,
                "creatable": can_access(r, user, True) and k not in {"project_stages", "workload_reference", "workload_policy", "action_items", "intelligence_settings"},
            }
            for k, r in s.RESOURCES.items() if can_access(r, user)
        },
    }


def prepare(r, data, old=None):
    table = r.table
    visible_fields = {f.name: f for f in r.fields if f.editable}
    extras = set(data) - set(visible_fields) - ({"password"} if table is s.users else set())
    if extras:
        fail("Kolom di luar definisi atau bersifat tetap: " + ", ".join(sorted(extras)))
    draft = {} if old is None else dict(old)
    changes = {}
    for field in r.fields:
        if field.name in data and field.editable:
            changes[field.name] = parse_field(field, data[field.name])
        elif old is None and field.editable:
            if field.required and field.default is None:
                fail(f"{field.label} wajib diisi.")
            if field.default is not None:
                changes[field.name] = field.default
    if table is s.certificate and "expires_on" in changes and "validity" not in data:
        changes["validity"] = "berlaku_sampai" if changes["expires_on"] else "belum_diketahui"
    if table is s.users:
        if "username" in changes:
            changes["username"] = username_value(changes["username"])
        if "password" in data:
            changes["password_hash"] = password_hash(data["password"])
        elif old is None:
            fail("Kata sandi wajib diisi.")
    if table is s.portfolio and "code" in changes:
        changes["code"] = changes["code"].upper()
    draft.update(changes)
    return draft, changes


def validate(conn, r, data, changes, old):
    table = r.table
    for field in r.fields:
        if field.ref and (target := changes.get(field.name)):
            one(conn, s.RESOURCES[field.ref].table, target)
        if (value := changes.get(field.name)) is None:
            continue
        if field.name in NON_NEGATIVE and value < 0:
            fail(f"{field.label} tidak boleh negatif.")
        if field.name in {"target_tkdn", "actual_tkdn", "tkdn", "probability"} and value > 100:
            fail(f"{field.label} maksimal 100.")
        if field.name in {"hours", "monthly_hours", "daily_hours", "workload_capacity"} and value <= 0:
            fail(f"{field.label} harus lebih besar dari nol.")
    if table in (s.invoice, s.payment, s.allocation) and data["amount"] <= 0:
        fail("Nilai harus lebih besar dari nol.")
    if table is s.annual_target and (not 2000 <= data["year"] <= 2100 or data["amount"] < 0):
        fail("Gunakan tahun 2000–2100 dan target tahunan nonnegatif.")
    if table is s.workload_policy:
        validate_policy(data)
    if table is s.fte_setting and data["month"].day != 1:
        fail("Parameter FTE menggunakan tanggal awal bulan.")
    if table is s.prospect and old and old["converted_order_id"] and set(changes) - {"renewed_certificate_id", "follow_up_on", "next_action"}:
        fail("Identitas prospek yang telah dikonversi bersifat tetap.", 409)
    if table is s.users and data.get("scope_personal") and not data.get("employee_id"):
        fail("Hubungkan akun dengan personel untuk cakupan pribadi.")
    if table is s.order and (scope := restriction()):
        if scope.get("scope_unit_id") and data.get("unit_id") != scope["scope_unit_id"]:
            fail("Pilih unit sesuai cakupan akun.", 403)
        if scope.get("scope_portfolio_id") and data.get("portfolio_id") != scope["scope_portfolio_id"]:
            fail("Pilih portofolio sesuai cakupan akun.", 403)
    if table is s.customer_legal_document:
        if old and any(data[key] != old[key] for key in ("customer_id", "kind")):
            fail("Pelanggan dan jenis dokumen tetap mengikuti register asal.", 409)
        if data["status"] == "terverifikasi" and (not old or conn.scalar(
            select(s.record_file.c.id).where(s.record_file.c.legal_document_id == old["id"]).limit(1)
        ) is None):
            fail("Unggah file sebelum memverifikasi dokumen.")
    validate_ops(conn, table, data, old)
    validate_finance(conn, table, data, old)


def create(conn, r, data, actor):
    table = r.table
    if table.name in {"project_stages", "workload_reference", "fte_observations", "workload_policy", "action_items", "intelligence_settings"}:
        fail("Record ini tersedia melalui workflow, sumber data, atau konfigurasi bawaan.", 409)
    team, products, requirements = None, [], []
    if table is s.order:
        data, team = order_team_change(conn, data)
        requirements = parse_order_requirements(data.pop("competency_requirements", []))
        products = data.pop("products", [])
        if not isinstance(products, list) or len(products) > 200 or any(not isinstance(item, dict) for item in products):
            fail("Gunakan daftar maksimal 200 produk per order.")
    draft, changes = prepare(r, data)
    validate(conn, r, draft, changes, None)
    if table is s.certificate and not draft.get("order_id") and draft.get("product_id"):
        changes["order_id"] = one(conn, s.product, draft["product_id"])["order_id"]
    if table is s.order:
        changes = order_setup(conn, changes)
    if "created_by" in table.c:
        changes.update(created_by=actor, updated_by=actor)
    row_id = new_id(conn, table, changes)
    if table is s.order:
        if not changes.get("erp_no"):
            conn.execute(table.update().where(table.c.id == row_id).values(draft_no=f"DRAFT-{row_id:06d}"))
        if team:
            save_order_team(conn, row_id, team, actor)
        if requirements:
            save_order_requirements(conn, row_id, requirements, actor)
        generate_stages(conn, row_id, changes)
        for item in products:
            create(conn, s.RESOURCES["products"], dict(item, order_id=row_id), actor)
    elif table is s.product:
        parent = one(conn, s.order, changes["order_id"])
        generate_documents(conn, parent["id"], parent["workflow_id"], "produk", row_id)
    created = one(conn, table, row_id)
    if table is s.pad:
        pad_history(conn, created, actor)
    log(conn, actor, "create", table.name, row_id)
    return created


def update_row(conn, table, row, values):
    values = dict(values, version=row["version"] + 1, updated_at=s.utcnow())
    result = conn.execute(update(table).where(
        table.c.id == row["id"], table.c.version == row["version"],
    ).values(**values))
    if result.rowcount != 1:
        fail("Record telah berubah. Muat ulang dan coba kembali.", 409)
    return one(conn, table, row["id"], include_archived=True)


def check_version(row, data):
    version = data.get("version")
    if type(version) is not int or version != row["version"]:
        fail("Versi record berubah. Muat ulang dan coba kembali.", 409)


def pad_history(conn, row, actor, reason=None):
    conn.execute(s.pad_history.insert().values(
        pad_id=row["id"], status=row["status"], forecast_on=row["forecast_on"],
        amount=row["forecast_amount"], actor=actor, reason=reason,
    ))


def criteria(r, query):
    table = r.table
    terms = [visible(table)]
    if r.archive and query.get("archived") != "semua":
        terms.append(table.c.archived.is_(query.get("archived") == "arsip"))
    if table is s.employee and query.get("biu_staff") == "true":
        terms.append(biu_roster_scope())
    if table is s.fte_observation and query.get("staff_fte") == "true":
        terms.append(current_fte_scope())
    if r.period:
        period = order_period() if table is s.order else table.c[r.period]
        for key, compare in (("from", period.__ge__), ("to", period.__le__)):
            if raw := query.get(key):
                try:
                    value = date.fromisoformat(raw)
                    terms.append(compare(value.replace(day=1) if table is s.fte_observation else value))
                except ValueError:
                    fail("Format periode harus YYYY-MM-DD.")
    fields = {field.name: field for field in r.fields if field.visible}
    for key, value in query.items():
        if key.startswith("f_") and value:
            field = fields.get(key[2:])
            if not field:
                fail("Filter tidak dikenal.")
            parsed = value == "true" if field.kind == "boolean" and value in {"true", "false"} else value
            column = result_order_id() if table is s.certificate and field.name == "order_id" else table.c[field.name]
            terms.append(column == parse_field(field, parsed))
    evidence = query.get("biu_evidence")
    if table is s.ledger and evidence:
        if evidence not in EVIDENCE_KINDS:
            fail("Jenis bukti BIU tidak tersedia.")
        terms.extend(evidence_for_biu(evidence))
    if table is s.fte_observation and (order_id := query.get("fte_order_id")):
        if not (len(order_id) <= 10 and order_id.isascii() and order_id.isdigit() and 0 < int(order_id) <= 2_147_483_647):
            fail("Order FTE tidak valid.")
        link = s.fte_order_link.c
        terms.append(exists(select(link.order_id).where(
            link.observation_id == table.c.id, link.order_id == int(order_id),
        )))
    if table is s.order and (registration := query.get("registration")):
        if registration not in {"draf", "belum_mulai", "aktif", "historis", "selesai", "batal"}:
            fail("Kategori pencatatan order tidak tersedia.")
        terms.append(progress_state() == registration)
    if query.get("unit_id") and "unit_id" in table.c:
        terms.append(table.c.unit_id == parse_field(s.ref("unit_id", "Unit", "org_units"), query["unit_id"]))
    portfolio = query.get("portfolio")
    if table is s.ledger and (portfolio or query.get("biu_only") == "true"):
        mapping = s.account.c
        portfolio_ids = select(s.portfolio.c.id).where(s.portfolio.c.code == portfolio) if portfolio else biu_portfolio_ids()
        terms.append(exists(select(mapping.id).where(
            mapping.account_code == table.c.account_code, mapping.source_type == table.c.kind,
            mapping.archived.is_(False), mapping.portfolio_id.in_(portfolio_ids),
        )))
    elif portfolio and "portfolio_id" in table.c:
        terms.append(table.c.portfolio_id.in_(select(s.portfolio.c.id).where(s.portfolio.c.code == portfolio)))
    elif portfolio and "order_id" in table.c:
        terms.append(table.c.order_id.in_(select(s.order.c.id).join(s.portfolio).where(
            s.order.c.archived.is_(False), s.portfolio.c.code == portfolio,
        )))
    if table is s.ledger and (query.get("pic_id") or query.get("order_status")):
        o = s.order.c
        filters = [o.archived.is_(False)]
        if value := query.get("pic_id"):
            if not value.isascii() or not value.isdecimal() or len(value) > 10:
                fail("Filter PIC tidak valid.")
            filters.append(is_order_pic(o, int(value)))
        if value := query.get("order_status"):
            filters.append(o.status == value)
        terms.append(table.c.order_no.in_(select(o.erp_no).where(*filters)))
    if search := query.get("q", "").strip()[:120]:
        searchable = [field.name for field in r.fields if field.visible and field.kind in {"text", "select", "memo"}]
        if not searchable:
            searchable = [r.label]
        terms.append(or_(*(cast(table.c[name], String).icontains(search, autoescape=True) for name in searchable)))
    return terms


def get_records(conn, r, query, limit, offset=0, with_count=True):
    table = r.table
    terms = criteria(r, query)
    fields = {f.name for f in r.fields if f.visible and f.kind != "json"}
    fields.update({"id", "updated_at", "created_at"})
    sort = query.get("sort") or (r.period if r.period else "id")
    if sort not in fields:
        fail("Pengurutan tidak tersedia.")
    column = order_period() if table is s.order and not query.get("sort") else table.c[sort]
    ordering = column.asc() if query.get("direction") == "asc" else column.desc()
    projection = [result_order_id().label(c.name) if table is s.certificate and c.name == "order_id" else c
                  for c in table.c if c.name not in {"content", "password_hash"}]
    rows = conn.execute(
        select(*projection).where(*terms).order_by(ordering.nulls_last(), table.c.id.desc()).limit(limit).offset(offset)
    ).mappings().all()
    count = conn.scalar(select(func.count()).select_from(table).where(*terms)) if with_count else None
    return rows, count


def find_labels(conn, r, rows):
    result = {}
    for field in r.fields:
        if not (field.ref and field.visible):
            continue
        ids = {row[field.name] for row in rows if row.get(field.name)}
        if not ids:
            continue
        linked = s.RESOURCES[field.ref]
        user = current_actor.get()
        if user and not policy_allows(linked, user):
            continue
        label = order_number() if linked.table is s.order else linked.table.c[linked.label]
        result[field.name] = dict(conn.execute(
            select(linked.table.c.id, label).where(linked.table.c.id.in_(ids), visible(linked.table)),
        ).all())
    return as_json(result)


@router.get("/{name}/lookup/{field}")
def lookup(name: str, field: str, q: str = "", id: int | None = None,
           catalog_service: int | None = Query(None, ge=1), catalog_kind: str | None = None,
           catalog_order: int | None = Query(None, ge=1),
           portfolio_id: int | None = Query(None, ge=1), subportfolio_id: int | None = Query(None, ge=1),
           customer_id: int | None = Query(None, ge=1), order_id: int | None = Query(None, ge=1),
           conn=Depends(connection), user=Depends(current_user)):
    resource = resource_for(name, user)
    fk = next((f for f in resource.fields if f.name == field and f.ref and f.visible), None)
    if not fk:
        fail("Pilihan tidak ditemukan.", 404)
    linked = s.RESOURCES[fk.ref]
    if not policy_allows(linked, user):
        fail("Resource referensi dibatasi.", 403)
    table = linked.table
    label = order_number() if table is s.order else table.c[linked.label]
    query = select(table.c.id, label.label("label")).where(visible(table))
    if portfolio_id and table in (s.service, s.subportfolio):
        query = query.where(table.c.portfolio_id == portfolio_id)
    if subportfolio_id and table is s.service:
        query = query.where(table.c.subportfolio_id == subportfolio_id)
    if customer_id and table is s.customer_site:
        query = query.where(table.c.customer_id == customer_id)
    if order_id and table is s.application:
        query = query.where(table.c.order_id == order_id)
    if id is not None:
        query = query.where(table.c.id == id)
    else:
        if name == "applications" and table is s.order:
            query = query.where(table.c.service_id.in_(siinas_service_ids()))
        if linked.archive:
            query = query.where(table.c.archived.is_(False))
        if q.strip():
            term = q.strip()[:120]
            matches = cast(label, String).icontains(term, autoescape=True)
            if table is s.order and policy_allows(s.RESOURCES["customers"], user):
                c = s.customer.c
                customer_match = exists(select(c.id).where(
                    c.id == table.c.customer_id, visible(s.customer), c.name.icontains(term, autoescape=True),
                ).correlate_except(s.customer))
                matches = or_(matches, table.c.title.icontains(term, autoescape=True), customer_match)
            query = query.where(matches)
    if table is s.work_catalog:
        if catalog_order and not catalog_service:
            catalog_service = one(conn, s.order, catalog_order)["service_id"]
        if catalog_service:
            query = query.where(table.c.service_id == catalog_service)
        if catalog_kind:
            query = query.where(table.c.kind == catalog_kind)
    result = conn.execute(query.order_by(label, table.c.id).limit(40)).mappings().all()
    return as_json([{"id": r["id"], "label": r["label"] or f"#{r['id']}"} for r in result])


@router.get("/{name}")
def list_records(name: str, request: Request, limit: int = Query(25, ge=1, le=100),
                 offset: int = Query(0, ge=0, le=1000000), user=Depends(current_user), conn=Depends(connection)):
    r = resource_for(name, user)
    rows, count = get_records(conn, r, request.query_params, limit, offset)
    return {"items": [serialize(r, row) for row in rows], "total": count, "labels": find_labels(conn, r, rows)}


@router.get("/{name}/{record_id}")
def detail(name: str, record_id: int, user=Depends(current_user), conn=Depends(connection)):
    r = resource_for(name, user)
    row = one(conn, r.table, record_id, include_archived=True)
    if r.table is s.certificate and row["order_id"] is None and row["product_id"]:
        row = dict(row, order_id=conn.scalar(select(result_order_id()).where(s.certificate.c.id == record_id)))
    result = {"item": serialize(r, row), "labels": find_labels(conn, r, [row])}
    if r.table is s.certificate and can_access(s.RESOURCES["certificate_files"], user):
        files = s.certificate_file.c
        rows = conn.execute(select(files.id, files.filename, files.size).where(
            files.certificate_id == record_id, visible(s.certificate_file),
        ).order_by(files.id.desc())).mappings()
        result["attachments"] = [dict(file) for file in rows]
    if r.table is s.order:
        result["uses_siinas"] = order_uses_siinas(conn, row)
        result["competency_requirements"] = order_requirements(conn, record_id)
        if can_access(r, user, True):
            result["team"] = as_json(order_team_rows(conn, row))
    return result


@router.post("/{name}", status_code=201)
def create_record(name: str, data: dict = Body(), user=Depends(current_user)):
    r = resource_for(name, user, True)
    with transaction() as conn:
        row = create(conn, r, data, user["username"])
        return serialize(r, row)


def change_record(conn, r, row, data, actor, actor_id=None):
    table, record_id = r.table, row["id"]
    team = requirements = None
    if table is s.order:
        data, team = order_team_change(conn, data, row)
        if "competency_requirements" in data:
            proposed = parse_order_requirements(data.pop("competency_requirements"))
            if proposed != order_requirements(conn, record_id):
                requirements = proposed
    draft, changes = prepare(r, data, row)
    if requirements is not None and (row["status"] not in OPEN or draft["status"] not in OPEN):
        fail("Syarat kompetensi hanya dapat diubah pada order baru atau berjalan.", 409)
    if table is s.order and not row["erp_no"] and draft.get("erp_no"):
        changes["erp_registered_on"] = local_today()
    validate(conn, r, draft, changes, row)
    if not changes and team is None and requirements is None:
        return row
    if table is s.users:
        one(conn, s.users, actor_id, lock=True)
        if record_id == actor_id and (draft["role"] != "admin" or draft["active"] is False):
            fail("Akun admin yang sedang digunakan harus tetap aktif.", 409)
        if {"password_hash", "active", "role"} & changes.keys():
            conn.execute(delete(s.sessions).where(s.sessions.c.user_id == record_id))
    if "updated_by" in table.c:
        changes["updated_by"] = actor
    result = update_row(conn, table, row, changes)
    if "erp_registered_on" in changes:
        register_open_step(conn, result, changes["erp_registered_on"])
        log(conn, actor, "register-erp", "orders", record_id,
            detail={"draft_no": row["draft_no"], "erp_no": result["erp_no"]})
    if team is not None:
        save_order_team(conn, record_id, team, actor)
    if requirements is not None:
        save_order_requirements(conn, record_id, requirements, actor)
    if table is s.pad:
        pad_history(conn, result, actor)
    log(conn, actor, "edit", table.name, record_id, detail={"columns": sorted(set(changes) - {"password_hash"})})
    return result


@router.patch("/{name}/{record_id}")
def change(name: str, record_id: int, body: dict = Body(), user=Depends(current_user)):
    r = resource_for(name, user, True)
    with transaction() as conn:
        row = one(conn, r.table, record_id, lock=True)
        check_version(row, body)
        data = {k: v for k, v in body.items() if k != "version"}
        return serialize(r, change_record(conn, r, row, data, user["username"], user["id"]))


@router.post("/{name}/{record_id}/archive")
def archive_record(name: str, record_id: int, data: dict = Body(), user=Depends(current_user)):
    r = resource_for(name, user, True)
    table = r.table
    if not r.archive:
        fail("Record ini tidak dapat diarsipkan.", 405)
    with transaction() as conn:
        row = one(conn, table, record_id, include_archived=True, lock=True)
        check_version(row, data)
        reason = required_text(data.get("reason"), "Alasan", 1000)
        if table is s.workflow:
            require_draft_workflow(conn, row["id"])
        if table in (s.workflow_step, s.document_master):
            require_draft_workflow(conn, row["workflow_id"])
        if (table is s.revenue_actual and row["status"] == "diakui") or (table is s.project_cost and row["status"] == "divalidasi"):
            fail("Transaksi yang telah diakui dikoreksi melalui penyesuaian tercatat.", 409)
        if table is s.assignment and row["status"] == "draf" and conn.scalar(select(
            s.task_letter_verifier.c.assignment_id,
        ).where(s.task_letter_verifier.c.assignment_id == record_id).limit(1)) is not None:
            fail("Lepaskan penugasan dari Surat Tugas TKDN sebelum mengarsipkannya.", 409)
        if table is s.assignment and row["status"] == "disetujui":
            fail("Akhiri penugasan sebelum mengarsipkannya.", 409)
        if table is s.workload_estimate and conn.scalar(select(s.workload_allocation.c.id).where(
            s.workload_allocation.c.estimate_id == record_id, s.workload_allocation.c.archived.is_(False),
        ).limit(1)):
            fail("Arsipkan alokasi personel yang tertaut sebelum mengarsipkan estimasi.", 409)
        if table is s.pad and conn.scalar(select(func.count()).select_from(s.allocation).where(
            s.allocation.c.pad_id == row["id"], s.allocation.c.archived.is_(False),
        )):
            fail("PAD masih memiliki alokasi tagihan aktif.", 409)
        if table in (s.allocation, s.payment):
            one(conn, s.invoice, row["invoice_id"], lock=True)
        result = update_row(conn, table, row, {"archived": True})
        log(conn, user["username"], "archive", name, record_id, reason)
        return serialize(r, result)
