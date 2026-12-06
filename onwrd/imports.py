import hashlib
import json
import re
import zipfile
from collections import Counter, defaultdict
from csv import QUOTE_NOTNULL, writer
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from io import BytesIO, TextIOWrapper
from pathlib import Path

from openpyxl import load_workbook
from sqlalchemy import func, select

from . import schema as s
from .common import as_json, fail, log, new_id
from .config import flag, settings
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


def customer_index(conn):
    identity = {}
    by_name = defaultdict(set)
    for ident, name, key in conn.execute(select(s.customer.c.id, s.customer.c.name, s.customer.c.identity_key)):
        by_name[digest_json(normalized(name))].add(ident)
        if key:
            identity[key] = ident
    ambiguous = {key for key, matches in by_name.items() if len(matches) > 1 and key not in identity}
    for key, matches in by_name.items():
        if len(matches) == 1:
            identity.setdefault(key, next(iter(matches)))
    return identity, ambiguous


def load_customers(conn, customers, ambiguous, source_names):
    missing = {}
    for name in source_names:
        key = digest_json(normalized(name))
        if key in ambiguous:
            raise ValueError("Nama pelanggan sumber cocok dengan beberapa record existing. Rekonsiliasi ID diperlukan.")
        if key not in customers:
            missing.setdefault(key, name)
    if missing:
        rows = [{"identity_key": key, "name": name} for key, name in missing.items()]
        returned = conn.execute(s.customer.insert().returning(s.customer.c.identity_key, s.customer.c.id), rows)
        customers.update(dict(returned.all()))


def copy_revenue(conn, rows):
    managed = ("created_at", "updated_at", "version")
    source_columns = tuple(c.name for c in s.ledger.columns if c.name not in ("id", *managed))
    quote = conn.dialect.identifier_preparer.quote
    columns = ", ".join(map(quote, source_columns + managed))
    sql = f"COPY {quote(s.ledger.name)} ({columns}) FROM STDIN WITH (FORMAT CSV, ENCODING 'UTF8')"
    instant = s.utcnow()
    with BytesIO() as raw, TextIOWrapper(raw, encoding="utf-8", newline="") as text:
        csv = writer(text, quoting=QUOTE_NOTNULL)
        for row in rows:
            csv.writerow((*[row[column] for column in source_columns], instant, instant, 1))
        text.flush()
        raw.seek(0)
        cursor = conn.connection.driver_connection.cursor()
        try:
            cursor.execute(sql, stream=raw)
            if cursor.rowcount != len(rows):
                raise ValueError("Jumlah baris COPY ledger berbeda dari jumlah baris yang dikirim.")
        finally:
            cursor.close()


def flush_revenue(conn, customers, ambiguous, pending, use_copy):
    load_customers(conn, customers, ambiguous, [row["customer_name"] for row in pending])
    for row in pending:
        row["customer_id"] = customers[digest_json(normalized(row.pop("customer_name")))]
    if use_copy:
        copy_revenue(conn, pending)
    else:
        conn.execute(s.ledger.insert().returning(s.ledger.c.id), pending).close()
    pending.clear()


def ingest_revenue(conn, book, import_id, *, use_copy=False):
    customers, ambiguous = customer_index(conn)
    units = {normalized(name): ident for name, ident in conn.execute(
        select(s.unit.c.name, s.unit.c.id).where(s.unit.c.archived.is_(False))
    )}
    source_customers = set()
    occurrences = Counter()
    raw_sums = defaultdict(Decimal)
    kept_sums = defaultdict(Decimal)
    fx = Counter()
    unlinked = 0
    negative = 0
    pending = []
    batch_size = 20_000 if use_copy else BATCH
    for index, row in revenue_rows(book):
        fingerprint = digest_json(row)
        occurrences[fingerprint] += 1
        n = occurrences[fingerprint]
        name = row.pop("customer")
        source_customers.add(digest_json(normalized(name)))
        duplicate = n > 1
        curr = row["currency"]
        raw_sums[curr] += row["amount"]
        if not duplicate:
            kept_sums[curr] += row["amount"]
        negative += row["amount"] < 0
        unlinked += not bool(row["order_no"])
        fx[curr] += 1
        pending.append(dict(
            row, source_key=f"{fingerprint}:{n}", source_row=index, customer_name=name,
            import_id=import_id, duplicate_candidate=duplicate, unit_id=units.get(normalized(row["unit"])),
        ))
        if len(pending) == batch_size:
            flush_revenue(conn, customers, ambiguous, pending, use_copy)
    if pending:
        flush_revenue(conn, customers, ambiguous, pending, use_copy)
    return {
        "rows": sum(fx.values()), "currency_counts": dict(fx), "negative_rows": negative,
        "missing_order_number": unlinked, "duplicate_groups": sum(v > 1 for v in occurrences.values()),
        "review_candidates": sum(v - 1 for v in occurrences.values()), "raw_signed_totals": dict(raw_sums),
        "retained_signed_totals": dict(kept_sums), "customers_normalized": len(source_customers),
    }


def reference_values(dataset, sheet, index, label, data):
    return {
        "source_key": digest_json([dataset, sheet, index]), "dataset": dataset,
        "sheet": sheet, "row_no": index, "label": label, "source_data": as_json(data),
    }


def reference(conn, dataset, sheet, index, label, data):
    new_id(conn, s.source_reference, reference_values(dataset, sheet, index, label, data))


def insert_batch(conn, table, rows):
    if rows:
        conn.execute(table.insert().returning(table.c.id), rows).close()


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
    previous = conn.scalar(select(func.max(s.workflow.c.revision)).where(s.workflow.c.service_id == sid))
    wid = new_id(conn, s.workflow, {
        "service_id": sid, "name": "TKDN – referensi tahap sumber", "revision": (previous or 0) + 1,
        "source_notes": (
            "Workbook memuat 19 entri. Dokumen fitur menyebut 17 tahap. "
            "Tentukan tahap, anotasi, pendahulu, kalender, dan pemicu SLA sebelum publikasi."
        ),
    })
    entries = [(col, text) for col, value in enumerate(steps, 1) if (text := strip(value))]
    insert_batch(conn, s.workflow_step, [
        {"workflow_id": wid, "sequence": col, "name": text} for col, text in entries
    ])
    insert_batch(conn, s.source_reference, [
        reference_values("workflow", sheet.title, col, text, {"source": "Baris 3", "column": col})
        for col, text in entries
    ])
    return {"source_entries": len(entries), "workflow_id": wid, "published": False}


def ingest_workload(conn, book, _):
    sheet = book.worksheets[0]
    data = list(sheet.iter_rows(min_row=2, values_only=True))
    orders = set()
    count = 0
    customers, ambiguous = customer_index(conn)
    for index, r in enumerate(data, 2):
        if not nonempty(r):
            continue
        _, name, number, customer, work, porto, sub, month, year, team, sample, hours, sample2, fte = r
        if not all((name, number, customer, work, porto, sub, month, year)):
            raise ValueError(f"Identitas workload tidak lengkap pada baris {index}.")
        load_customers(conn, customers, ambiguous, [customer])
        cid = customers[digest_json(normalized(customer))]
        prior = conn.execute(select(s.order).where(s.order.c.erp_no == str(number))).mappings().first()
        pid, sid = service_id(conn, porto, sub)
        if prior and (prior["customer_id"], prior["portfolio_id"], prior["service_id"]) != (cid, pid, sid):
            raise ValueError(f"Relasi order existing berbeda dari workbook Workload pada baris {index}.")
        oid = prior["id"] if prior else None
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
    training_records = {}
    references = []
    employees = dict(conn.execute(select(s.employee.c.npp, s.employee.c.id)).all())
    new_employees = {}
    for sheet in book.worksheets:
        category = sheet.title
        for idx, row in enumerate(sheet.iter_rows(values_only=True), 1):
            if not nonempty(row):
                continue
            if row[0]:
                category = str(row[0])
            if sheet.max_column != 11:
                references.append(reference_values("competency", sheet.title, idx, category, list(row)))
                count["other_reference_rows"] += 1
                continue
            if not isinstance(row[1], int):
                continue
            _, _, unit, period, identity, training, trained_on, issuer, status, updated, *_ = row
            references.append(reference_values("competency", sheet.title, idx, "Catatan pelatihan", list(row)))
            count["source_training_rows"] += 1
            match = re.fullmatch(r" *(\d+)\s*-\s*(.+)", str(identity))
            if not match:
                count["unmatched_person"] += 1
                continue
            npp, name = match.groups()
            if npp not in employees:
                new_employees.setdefault(npp, {"npp": npp, "name": name.strip(), "unit": unit})
            if not training:
                count["training_name_missing"] += 1
                continue
            issued_on = date_source(trained_on) if trained_on else None
            identity_key = (npp, period, normalized(category), normalized(training), issued_on, normalized(issuer or ""))
            stamp = updated if isinstance(updated, datetime) else datetime.min
            data = {
                "name": training, "category": category,
                "issuer": issuer, "issued_on": issued_on,
                "source_status": status, "source_key": digest_json([sheet.title, idx]),
            }
            prior = training_records.get(identity_key)
            if prior:
                count["training_duplicate_versions"] += 1
                if stamp == prior[0] and status != prior[1]["source_status"]:
                    raise ValueError(f"Status pelatihan bertentangan pada timestamp yang sama: {sheet.title}, baris {idx}.")
            if not prior or stamp > prior[0]:
                training_records[identity_key] = (stamp, data)
    insert_batch(conn, s.source_reference, references)
    if new_employees:
        inserted = conn.execute(
            s.employee.insert().returning(s.employee.c.npp, s.employee.c.id), list(new_employees.values())
        )
        employees.update(dict(inserted.all()))
        count["personnel"] = len(new_employees)
    existing = {
        (r.employee_id, normalized(r.category or ""), normalized(r.name), r.issued_on, normalized(r.issuer or ""))
        for r in conn.execute(select(s.competency.c.employee_id, s.competency.c.category, s.competency.c.name,
                                     s.competency.c.issued_on, s.competency.c.issuer))
    }
    records = []
    for identity, (_, data) in training_records.items():
        employee_id = employees[identity[0]]
        key = (employee_id, normalized(data["category"]), normalized(data["name"]),
               data["issued_on"], normalized(data["issuer"] or ""))
        if key in existing:
            count["training_existing"] += 1
            continue
        records.append(dict(data, employee_id=employee_id))
        count["training_records"] += 1
    insert_batch(conn, s.competency, records)
    return dict(count)


def ingest_requirements(conn, book, _):
    references = []
    for sheet in book.worksheets:
        for index, row in enumerate(sheet.iter_rows(min_row=2, values_only=True), 2):
            if len(row) >= 9 and row[1]:
                fields = ("group", "menu", "display", "filters", "actions", "business_logic", "output", "tables", "roles")
                references.append(reference_values("requirements", sheet.title, index, row[1], dict(zip(fields, row))))
    insert_batch(conn, s.source_reference, references)
    return {"menus": len(references)}


INGEST = {
    "revenue": ingest_revenue, "workflow": ingest_workflow, "workload": ingest_workload,
    "competency": ingest_competency, "requirements": ingest_requirements,
}


def locate(folder, dataset):
    options = [folder / name for name in FILES[dataset] if (folder / name).is_file()]
    if len(options) != 1:
        raise ValueError(f"Dataset {dataset} memerlukan satu file sumber. Ditemukan {len(options)} kandidat.")
    return options[0]


def may_import(*, browser=False):
    cfg = settings()
    local_demo_upload = browser and cfg.local_database and not cfg.production and flag("ONWRD_BROWSER_DEMO_IMPORT")
    if cfg.demo and not local_demo_upload:
        fail("Impor data internal hanya tersedia pada dataset utama.", 409)
    if not cfg.local_database and not cfg.allow_remote_import:
        fail("Impor ke database jaringan memerlukan persetujuan transfer dan ONWRD_ALLOW_REMOTE_IMPORT=true.", 403)


def workbook_bytes(path):
    if path.stat().st_size > 64 * 1024 * 1024:
        raise ValueError("Ukuran workbook melampaui batas impor lokal.")
    return path.read_bytes()


def ingest_on(conn, path, dataset, raw, handler=None):
    checksum = hashlib.sha256(raw).hexdigest()
    existing = conn.execute(select(s.imports).where(s.imports.c.dataset == dataset)).mappings().first()
    if existing:
        if existing["sha256"] != checksum:
            raise ValueError(f"Versi sumber {dataset} berubah. Rekonsiliasi penggantian diperlukan sebelum impor ulang.")
        return dict(existing["summary"], state="already_imported")
    book = open_xlsx(raw, formulas=dataset == "competency")
    try:
        run = new_id(conn, s.imports, {
            "dataset": dataset, "filename": path.name, "sha256": checksum, "summary": {},
        })
        report = (handler or INGEST[dataset])(conn, book, run)
        conn.execute(s.imports.update().where(s.imports.c.id == run).values(summary=as_json(report)))
        log(conn, "local-import", "import", dataset, run, detail=report)
        return dict(as_json(report), state="imported")
    finally:
        book.close()


def ingest(path: Path, dataset: str, preview=False):
    may_import()
    raw = workbook_bytes(path)
    with transaction() as conn:
        if conn.dialect.name == "postgresql":
            conn.exec_driver_sql("SELECT pg_advisory_xact_lock(78202331)")
        if not preview:
            return ingest_on(conn, path, dataset, raw)
        trial = conn.begin_nested()
        result = ingest_on(conn, path, dataset, raw)
        trial.rollback()
        if result["state"] == "imported":
            result["state"] = "preview"
        return result
