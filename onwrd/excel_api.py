import hashlib
import json
from datetime import datetime
from io import BytesIO

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import StreamingResponse
from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from . import schema as s
from .analytics import Scope, financial, operations, pad_projection, scope, workload_summary
from .auth import current_user
from .common import as_json, fail, log, new_id
from .db import connection, transaction
from .imports import digest_json, may_import, open_xlsx
from .records import create, find_labels, get_records, resource_for

router = APIRouter(tags=["excel"])
MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
TABLES = {"orders", "products", "revenue_targets"}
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
    labels = find_labels(conn, r, rows)
    book = Workbook(write_only=True)
    write_rows(book, r.title, [field.label for field in fields], (
        [labels.get(f.name, {}).get(row[f.name], row[f.name]) for f in fields] for row in rows
    ))
    return workbook_response(book, name)


@router.get("/export/report")
def export_report(sc: Scope = Depends(scope), conn=Depends(connection), user=Depends(current_user)):
    if user["role"] not in {"admin", "manager", "coordinator", "finance"}:
        fail("Akses laporan dibatasi.", 403)
    book = Workbook(write_only=True)
    ops = operations(conn, sc)
    write_rows(book, "Ringkasan Operasi", ["Metrik", "Nilai"], [
        ("Order", ops["orders"]), ("Produk", ops["products"]), ("Tahap terlambat", ops["stage_overdue"]),
        ("SLA (%)", ops["sla_rate"]), ("Checklist wajib", ops["documents_required"]),
        ("Checklist disetujui", ops["documents_approved"]),
    ])
    write_rows(book, "Lingkup", ["Filter", "Nilai"], vars(sc).items())
    if user["role"] in s.RESOURCES["workload_plans"].readers:
        write_rows(book, "Workload", ["Metrik", "Jam"], workload_summary(conn, sc).items())
    if user["role"] in s.RESOURCES["pad"].readers:
        p = pad_projection(conn, sc)
        write_rows(book, "Prognosa PAD", ["Bulan", "Forecast", "Aktual"], (
            (r["period"], r["forecast"], r["actual"]) for r in p["months"]
        ))
    if user["role"] in s.RESOURCES["revenue_actuals"].readers:
        data = financial(conn, sc)
        write_rows(book, "Pendapatan resmi", ["Bulan", "Aktual", "RKAP", "Forecast"], (
            (r["period"], r["actual"], r["target"], r["forecast"]) for r in data["months"]
        ))
        write_rows(book, "Transaksi sumber", ["Bulan", "Mata uang", "Baris", "Nilai asli", "Nilai setelah review", "Dikeluarkan", "Belum terpetakan"], (
            (r["period"], r["currency"], r["rows"], r["source_total"], r["retained_total"], r["excluded"], r["unclassified"])
            for r in data["source"]
        ))
    return workbook_response(book, "laporan")


@router.get("/import/template/{name}")
def import_template(name: str, user=Depends(current_user)):
    if name not in TABLES:
        fail("Dataset impor tidak tersedia.", 404)
    r = resource_for(name, user, True)
    book = Workbook(write_only=True)
    write_rows(book, "Impor ONWRD", [f.name for f in r.fields if f.visible and f.editable], ())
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
                sheet_name: str | None = Form(None), user=Depends(current_user)):
    if name not in TABLES or mode not in {"columns", "preview", "apply"}:
        fail("Jenis impor tidak tersedia.", 404)
    r = resource_for(name, user, True)
    may_import()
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
        fields = {f.name: f for f in r.fields if f.visible and f.editable}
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
        digest = digest_json([hashlib.sha256(raw).hexdigest(), sheet.title, field_map])
        with transaction() as conn:
            if conn.dialect.name == "postgresql":
                conn.exec_driver_sql("SELECT pg_advisory_xact_lock(78202331)")
            dataset = "ui:" + name
            previous = conn.execute(select(s.imports).where(
                s.imports.c.dataset == dataset, s.imports.c.sha256 == digest,
            )).mappings().first()
            if previous:
                return dict(previous["summary"], state="already_imported")
            trial = conn.begin_nested()
            n = 0
            errors = []
            rejected = 0
            for i, values in enumerate(stream, 2):
                if i > 5001:
                    fail("Impor mendukung paling banyak 5.000 baris.")
                if not any(v is not None for v in values):
                    continue
                payload = {k: values[j] if j < len(values) else None for k, j in indices.items()}
                for k, v in payload.items():
                    if isinstance(v, datetime):
                        payload[k] = v.date().isoformat()
                    elif v is not None and fields[k].kind == "text":
                        payload[k] = str(v)
                try:
                    with conn.begin_nested():
                        create(conn, r, payload, user["username"])
                    n += 1
                except (HTTPException, IntegrityError) as error:
                    rejected += 1
                    if len(errors) < 40:
                        errors.append({"row": i, "message": error.detail if isinstance(error, HTTPException) else
                                       "Nilai unik atau relasi yang digunakan telah terdaftar."})
            result = {"valid": n, "rejected": rejected, "errors": errors}
            if mode == "preview" or rejected or not n:
                trial.rollback()
                return dict(result, state="invalid" if rejected else "preview")
            run_id = new_id(conn, s.imports, {
                "filename": (file.filename or "workbook.xlsx").replace("\\", "/").rsplit("/", 1)[-1][:255],
                "sha256": digest, "dataset": dataset, "summary": result,
            })
            log(conn, user["username"], "import", dataset, run_id, detail={"rows": n})
            trial.commit()
            return dict(result, state="imported")
    except ValueError as error:
        fail(str(error))
    finally:
        if book:
            book.close()
