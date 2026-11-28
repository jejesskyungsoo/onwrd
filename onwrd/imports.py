import hashlib
import json
import re
import zipfile
from collections import Counter, defaultdict
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from io import BytesIO
from pathlib import Path

from openpyxl import load_workbook
from sqlalchemy import select

from . import schema as s
from .common import as_json, fail, log, new_id
from .config import settings
from .db import transaction

FILES = {
    "requirements": ("DESKRIPSI FITUR APLIKASI.xlsx",),
    "workflow": ("TAHAPAN PROGRESS.xlsx",),
    "competency": ("DAFTAR BREVET DARI MBA NURRINA.xlsx", "DAFTAR BREVET DARI MBA NURRINA(2).xlsx"),
    "workload": ("WORKLOAD FTE.xlsx",),
    "revenue": ("PENDAPATAN NOMER ORDER 2021-2026.xlsx",),
}
MONTHS = "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split()
MONTHS_ID = "januari februari maret april mei juni juli agustus september oktober november desember".split()
BATCH = 1000
REVENUE_HEADER = (
    "NO_ORDER", "NO_INVOICE", "CUSTOMER", "TYPE", "TGL_INVOICE",
    "CURR", "EXCHANGE_RATE", "AMOUNT", "KODE_PERKIRAAN", "UNIT_KERJA",
)


def digest_json(values):
    payload = json.dumps(as_json(values), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest()


def open_xlsx(raw, cap=256 * 1024 * 1024, formulas=False):
    try:
        with zipfile.ZipFile(BytesIO(raw)) as raw_zip:
            entries = raw_zip.infolist()
            if len(entries) > 2000 or sum(i.file_size for i in entries) > cap:
                fail("Workbook melebihi batas pengolahan.")
        return load_workbook(BytesIO(raw), read_only=True, data_only=not formulas, keep_links=False)
    except (OSError, KeyError, ValueError, zipfile.BadZipFile) as error:
        raise ValueError("Workbook XLSX tidak valid.") from error


def strip(value):
    return str(value).strip() if value is not None and str(value).strip() else None


def normalized(value):
    return " ".join(value.split()).casefold()


def date_source(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    match = re.fullmatch(r"(\d{2})-([A-Z]{3})-(\d{2})", str(value).upper())
    if match and match[2] in MONTHS:
        return date(2000 + int(match[3]), MONTHS.index(match[2]) + 1, int(match[1]))
    raise ValueError("Tanggal sumber tidak sesuai format DD-MMM-YY.")


def value_source(value, *, optional=False):
    if value is None or value == "":
        if optional:
            return None
        raise ValueError("Nilai transaksi hilang.")
    try:
        number = Decimal(str(value))
        if number.is_finite():
            return number
    except InvalidOperation:
        pass
    raise ValueError("Format angka sumber tidak valid.")


def nonempty(raw):
    return any(value is not None for value in raw)


def revenue_rows(book):
    if len(book.worksheets) != 1:
        raise ValueError("Skema transaksi berbeda. Workbook harus berisi satu sheet.")
    sheet = book.worksheets[0]
    rows = sheet.iter_rows(values_only=True)
    if next(rows, None) != REVENUE_HEADER:
        raise ValueError("Kolom pendapatan tidak sesuai dengan skema sumber.")
    for index, values in enumerate(rows, 2):
        if not nonempty(values):
            continue
        erp, invoice, customer, kind, issued, curr, rate, amount, account, unit = values
        try:
            invoice, customer, kind, curr, account, unit = map(strip, (invoice, customer, kind, curr, account, unit))
            if not all((invoice, customer, kind, curr, account, unit)):
                raise ValueError("Satu atau lebih identitas transaksi kosong.")
            yield index, {
                "order_no": strip(erp), "invoice_no": invoice, "customer": customer, "kind": kind,
                "invoice_on": date_source(issued), "currency": curr.upper(),
                "exchange_rate": value_source(rate, optional=True),
                "amount": value_source(amount), "account_code": account, "unit": unit,
            }
        except ValueError as error:
            raise ValueError(f"{sheet.title}, baris {index}: {error}") from error


def ingest_revenue(conn, book, import_id):
    customers = dict(conn.execute(select(s.customer.c.identity_key, s.customer.c.id).where(
        s.customer.c.identity_key.is_not(None)
    )).all())
    occurrences = Counter()
    raw_sums = defaultdict(Decimal)
    kept_sums = defaultdict(Decimal)
    fx = Counter()
    unlinked = 0
    negative = 0
    pending = []
    for index, row in revenue_rows(book):
        fingerprint = digest_json(row)
        occurrences[fingerprint] += 1
        n = occurrences[fingerprint]
        name = row.pop("customer")
        key = digest_json(normalized(name))
        if key not in customers:
            customers[key] = new_id(conn, s.customer, {"name": name, "identity_key": key})
        duplicate = n > 1
        curr = row["currency"]
        raw_sums[curr] += row["amount"]
        if not duplicate:
            kept_sums[curr] += row["amount"]
        negative += row["amount"] < 0
        unlinked += not bool(row["order_no"])
        fx[curr] += 1
        pending.append(dict(
            row, source_key=f"{fingerprint}:{n}", source_row=index, customer_id=customers[key],
            import_id=import_id, duplicate_candidate=duplicate,
        ))
        if len(pending) == BATCH:
            conn.execute(s.ledger.insert(), pending)
            pending.clear()
    if pending:
        conn.execute(s.ledger.insert(), pending)
    return {
        "rows": sum(fx.values()), "currency_counts": dict(fx), "negative_rows": negative,
        "missing_order_number": unlinked, "duplicate_groups": sum(v > 1 for v in occurrences.values()),
        "review_candidates": sum(v - 1 for v in occurrences.values()), "raw_signed_totals": dict(raw_sums),
        "retained_signed_totals": dict(kept_sums), "customers_normalized": len(customers),
    }


def reference(conn, dataset, sheet, index, label, data):
    key = digest_json([dataset, sheet, index])
    new_id(conn, s.source_reference, {
        "source_key": key, "dataset": dataset, "sheet": sheet, "row_no": index,
        "label": label, "source_data": as_json(data),
    })


def service_id(conn, portfolio_code, service_name):
    code = f"{portfolio_code}-{service_name.upper()}"
    value = conn.scalar(select(s.service.c.id).where(s.service.c.code == code))
    portfolio_id = conn.scalar(select(s.portfolio.c.id).where(s.portfolio.c.code == portfolio_code))
    if not portfolio_id:
        raise ValueError("Portofolio dari sumber belum terdaftar.")
    return portfolio_id, value or new_id(conn, s.service, {
        "portfolio_id": portfolio_id, "name": service_name, "code": code,
        "requires_application": service_name.upper() == "TKDN",
    })


def ingest_workflow(conn, book, _):
    sheet = book.worksheets[0]
    steps = next(sheet.iter_rows(min_row=3, max_row=3, values_only=True))
    _, sid = service_id(conn, "PIK", "TKDN")
    wid = new_id(conn, s.workflow, {
        "service_id": sid, "name": "TKDN – referensi tahap sumber", "revision": 1,
        "source_notes": (
            "Workbook memuat 19 entri. Dokumen fitur menyebut 17 tahap. "
            "Tentukan tahap, anotasi, pendahulu, kalender, dan pemicu SLA sebelum publikasi."
        ),
    })
    count = 0
    for col, value in enumerate(steps, 1):
        if text := strip(value):
            count += 1
            new_id(conn, s.workflow_step, {"workflow_id": wid, "sequence": col, "name": text})
            reference(conn, "workflow", sheet.title, col, text, {"source": "Baris 3", "column": col})
    return {"source_entries": count, "workflow_id": wid, "published": False}


def ingest_workload(conn, book, _):
    sheet = book.worksheets[0]
    data = list(sheet.iter_rows(min_row=2, values_only=True))
    orders = set()
    count = 0
    for index, r in enumerate(data, 2):
        if not nonempty(r):
            continue
        _, name, number, customer, work, porto, sub, month, year, team, sample, hours, sample2, fte = r
        if not all((name, number, customer, work, porto, sub, month, year)):
            raise ValueError(f"Identitas workload tidak lengkap pada baris {index}.")
        key = digest_json(normalized(customer))
        cid = conn.scalar(select(s.customer.c.id).where(s.customer.c.identity_key == key))
        if cid is None:
            cid = new_id(conn, s.customer, {"name": customer, "identity_key": key})
        oid = conn.scalar(select(s.order.c.id).where(s.order.c.erp_no == str(number)))
        pid, sid = service_id(conn, porto, sub)
        day = date(year, MONTHS_ID.index(month.lower()) + 1, 1)
        if oid is None:
            oid = new_id(conn, s.order, {
                "erp_no": str(number), "customer_id": cid, "portfolio_id": pid, "service_id": sid,
                "title": work, "source_origin": "WORKLOAD FTE", "notes": "Tanggal order tersedia hingga tingkat bulan.",
            })
        orders.add(oid)
        new_id(conn, s.workload_reference, {
            "source_key": digest_json([sheet.title, index]), "source_person": name, "order_id": oid, "month": day,
            "team_size": team, "sampling": sample2 if sample2 is not None else sample, "reported_hours": hours,
            "reported_fte": value_source(fte, optional=True),
        })
        reference(conn, "workload", sheet.title, index, "Baseline personel per order", list(r))
        count += 1
    return {"rows": count, "orders": len(orders), "person_match": "perlu konfirmasi NPP"}


def ingest_competency(conn, book, _):
    count = Counter()
    for sheet in book.worksheets:
        category = sheet.title
        for idx, row in enumerate(sheet.iter_rows(values_only=True), 1):
            if not nonempty(row):
                continue
            if row[0]:
                category = str(row[0])
            if sheet.max_column != 11:
                reference(conn, "competency", sheet.title, idx, category, list(row))
                count["other_reference_rows"] += 1
                continue
            if not isinstance(row[1], int):
                continue
            _, _, unit, _, identity, training, trained_on, issuer, status, *_ = row
            reference(conn, "competency", sheet.title, idx, "Catatan pelatihan", list(row))
            count["source_training_rows"] += 1
            match = re.fullmatch(r" *(\d+)\s*-\s*(.+)", str(identity))
            if not match:
                count["unmatched_person"] += 1
                continue
            npp, name = match.groups()
            eid = conn.scalar(select(s.employee.c.id).where(s.employee.c.npp == npp))
            if eid is None:
                count["personnel"] += 1
                eid = new_id(conn, s.employee, {"npp": npp, "name": name.strip(), "unit": unit})
            if training:
                new_id(conn, s.competency, {
                    "employee_id": eid, "name": training, "category": category,
                    "issuer": issuer, "issued_on": date_source(trained_on) if trained_on else None,
                    "source_status": status, "source_key": digest_json([sheet.title, idx]),
                })
                count["training_records"] += 1
            else:
                count["training_name_missing"] += 1
    return dict(count)


def ingest_requirements(conn, book, _):
    n = 0
    for sheet in book.worksheets:
        for index, row in enumerate(sheet.iter_rows(min_row=2, values_only=True), 2):
            if len(row) >= 9 and row[1]:
                reference(conn, "requirements", sheet.title, index, row[1], dict(zip((
                    "group", "menu", "display", "filters", "actions", "business_logic", "output", "tables", "roles",
                ), row)))
                n += 1
    return {"menus": n}


INGEST = {
    "revenue": ingest_revenue, "workflow": ingest_workflow, "workload": ingest_workload,
    "competency": ingest_competency, "requirements": ingest_requirements,
}


def locate(folder, dataset):
    options = [folder / name for name in FILES[dataset] if (folder / name).is_file()]
    if len(options) != 1:
        raise ValueError(f"Dataset {dataset} memerlukan satu file sumber. Ditemukan {len(options)} kandidat.")
    return options[0]


def may_import():
    cfg = settings()
    if cfg.demo:
        fail("Impor data internal hanya tersedia pada dataset utama.", 409)
    if not cfg.local_database and not cfg.allow_remote_import:
        fail("Impor ke database jaringan memerlukan persetujuan transfer dan ONWRD_ALLOW_REMOTE_IMPORT=true.", 403)


def ingest(path: Path, dataset: str, preview=False):
    may_import()
    if path.stat().st_size > 64 * 1024 * 1024:
        raise ValueError("Ukuran workbook melampaui batas impor lokal.")
    raw = path.read_bytes()
    checksum = hashlib.sha256(raw).hexdigest()
    with transaction() as conn:
        if conn.dialect.name == "postgresql":
            conn.exec_driver_sql("SELECT pg_advisory_xact_lock(78202331)")
        existing = conn.execute(select(s.imports).where(s.imports.c.dataset == dataset)).mappings().first()
        if existing:
            if existing["sha256"] != checksum:
                raise ValueError(f"Versi sumber {dataset} berubah. Rekonsiliasi penggantian diperlukan sebelum impor ulang.")
            return dict(existing["summary"], state="already_imported")
        book = open_xlsx(raw, formulas=dataset == "competency")
        nested = conn.begin_nested()
        try:
            run = new_id(conn, s.imports, {
                "dataset": dataset, "filename": path.name, "sha256": checksum, "summary": {},
            })
            report = INGEST[dataset](conn, book, run)
            if preview:
                nested.rollback()
            else:
                conn.execute(s.imports.update().where(s.imports.c.id == run).values(summary=as_json(report)))
                log(conn, "local-import", "import", dataset, run, detail=report)
                nested.commit()
            return dict(as_json(report), state="preview" if preview else "imported")
        finally:
            book.close()
