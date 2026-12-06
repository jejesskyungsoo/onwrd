import hashlib
import json
from collections import defaultdict
from datetime import datetime
from decimal import Decimal
from io import BytesIO

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import StreamingResponse
from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from . import schema as s
from .analytics import Scope, financial, invoice_balance, operations, pad_projection, personnel_report, scope, workload_summary
from .auth import current_user
from .common import allowed, as_json, can_access, fail, log, new_id, parse_field
from .db import connection, transaction
from .imports import digest_json, may_import, open_xlsx
from .import_catalog import IMPORT_KEYS, UPDATE_ONLY, import_fields
from .access import visible
from .records import change_record, check_version, create, find_labels, get_records, resource_for

router = APIRouter(tags=["excel"])
MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
TABLES = IMPORT_KEYS
RESULT_LIMIT = s.RECORD_EXPORT_LIMIT


def write_rows(workbook, title, headers, rows):
    sheet = workbook.create_sheet(title[:31])
    sheet.freeze_panes = "A2"
    sheet.append(headers)
    for values in rows:
        cells = []
        for value in values:
            if isinstance(value, (dict, list)):
                value = json.dumps(as_json(value), ensure_ascii=False)
            if isinstance(value, str):
                cell = WriteOnlyCell(sheet, value=value[:32767])
                cell.data_type = "s"
                cells.append(cell)
            elif isinstance(value, datetime) and value.tzinfo:
                cells.append(value.isoformat())
            else:
                cells.append(value)
        sheet.append(cells)


def workbook_response(book, name):
    with BytesIO() as stream:
        book.save(stream)
        payload = stream.getvalue()
    return StreamingResponse(iter([payload]), media_type=MIME, headers={
        "Content-Disposition": f'attachment; filename="ONWRD-{name}.xlsx"',
    })


@router.get("/export/records/{name}")
def export_records(name: str, request: Request, conn=Depends(connection), user=Depends(current_user)):
    r = resource_for(name, user)
    rows, total = get_records(conn, r, request.query_params, RESULT_LIMIT)
    if total > RESULT_LIMIT:
        fail(f"Persempit filter sebelum mengekspor lebih dari {RESULT_LIMIT:,} record.")
    fields = [field for field in r.fields if field.visible]
    if name in UPDATE_ONLY:
        fields = [*import_fields(r)[:2], *fields]
    labels = find_labels(conn, r, rows)
    book = Workbook(write_only=True)
    write_rows(book, r.title, [field.label for field in fields], (
        [labels.get(f.name, {}).get(row[f.name], row[f.name]) for f in fields] for row in rows
    ))
    return workbook_response(book, name)


@router.get("/export/report")
def export_report(sc: Scope = Depends(scope), section: str = Query("semua"),
                  conn=Depends(connection), user=Depends(current_user)):
    if user["role"] not in {"admin", "manager", "coordinator", "finance"}:
        fail("Akses laporan dibatasi.", 403)
    allowed(s.RESOURCES["orders"], user)
    if section not in {"semua", "operasional", "personel", "keuangan"}:
        fail("Jenis laporan tidak tersedia.")
    book = Workbook(write_only=True)
    if section in {"semua", "operasional"}:
        ops = operations(conn, sc, include_priorities=False)
        write_rows(book, "Ringkasan Operasi", ["Metrik", "Nilai"], [
            ("Order", ops["orders"]), ("Produk", ops["products"]), ("Tahap terlambat", ops["stage_overdue"]),
            ("SLA (%)", ops["sla_rate"]), ("Checklist wajib", ops["documents_required"]),
            ("Checklist disetujui", ops["documents_approved"]),
        ])
        write_rows(book, "Posisi pekerjaan", ["Status order", "Jumlah"], ops["registration_counts"].items())
    write_rows(book, "Lingkup", ["Filter", "Nilai"], vars(sc).items())
    if section == "semua" and can_access(s.RESOURCES["activities"], user):
        write_rows(book, "Workload", ["Metrik", "Jam"], workload_summary(conn, sc).items())
    if section == "personel":
        allowed(s.RESOURCES["activities"], user)
        actual = personnel_report(conn, sc)
        write_rows(book, "Personel", ["Personel", "Pekerjaan", "Jam aktual", "FTE aktual", "Jam standar", "Order dengan jam belum lengkap"], (
            (r["name"], r["order_count"], r["actual_hours"], r["actual_fte"], actual["standard_hours"], r["incomplete_orders"])
            for r in actual["people"]
        ))
    if section == "keuangan" and not any(can_access(s.RESOURCES[name], user) for name in ("pad", "revenue_actuals", "invoices")):
        fail("Akses laporan keuangan dibatasi.", 403)
    if section in {"semua", "keuangan"} and can_access(s.RESOURCES["pad"], user):
        p = pad_projection(conn, sc)
        write_rows(book, "Prognosa PAD", ["Bulan", "Forecast", "Aktual"], (
            (r["period"], r["forecast"], r["actual"]) for r in p["months"]
        ))
    if section in {"semua", "keuangan"} and can_access(s.RESOURCES["revenue_actuals"], user):
        data = financial(conn, sc)
        write_rows(book, "Pendapatan resmi", ["Bulan", "Aktual", "RKAP", "Forecast"], (
            (r["period"], r["actual"], r["target"], r["forecast"]) for r in data["months"]
        ))
        write_rows(book, "Transaksi sumber", ["Bulan", "Mata uang", "Baris", "Nilai asli", "Nilai setelah review", "Dikeluarkan", "Belum terpetakan"], (
            (r["period"], r["currency"], r["rows"], r["source_total"], r["retained_total"], r["excluded"], r["unclassified"])
            for r in data["source"]
        ))
    if section in {"semua", "keuangan"} and can_access(s.RESOURCES["invoices"], user):
        write_rows(book, "Saldo tagihan", ["Metrik", "IDR"], [("Saldo invoice terbit", invoice_balance(conn, sc))])
    return workbook_response(book, "laporan" if section == "semua" else "laporan-" + section)


@router.get("/import/template/{name}")
def import_template(name: str, user=Depends(current_user)):
    if name not in TABLES:
        fail("Dataset impor tidak tersedia.", 404)
    r = resource_for(name, user, True)
    book = Workbook(write_only=True)
    write_rows(book, "Impor ONWRD", [field.name for field in import_fields(r)], ())
    return workbook_response(book, name + "-template")


def upload_bytes(file):
    if not (file.filename or "").lower().endswith(".xlsx"):
        fail("Gunakan workbook .xlsx.")
    raw = file.file.read(3500001)
    if len(raw) > 3500000 or not raw:
        fail("Impor melalui browser mendukung workbook sampai 3,5 MB.")
    return raw


@router.post("/import/{name}")
def xlsx_upload(name: str, file: UploadFile = File(), mapping: str = Form("{}"), mode: str = Form("columns"),
                sheet_name: str | None = Form(None), policy: str = Form("insert"), user=Depends(current_user)):
    if name not in TABLES or mode not in {"columns", "preview", "apply"}:
        fail("Jenis impor tidak tersedia.", 404)
    r = resource_for(name, user, True)
    key_fields = IMPORT_KEYS[name]
    only_update = name in UPDATE_ONLY
    if policy not in {"insert", "upsert"} or (policy == "upsert" and not key_fields):
        fail("Kebijakan upsert belum tersedia untuk dataset ini.")
    if only_update and policy != "upsert" and mode != "columns":
        fail("Impor progres hanya memperbarui tahap yang sudah ada.")
    may_import(browser=True)
    raw = upload_bytes(file)
    book = None
    try:
        book = open_xlsx(raw, cap=80 * 1024 * 1024)
        if sheet_name and sheet_name not in book.sheetnames:
            fail("Sheet tidak ditemukan.")
        sheet = book[sheet_name] if sheet_name else book.worksheets[0]
        if (sheet.max_row or 0) > 5001 or (sheet.max_column or 0) > 100:
            fail("Gunakan maksimal 5.000 baris dan 100 kolom.")
        stream = sheet.iter_rows(values_only=True)
        headers = [str(v).strip() if v is not None else "" for v in next(stream, ())]
        if len(set(v for v in headers if v)) != len([v for v in headers if v]):
            fail("Nama kolom harus unik.")
        fields = {field.name: field for field in import_fields(r)}
        if mode == "columns":
            return {"headers": [v for v in headers if v], "sheets": book.sheetnames, "sheet": sheet.title,
                    "suggested": {k: k for k in fields if k in headers}}
        try:
            field_map = json.loads(mapping)
        except ValueError:
            fail("Pemetaan berupa objek JSON.")
        if not field_map:
            field_map = {k: k for k in fields if k in headers}
        if not isinstance(field_map, dict) or set(field_map) - fields.keys() or not all(
            isinstance(v, str) and v and v in headers for v in field_map.values()
        ):
            fail("Pemetaan memuat field atau judul kolom yang tidak tersedia.")
        indices = {k: headers.index(v) for k, v in field_map.items()}
        if not indices:
            fail("Hubungkan field dengan kolom workbook terlebih dahulu.")
        required_columns = {*key_fields, "version"} if only_update else set(key_fields)
        if policy == "upsert" and not required_columns <= indices.keys():
            fail("Petakan semua kolom kunci dan versi yang diperlukan.")
        fingerprint = [hashlib.sha256(raw).hexdigest(), sheet.title, field_map]
        digest = digest_json(fingerprint if policy == "insert" else [*fingerprint, policy])
        with transaction() as conn:
            if conn.dialect.name == "postgresql":
                conn.exec_driver_sql("SELECT pg_advisory_xact_lock(78202331)")
            dataset = "ui:" + name
            previous = conn.execute(select(s.imports).where(
                s.imports.c.dataset == dataset, s.imports.c.sha256 == digest,
            )).mappings().first()
            if previous:
                return dict(previous["summary"], state="already_imported", run_id=previous["id"])
            trial = conn.begin_nested()
            n = inserted = updated = 0
            seen, lineage, errors = set(), [], []
            rejected = 0
            money_fields = [k for k in indices if fields[k].kind == "money"]
            totals = defaultdict(lambda: {"input": Decimal(0), "saved": Decimal(0), "rows": 0})
            for i, values in enumerate(stream, 2):
                if i > 5001:
                    fail("Impor mendukung paling banyak 5.000 baris.")
                if not any(v is not None for v in values):
                    continue
                original = {k: values[j] if j < len(values) else None for k, j in indices.items()}
                payload = dict(original)
                for k, v in payload.items():
                    if isinstance(v, datetime):
                        payload[k] = v.date().isoformat()
                    elif v is not None and fields[k].kind == "text":
                        payload[k] = str(v)
                try:
                    key = tuple(parse_field(fields[field], payload.get(field)) for field in key_fields) if (
                        policy == "upsert" or (key_fields and all(payload.get(field) not in (None, "") for field in key_fields))
                    ) else ()
                    if policy == "upsert" and any(part is None for part in key):
                        fail("Kunci upsert harus diisi pada setiap baris.")
                    if name == "portfolios" and key:
                        key = (key[0].upper(),)
                    if key and key in seen:
                        fail("Kunci bisnis yang sama muncul dua kali pada workbook.")
                    if key:
                        seen.add(key)
                    table = r.table
                    with conn.begin_nested():
                        matches = conn.execute(select(table).where(
                            visible(table), *(table.c[field] == val for field, val in zip(key_fields, key)),
                        ).limit(2).with_for_update()).mappings().all() if key and policy == "upsert" else []
                        if len(matches) > 1:
                            fail("Kunci cocok dengan beberapa record. Tinjau duplikasi sebelum upsert.")
                        previous_row = matches[0] if matches else None
                        if previous_row:
                            if previous_row.get("archived"):
                                fail("Kunci cocok dengan record arsip. Tinjau sebelum memperbarui.")
                            changes = {k: v for k, v in payload.items() if v not in (None, "")}
                            if only_update:
                                check_version(previous_row, {"version": parse_field(fields["version"], changes.pop("version", None))})
                                changes.pop("id", None)
                            saved = change_record(conn, r, previous_row, changes, user["username"], user["id"])
                            updated += 1
                            operation = "update"
                        else:
                            if only_update:
                                fail("ID tahap tidak ditemukan pada cakupan akun.", 404)
                            saved = create(conn, r, payload, user["username"])
                            inserted += 1
                            operation = "insert"
                    lineage.append({
                        "row_no": i, "target_id": saved["id"], "operation": operation,
                        "source_values": as_json({
                            "original": {field_map[k]: v for k, v in original.items()},
                            "mapped": payload,
                            "saved": {k: saved[k] for k in payload},
                        }),
                    })
                    for field in money_fields:
                        if payload[field] not in (None, "") and saved[field] is not None:
                            summary = totals[field]
                            summary["input"] += parse_field(fields[field], payload[field])
                            summary["saved"] += saved[field]
                            summary["rows"] += 1
                    n += 1
                except (HTTPException, IntegrityError) as error:
                    rejected += 1
                    if len(errors) < 40:
                        errors.append({"row": i, "message": error.detail if isinstance(error, HTTPException) else
                                       "Nilai unik atau relasi yang digunakan telah terdaftar."})
            result = {"valid": n, "inserted": inserted, "updated": updated, "rejected": rejected,
                      "errors": errors, "sheet": sheet.title, "mapping": field_map, "policy": policy,
                      "reconciliation": as_json([{
                          "field": field, "label": fields[field].label, "currency": "IDR", **totals[field],
                          "difference": totals[field]["saved"] - totals[field]["input"],
                      } for field in money_fields if totals[field]["rows"]])}
            if mode == "preview" or rejected or not n:
                trial.rollback()
                return dict(result, state="invalid" if rejected else "preview")
            run_id = new_id(conn, s.imports, {
                "filename": (file.filename or "workbook.xlsx").replace("\\", "/").rsplit("/", 1)[-1][:255],
                "sha256": digest, "dataset": dataset, "summary": result,
            })
            conn.execute(s.import_line.insert(), [dict(row, run_id=run_id) for row in lineage])
            log(conn, user["username"], "import", dataset, run_id, detail={"rows": n, "policy": policy})
            trial.commit()
            return dict(result, state="imported", run_id=run_id)
    except ValueError as error:
        fail(str(error))
    finally:
        if book:
            book.close()
