from pathlib import PurePath
from urllib.parse import quote
import hashlib

from fastapi import APIRouter, Body, Depends, File, UploadFile
from pydantic import BaseModel, PositiveInt
from fastapi.responses import Response
from sqlalchemy import delete, func, select

from . import schema as s
from .access import visible
from .auth import current_user
from .common import as_json, fail, local_today, log, new_id, one, parse_field, required_text, serialize, policy_allows
from .config import settings
from .db import connection, transaction
from .finance import invoice_amounts
from .operations import assignment_check, clone_workflow, publish, stage_action
from .personnel import is_order_pic, validate_st_role
from .records import check_version, create, pad_history, resource_for, update_row

router = APIRouter(tags=["actions"])

PERMISSIONS = {
    "workflows": {"publish": {"admin"}, "clone": {"admin"}},
    "project_stages": {a: {"admin", "coordinator", "pic"} for a in ("start", "complete", "next", "reopen", "skip")},
    "documents": {"approve": {"admin", "reviewer"}, "request-revision": {"admin", "reviewer"}},
    "issues": {"close": {"admin", "coordinator", "pic"}},
    "assignments": {"approve": {"admin", "coordinator"}, "end": {"admin", "coordinator"},
                    "confirm-work": {"admin", "coordinator", "pic"}},
    "activities": {a: {"admin", "coordinator"} for a in ("approve", "return")},
    "pad": {
        "submit": {"admin", "finance", "coordinator"}, "review": {"admin", "finance"},
        "approve": {"admin", "finance"}, "return": {"admin", "finance"}, "issue": {"admin", "finance"},
    },
    "invoices": {"void": {"admin", "finance"}},
    "revenue_actuals": {"recognize": {"admin", "finance"}},
    "revenue_forecasts": {"validate": {"admin", "finance"}, "reconcile": {"admin", "finance"}},
    "prospects": {"convert": {"admin", "bd"}},
}
REASON_ACTIONS = {"reopen", "return", "request-revision", "void", "publish"}


def transition(row, action, flow):
    change = flow.get((row["status"], action))
    if not change:
        fail("Aksi tidak sesuai dengan status record saat ini.", 409)
    return {"status": change}


def dispatch(conn, table, row, action, body, reason, actor):
    if table is s.workflow:
        if action == "clone":
            new = clone_workflow(conn, row)
            log(conn, actor, "clone", table.name, new, detail={"source_id": row["id"]})
            return one(conn, table, new), False
        return publish(conn, row), True
    if table is s.stage:
        changes = stage_action(conn, row, "complete" if action == "next" else action)
        conn.execute(s.stage_history.insert().values(
            stage_id=row["id"], status=changes["status"], actor=actor, reason=reason,
        ))
        return changes, True
    if table is s.document:
        if row["status"] not in {"diterima", "disetujui"}:
            fail("Unggah versi dokumen sebelum review.", 409)
        return {"status": "disetujui" if action == "approve" else "revisi"}, True
    if table is s.issue:
        if row["status"] != "terbuka":
            fail("Kendala sudah ditutup.", 409)
        if row["opened_on"] > local_today():
            fail("Tanggal buka kendala belum tercapai.")
        return {"status": "ditutup", "closed_on": local_today()}, True
    if table is s.assignment:
        if action == "confirm-work":
            day = parse_field(s.f("worked_on", "Tanggal aktual", "date", required=True), body.get("worked_on"))
            if row["status"] not in {"disetujui", "berakhir"}:
                fail("Setujui penugasan sebelum mengonfirmasi pekerjaan aktual.", 409)
            if not row["start_on"] <= day <= min(row["end_on"], local_today()):
                fail("Tanggal aktual harus berada dalam periode ST yang sudah berjalan.")
            return {"worked_on": day}, True
        if action == "approve" and row["status"] == "draf":
            if row["end_on"] is None:
                fail("Lengkapi tanggal berakhir sebelum menyetujui penugasan.", 409)
            checks = assignment_check(conn, row, lock=True)
            validate_st_role(conn, one(conn, s.order, row["order_id"]), row["employee_id"], row["assignment_role"])
            if checks["missing"]:
                fail("Kompetensi wajib belum valid: " + ", ".join(checks["missing"]), 409)
            if (checks["conflicts"] or checks["over_capacity"]) and not reason:
                fail("Ada jadwal beririsan atau kapasitas kurang. Isi alasan persetujuan.", 409)
            return {"status": "disetujui"}, True
        return transition(row, action, {("disetujui", "end"): "berakhir"}), True
    if table is s.activity:
        return transition(row, action, {
            ("diajukan", "approve"): "disetujui", ("dikembalikan", "approve"): "disetujui",
            ("disetujui", "return"): "dikembalikan", ("diajukan", "return"): "dikembalikan",
        }), True
    if table is s.pad:
        if action == "issue":
            day = parse_field(s.f("issued_on", "Tanggal PAD terbit", "date", required=True), body.get("issued_on"))
            if row["status"] != "disetujui" or row["actual_amount"] is None:
                fail("Penerbitan PAD memerlukan PAD aktual yang disetujui.", 409)
            if day > local_today():
                fail("Tanggal PAD terbit belum tercapai.")
            return {"issued_on": day}, True
        next_status = transition(row, action, {
            ("draf", "submit"): "diajukan", ("dikembalikan", "submit"): "diajukan",
            ("diajukan", "review"): "ditinjau", ("ditinjau", "approve"): "disetujui",
            ("diajukan", "return"): "dikembalikan", ("ditinjau", "return"): "dikembalikan",
            ("disetujui", "return"): "dikembalikan",
        })
        if action == "submit" and not any(row[k] is not None for k in ("potential", "forecast_amount", "actual_amount")):
            fail("Isi nilai PAD sebelum pengajuan.")
        if action == "approve" and not row["evidence"]:
            fail("Referensi bukti wajib tersedia untuk persetujuan.")
        if action == "return" and conn.scalar(select(func.count()).select_from(s.allocation).where(
            s.allocation.c.pad_id == row["id"], s.allocation.c.archived.is_(False),
        )):
            fail("Selesaikan alokasi tagihan sebelum mengembalikan PAD.", 409)
        return next_status, True
    if table is s.invoice:
        amounts = invoice_amounts(conn, row["id"])
        if max(amounts.values()) > 0:
            fail("Rekonsiliasi pembayaran dan alokasi aktif sebelum membatalkan tagihan.", 409)
        return transition(row, action, {("terbit", "void"): "void"}), True
    if table is s.revenue_actual:
        return transition(row, action, {("draf", "recognize"): "diakui"}), True
    if table is s.revenue_forecast:
        if action == "validate" and not row["evidence"]:
            fail("Bukti validasi forecast wajib diisi.")
        changes = transition(row, action, {
            ("draf", "validate"): "divalidasi", ("divalidasi", "reconcile"): "terealisasi",
        })
        if action == "reconcile":
            actual_id = body.get("actual_id")
            if type(actual_id) is not int or actual_id <= 0:
                fail("Pilih realisasi resmi yang sesuai.")
            actual = one(conn, s.revenue_actual, actual_id, lock=True)
            if actual["status"] != "diakui" or actual["portfolio_id"] != row["portfolio_id"] or (
                row["order_id"] and actual["order_id"] != row["order_id"]
            ):
                fail("Realisasi belum diakui atau lingkupnya tidak sesuai.")
            if conn.scalar(select(s.revenue_forecast.c.id).where(
                s.revenue_forecast.c.actual_id == actual_id, s.revenue_forecast.c.archived.is_(False)
            )):
                fail("Realisasi ini telah direkonsiliasi dengan forecast lain.", 409)
            changes["actual_id"] = actual_id
        return changes, True
    if table is s.prospect:
        if row["status"] != "menang" or row["converted_order_id"]:
            fail("Prospek harus berstatus menang dan belum pernah dikonversi.", 409)
        service = one(conn, s.service, row["service_id"])
        erp = parse_field(s.f("erp_no", "Nomor order ERP"), body.get("erp_no"))
        if erp:
            existing = conn.scalar(select(s.order.c.id).where(s.order.c.erp_no == erp))
            if existing:
                linked = one(conn, s.order, existing, lock=True)
                if linked["customer_id"] != row["customer_id"] or linked["service_id"] != row["service_id"]:
                    fail("Order ERP sudah terdaftar pada pelanggan atau jasa yang berbeda.", 409)
                return {"converted_order_id": existing}, True
        created = create(conn, s.RESOURCES["orders"], {
            "erp_no": erp, "site_id": row["site_id"],
            "customer_id": row["customer_id"], "service_id": row["service_id"],
            "portfolio_id": service["portfolio_id"], "pic_id": row["pic_id"], "title": row["title"],
            "contract_value": row["amount"], "received_on": body.get("received_on"),
            "quotation_no": body.get("quotation_no"),
        }, actor)
        return {"converted_order_id": created["id"]}, True
    fail("Aksi tidak tersedia.", 404)


@router.post("/records/{name}/{record_id}/actions/{action}")
def record_action(name: str, record_id: int, action: str, body: dict = Body(), user=Depends(current_user)):
    r = resource_for(name, user)
    roles = PERMISSIONS.get(name, {}).get(action)
    if roles is None:
        fail("Aksi tidak ditemukan.", 404)
    if user["role"] not in roles or not policy_allows(r, user, True):
        fail("Peran Anda tidak dapat menjalankan aksi ini.", 403)
    reason = required_text(body.get("reason"), "Referensi persetujuan" if action == "publish" else "Alasan", 1000) if body.get("reason") or action in REASON_ACTIONS else None
    actor = user["username"]
    with transaction() as conn:
        if r.table is s.stage:
            parent_id = one(conn, s.stage, record_id)["order_id"]
            one(conn, s.order, parent_id, lock=True)
            if user["role"] == "pic" and user["employee_id"] and not conn.scalar(
                select(is_order_pic(s.order.c, user["employee_id"])).where(s.order.c.id == parent_id)
            ):
                fail("Aksi tahap hanya tersedia bagi PIC order.", 403)
        row = one(conn, r.table, record_id, lock=True)
        check_version(row, body)
        result, should_update = dispatch(conn, r.table, row, action, body, reason, actor)
        if should_update:
            result = update_row(conn, r.table, row, result)
            log(conn, actor, action, name, record_id, reason)
            if r.table is s.pad:
                pad_history(conn, result, actor, reason)
            if r.table is s.stage and action == "next":
                st = s.stage.c
                following = conn.execute(select(s.stage).where(
                    st.order_id == row["order_id"], st.sequence > row["sequence"],
                    st.status == "menunggu",
                ).order_by(st.sequence).limit(1).with_for_update()).mappings().first()
                if following and not following["optional"]:
                    changes, _ = dispatch(conn, s.stage, following, "start", {}, reason, actor)
                    update_row(conn, s.stage, following, changes)
                    log(conn, actor, "start", s.stage.name, following["id"], reason)
        return serialize(r, result)


@router.get("/assignments/{record_id}/check")
def check_assignment(record_id: int, conn=Depends(connection), user=Depends(current_user)):
    resource_for("assignments", user)
    return as_json(assignment_check(conn, one(conn, s.assignment, record_id)))


def attachment_contents(file):
    filename = required_text(PurePath((file.filename or "").replace("\\", "/")).name, "Nama file")
    data = file.file.read(2 * 1024 * 1024 + 1)
    if not data or len(data) > 2 * 1024 * 1024:
        fail("Ukuran lampiran harus 1 byte sampai 2 MiB.")
    return filename, data


@router.post("/documents/{record_id}/revisions", status_code=201)
def upload_revision(record_id: int, version: int, file: UploadFile = File(), user=Depends(current_user)):
    resource_for("documents", user, True)
    filename, data = attachment_contents(file)
    with transaction() as conn:
        row = one(conn, s.document, record_id, lock=True)
        check_version(row, {"version": version})
        next_revision = (conn.scalar(select(func.max(s.revision.c.revision)).where(
            s.revision.c.document_id == record_id,
        )) or 0) + 1
        record_id_revision = new_id(conn, s.revision, {
            "document_id": record_id, "revision": next_revision, "filename": filename,
            "content": data, "size": len(data), "sha256": hashlib.sha256(data).hexdigest(),
        })
        update_row(conn, s.document, row, {"status": "diterima", "received_on": local_today()})
        log(conn, user["username"], "upload", "documents", record_id, detail={"revision": next_revision})
        return serialize(s.RESOURCES["document_revisions"], one(conn, s.revision, record_id_revision))


@router.get("/documents/revisions/{revision_id}/download")
def download_revision(revision_id: int, conn=Depends(connection), user=Depends(current_user)):
    resource_for("document_revisions", user)
    row = one(conn, s.revision, revision_id)
    return Response(row["content"], media_type="application/octet-stream", headers={
        "Content-Disposition": "attachment; filename*=UTF-8''" + quote(row["filename"], safe=""),
    })


@router.post("/certificates/{record_id}/files", status_code=201)
def upload_certificate(record_id: int, version: int, file: UploadFile = File(), user=Depends(current_user)):
    resource_for("certificates", user, True)
    filename, data = attachment_contents(file)
    with transaction() as conn:
        row = one(conn, s.certificate, record_id, lock=True)
        check_version(row, {"version": version})
        file_id = new_id(conn, s.certificate_file, {
            "certificate_id": record_id, "filename": filename, "content": data,
            "size": len(data), "sha256": hashlib.sha256(data).hexdigest(),
        })
        update_row(conn, s.certificate, row, {})
        log(conn, user["username"], "upload", "certificates", record_id, detail={"attachment_id": file_id})
        return serialize(s.RESOURCES["certificate_files"], one(conn, s.certificate_file, file_id))


@router.get("/certificates/files/{file_id}/download")
def download_certificate(file_id: int, conn=Depends(connection), user=Depends(current_user)):
    resource_for("certificate_files", user)
    row = one(conn, s.certificate_file, file_id)
    return Response(row["content"], media_type="application/octet-stream", headers={
        "Content-Disposition": "attachment; filename*=UTF-8''" + quote(row["filename"], safe=""),
    })


def supporting_parent(name, user, write=False):
    targets = {
        "assignments": s.supporting_file.c.assignment_id,
        "competencies": s.supporting_file.c.competency_id,
        "customer_legal_documents": s.record_file.c.legal_document_id,
        "task_letters": s.record_file.c.task_letter_id,
    }
    if name not in targets:
        fail("Jenis lampiran tidak tersedia.", 404)
    return resource_for(name, user, write).table, targets[name]


def require_pdf_or_image(filename, content):
    suffix = PurePath(filename).suffix.lower()
    signatures = {
        ".pdf": b"%PDF-", ".jpg": b"\xff\xd8\xff", ".jpeg": b"\xff\xd8\xff",
        ".png": b"\x89PNG\r\n\x1a\n",
    }
    if len(filename) > 255 or suffix not in signatures or not content.startswith(signatures[suffix]):
        fail("Unggah PDF, JPG, atau PNG yang valid dengan nama file maksimal 255 karakter.")


@router.get("/supporting-files/{name}/{record_id}")
def list_supporting_files(name: str, record_id: int, conn=Depends(connection), user=Depends(current_user)):
    parent, parent_key = supporting_parent(name, user)
    one(conn, parent, record_id)
    file = parent_key.table.c
    metadata = [file.revision, file.uploaded_by] if parent_key.table is s.record_file else []
    rows = conn.execute(select(file.id, file.filename, file.size, file.created_at, *metadata).where(
        parent_key == record_id,
    ).order_by(file.id.desc())).mappings()
    return as_json([dict(row) for row in rows])


@router.post("/supporting-files/{name}/{record_id}", status_code=201)
def upload_supporting_file(name: str, record_id: int, version: int, file: UploadFile = File(), user=Depends(current_user)):
    parent, parent_key = supporting_parent(name, user, write=True)
    filename, content = attachment_contents(file)
    table = parent_key.table
    versioned = table is s.record_file
    if versioned:
        require_pdf_or_image(filename, content)
    with transaction() as conn:
        row = one(conn, parent, record_id, lock=True)
        check_version(row, {"version": version})
        values = {
            parent_key.name: record_id, "filename": filename, "content": content,
            "size": len(content), "sha256": hashlib.sha256(content).hexdigest(),
        }
        if versioned:
            last_revision = conn.scalar(select(func.max(table.c.revision)).where(parent_key == record_id))
            values.update(revision=(last_revision or 0) + 1, uploaded_by=user["username"])
        file_id = new_id(conn, table, values)
        changes = {"status": "belum_diverifikasi"} if parent is s.customer_legal_document else {}
        updated = update_row(conn, parent, row, changes)
        log(conn, user["username"], "upload", name, record_id, detail={"attachment_id": file_id})
        return {"id": file_id, "version": updated["version"]}


@router.get("/supporting-files/{name}/{record_id}/{file_id}/download")
def download_supporting_file(name: str, record_id: int, file_id: int, conn=Depends(connection), user=Depends(current_user)):
    parent, parent_key = supporting_parent(name, user)
    one(conn, parent, record_id)
    file = parent_key.table.c
    row = conn.execute(select(file.filename, file.content).where(
        file.id == file_id, parent_key == record_id,
    )).one_or_none()
    if row is None:
        fail("Lampiran tidak ditemukan pada record ini.", 404)
    return Response(row.content, media_type="application/octet-stream", headers={
        "Content-Disposition": "attachment; filename*=UTF-8''" + quote(row.filename, safe=""),
    })


VERIFIER_ROLES = ("assessor", "asesor", "verifikator", "verifier")


class VerifierChange(BaseModel):
    assignment_id: PositiveInt
    version: PositiveInt


@router.get("/task-letters/{record_id}/verifiers")
def task_letter_verifiers(record_id: int, conn=Depends(connection), user=Depends(current_user)):
    resource_for("task_letters", user)
    resource_for("assignments", user)
    letter = one(conn, s.task_letter, record_id)
    a, e, m = s.assignment.c, s.employee.c, s.task_letter_verifier.c
    members = conn.execute(select(a.id, a.employee_id, e.name, a.assignment_role, a.status).join(
        s.task_letter_verifier, m.assignment_id == a.id,
    ).join(s.employee, e.id == a.employee_id).where(m.task_letter_id == record_id, visible(s.assignment))
        .order_by(e.name, a.id)).mappings()
    selected = [dict(row) for row in members]
    current_employees = select(a.employee_id).join(
        s.task_letter_verifier, m.assignment_id == a.id,
    ).where(m.task_letter_id == record_id)
    candidates = conn.execute(select(a.id, e.name, a.assignment_role, a.status, a.start_on, a.end_on).join(
        s.employee, e.id == a.employee_id,
    ).where(
        a.order_id == letter["order_id"], a.archived.is_(False), e.archived.is_(False),
        func.lower(func.trim(a.assignment_role)).in_(VERIFIER_ROLES),
        a.employee_id.not_in(current_employees), visible(s.assignment),
    ).order_by(e.name, a.start_on, a.id)).mappings()
    return as_json({"selected": selected, "candidates": [dict(row) for row in candidates]})


@router.post("/task-letters/{record_id}/verifiers", status_code=201)
def add_task_letter_verifier(record_id: int, body: VerifierChange, user=Depends(current_user)):
    resource_for("task_letters", user, True)
    resource_for("assignments", user)
    with transaction() as conn:
        letter = one(conn, s.task_letter, record_id, lock=True)
        check_version(letter, {"version": body.version})
        assignment = one(conn, s.assignment, body.assignment_id, lock=True)
        if assignment["order_id"] != letter["order_id"] or assignment["assignment_role"].strip().casefold() not in VERIFIER_ROLES:
            fail("Pilih penugasan Assessor atau Verifikator dari order yang sama.")
        one(conn, s.employee, assignment["employee_id"])
        a, m = s.assignment.c, s.task_letter_verifier.c
        if conn.scalar(select(a.id).join(s.task_letter_verifier, m.assignment_id == a.id).where(
            m.task_letter_id == record_id, a.employee_id == assignment["employee_id"],
        )) is not None:
            fail("Personel sudah tercantum pada surat ini.", 409)
        conn.execute(s.task_letter_verifier.insert().values(task_letter_id=record_id, assignment_id=body.assignment_id))
        updated = update_row(conn, s.task_letter, letter, {})
        log(conn, user["username"], "add-verifier", "task_letters", record_id, detail={"assignment_id": body.assignment_id})
        return {"version": updated["version"]}


@router.delete("/task-letters/{record_id}/verifiers/{assignment_id}")
def remove_task_letter_verifier(record_id: int, assignment_id: int, version: int, user=Depends(current_user)):
    resource_for("task_letters", user, True)
    resource_for("assignments", user)
    with transaction() as conn:
        letter = one(conn, s.task_letter, record_id, lock=True)
        check_version(letter, {"version": version})
        one(conn, s.assignment, assignment_id, include_archived=True)
        m = s.task_letter_verifier.c
        removed = conn.execute(delete(s.task_letter_verifier).where(
            m.task_letter_id == record_id, m.assignment_id == assignment_id,
        ))
        if removed.rowcount != 1:
            fail("Verifikator tidak tercantum pada surat ini.", 404)
        updated = update_row(conn, s.task_letter, letter, {})
        log(conn, user["username"], "remove-verifier", "task_letters", record_id, detail={"assignment_id": assignment_id})
        return {"version": updated["version"]}


@router.post("/demo/reset")
def reset_demo(body: dict = Body(), user=Depends(current_user)):
    if user["role"] != "admin":
        fail("Aksi hanya tersedia untuk admin.", 403)
    if not settings().demo:
        fail("Reset hanya tersedia pada database demo terpisah.", 409)
    if body.get("confirmation") != "RESET DEMO":
        fail("Ketik RESET DEMO untuk mengonfirmasi reset.")
    preserve = {
        "portfolios", "org_units", "users", "sessions", "login_limits", "audit_events", "workload_policy",
        "expiry_rules", "forecast_scenarios", "intelligence_settings", "role_policies",
    }
    with transaction() as conn:
        for table in reversed(s.metadata.sorted_tables):
            if table.name == "users":
                # Accounts survive reset, including those previously linked to trial personnel.
                conn.execute(s.users.update().where(s.users.c.employee_id.is_not(None)).values(
                    employee_id=None, version=s.users.c.version + 1,
                ))
            if table.name not in preserve:
                conn.execute(delete(table))
        log(conn, user["username"], "reset", "demo")
    return {"state": "empty", "message": "Database demo dikosongkan. Master portofolio dan akun tetap tersedia."}
