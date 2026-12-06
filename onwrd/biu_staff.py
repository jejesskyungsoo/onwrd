"""Import the verified Semarang BIU roster, LMS records, and workbook FTE evidence."""

from collections import Counter, defaultdict
from contextlib import ExitStack
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import re
from xml.etree import ElementTree
from zipfile import ZipFile

from openpyxl import load_workbook
from sqlalchemy import select

from . import schema as s
from .biu import SEMARANG, STAFF_FTE_DATASET, TKDN_SERVICE
from .biu_import import exact_person
from .common import local_today, log, new_id
from .imports import digest_json

BIU = "Bidang Inspeksi Umum Cabang Semarang"
ROSTER = "ORGANIK"
COMPOSITION = "REGULER"
LMS = "Pelatihan LMS 2026"
FTE_ROWS = "Sheet1"
FTE_TOTALS = "template output yg diharapkan"
PORTFOLIOS = {
    "perdagangan industri kelautan": "PIK",
    "komoditi solusi perdagangan": "KSP",
    "batubara": "BTBR",
    "mineral": "MIN",
    "layanan sektor industri": "LSI",
}
PRECISION = Decimal("0.000001")
MINUTES_PER_DAY = Decimal(480)
EMPLOYMENT_MONTHS = {name: month for month, name in enumerate(
    "januari februari maret april mei juni juli agustus september oktober november desember".split(), 1
)}


@dataclass(frozen=True)
class StaffBundle:
    filename: str
    fingerprint: str
    members: dict
    workload: list
    training: list
    summary: dict


def label(value):
    return " ".join(str(value).split()) if value is not None else ""


def require_headers(sheet, row, expected):
    cells = next(sheet.iter_rows(min_row=row, max_row=row, max_col=max(expected) + 1, values_only=True))
    if any(exact_person(cells[index]) != exact_person(name) for index, name in expected.items()):
        raise ValueError(f"Kolom sumber berubah pada sheet {sheet.title}, baris {row}.")


def roster_data(organik, composition):
    require_headers(organik, 1, {1: "Employee Name", 2: "NPP", 7: "Organization Name", 10: "Jabatan",
                                 13: "Portofolio", 14: "Sub Portofolio"})
    require_headers(composition, 1, {0: "Tahun", 1: "Bulan", 4: "NPP", 15: "Organization Name",
                                     18: "Jabatan", 21: "Portofolio", 22: "Sub Portofolio"})
    composition_latest = {}
    for cells in composition.iter_rows(min_row=2, max_col=23, values_only=True):
        year, month = cells[0], EMPLOYMENT_MONTHS.get(label(cells[1]).casefold())
        npp = label(cells[4])
        if not npp or type(year) is not int or not month:
            continue
        key = (year, month)
        if npp not in composition_latest or composition_latest[npp][0] < key:
            composition_latest[npp] = (key, cells)

    members = {}
    matched_composition = 0
    for index, cells in enumerate(organik.iter_rows(min_row=2, max_col=15, values_only=True), 2):
        if exact_person(cells[7]) != exact_person(BIU):
            continue
        npp, name = label(cells[2]), label(cells[1])
        if not (npp and name) or npp in members:
            raise ValueError(f"Identitas pegawai BIU kosong atau berulang pada ORGANIK baris {index}.")
        old = composition_latest.get(npp)
        corroborated = bool(old and exact_person(old[1][15]) == exact_person(BIU)
                            and exact_person(old[1][3]) == exact_person(name))
        matched_composition += corroborated
        position, portfolio, service = (label(cells[i]) for i in (10, 13, 14))
        if corroborated:
            position, portfolio, service = (current or label(old[1][index])
                                           for current, index in zip((position, portfolio, service), (18, 21, 22)))
        members[npp] = {"name": name, "position": position or None, "staff_portfolio": portfolio or None,
                        "service_area": service or None}
    if not members:
        raise ValueError("Sheet ORGANIK tidak mencatat pegawai Bidang Inspeksi Umum Cabang Semarang.")
    return members, matched_composition


def date_value(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(label(value))
    except ValueError:
        return None


def training_data(sheet, members):
    require_headers(sheet, 1, {0: "NPP", 6: "NAMA EVENT", 9: "VENDOR", 12: "TANGGAL MULAI PELATIHAN",
                              13: "TANGGAL SELESAI PELATIHAN", 20: "STATUS SERTIFIKAT"})
    results = {}
    rejected = 0
    today = local_today()
    for row, cells in enumerate(sheet.iter_rows(min_row=2, max_col=21, values_only=True), 2):
        npp = label(cells[0])
        if npp not in members:
            continue
        title, vendor, certificate = (label(cells[i]) for i in (6, 9, 20))
        start, end = (date_value(cells[i]) for i in (12, 13))
        if not title or not start or (end and end < start) or (cells[13] and end is None):
            rejected += 1
            continue
        status = "selesai" if certificate.casefold() == "sudah" and end and end <= today else "tercatat"
        key = (npp, exact_person(title), start)
        results.setdefault(key, {"title": title, "start_on": start, "end_on": end, "status": status,
                                 "provider": vendor or None, "source_ref": f"{LMS}!{row}",
                                 "evidence": f"LMS · status sertifikat: {certificate or 'belum tersedia'}"})
    return list(results.items()), rejected


def order_numbers(value):
    tokens = [item.strip() for item in label(value).split(";")]
    return tuple(sorted(set(tokens))) if all(re.fullmatch(r"[0-9]{14}", token) for token in tokens) else ()


def decimal_value(value):
    if isinstance(value, bool) or value in (None, ""):
        return None
    try:
        val = Decimal(str(value))
    except InvalidOperation:
        return None
    return val if val.is_finite() else None


def workbook_capacity(raw):
    capacities = set()
    with ZipFile(BytesIO(raw)) as archive:
        for entry in archive.namelist():
            if not re.fullmatch(r"xl/externalLinks/externalLink\d+\.xml", entry):
                continue
            document = ElementTree.fromstring(archive.read(entry))
            names = [node.get("val") for node in document.findall(".//{*}sheetNames/{*}sheetName")]
            if "Asumsi" not in names:
                continue
            for data in document.findall(".//{*}sheetData"):
                if data.get("sheetId") != str(names.index("Asumsi")):
                    continue
                for cell in data.findall(".//{*}cell"):
                    if cell.get("r") == "C11" and (value := decimal_value(cell.findtext("{*}v"))) and value > 0:
                        capacities.add(value)
    return next(iter(capacities)) if len(capacities) == 1 else None


def observations(sheet, template, members, capacity):
    require_headers(sheet, 2, {1: "Nama Personil", 3: "Nama Produk", 4: "ID Order", 5: "Bulan (awal)",
                               7: "Jenis Pekerjaan"})
    require_headers(template, 2, {1: "Nama Personil / PIC", 2: "No Order", 4: "Nama Pekerjaan", 7: "Bulan",
                                  8: "Tahun", 10: "Jumlah Unit", 11: "Waktu per Unit (menit)",
                                  12: "Total Waktu (menit)", 13: "FTE"})
    names = defaultdict(set)
    for npp, member in members.items():
        names[exact_person(member["name"])].add(npp)
    raw_count = outside = duplicates = 0
    accepted = {}
    for index, cells in enumerate(sheet.iter_rows(min_row=3, max_col=8, values_only=True), 3):
        if not cells[1] or not cells[4]:
            continue
        raw_count += 1
        matching = names[exact_person(cells[1])]
        if len(matching) != 1:
            outside += 1
            continue
        npp = next(iter(matching))
        month = date_value(cells[5])
        month = month.replace(day=1) if month else None
        orders, description = order_numbers(cells[4]), label(cells[3])
        key = (npp, orders or label(cells[4]).casefold(), month, exact_person(description))
        if key in accepted:
            duplicates += 1
            continue
        accepted[key] = dict(npp=npp, source_row=index, source_person=label(cells[1]), month=month,
                             source_orders="; ".join(orders) or label(cells[4]), work=description or None,
                             work_type=label(cells[7]) or None)
    measured = {}
    unmatched_templates = invalid_templates = 0
    conflicts = set()
    for cells in template.iter_rows(min_row=3, max_col=14, values_only=True):
        members_by_name = names[exact_person(cells[1])]
        if len(members_by_name) != 1 or not cells[2]:
            continue
        orders = order_numbers(cells[2])
        try:
            month = date(int(cells[8]), int(cells[7]), 1)
        except (TypeError, ValueError, OverflowError):
            invalid_templates += 1
            continue
        key = (next(iter(members_by_name)), orders, month, exact_person(cells[4]))
        if key not in accepted:
            unmatched_templates += 1
            continue
        quantity, rate, minutes, fte = (decimal_value(cells[i]) for i in range(10, 14))
        if (exact_person(cells[5]) != "tkdn" or exact_person(cells[9]) != "produk" or
                any(value is None for value in (quantity, rate, minutes, fte, capacity)) or
                min(quantity, rate, minutes, fte) < 0 or abs(minutes - quantity * rate) > Decimal("0.01") or
                abs(fte - minutes / capacity) > PRECISION):
            invalid_templates += 1
            continue
        record = (quantity, minutes)
        if key in measured and measured[key] != record:
            conflicts.add(key)
        measured[key] = record
    accepted_minutes = Decimal(0)
    for key, row in accepted.items():
        row["basis"] = "belum tersedia"
        if key not in measured or key in conflicts:
            continue
        quantity, minutes = measured[key]
        accepted_minutes += minutes
        row.update(basis="workbook", quantity=quantity, hours=(minutes / 60).quantize(PRECISION),
                   person_days=(minutes / MINUTES_PER_DAY).quantize(PRECISION),
                   effective_days=(capacity / MINUTES_PER_DAY).quantize(PRECISION),
                   fte=(minutes / capacity).quantize(PRECISION))
    result = list(accepted.values())
    people_orders = {(item["npp"], order) for item in result for order in order_numbers(item["source_orders"])}
    return result, {
        "fte_source_rows": raw_count, "fte_outside_or_unverified": outside, "fte_duplicate_rows": duplicates,
        "fte_accepted_rows": len(result), "fte_people": len({item["npp"] for item in result}),
        "fte_rows_with_minutes": len(measured) - len(conflicts), "fte_minutes": str(accepted_minutes),
        "fte_monthly_capacity_minutes": str(capacity) if capacity else None,
        "template_unmatched_rows": unmatched_templates, "template_invalid_rows": invalid_templates,
        "template_conflicting_keys": len(conflicts), "fte_undated_rows": sum(row["month"] is None for row in result),
        "workload_person_orders": len(people_orders), "workload_distinct_orders": len({order for _, order in people_orders}),
    }


def read_staff_bundle(fte_path, organik_path, composition_path):
    fte_path, organik_path, composition_path = (Path(p) for p in (fte_path, organik_path, composition_path))
    raw = [p.read_bytes() for p in (fte_path, organik_path, composition_path)]
    checksum = digest_json([sha256(item).hexdigest() for item in raw])
    with ExitStack() as stack:
        books = [load_workbook(BytesIO(item), read_only=True, data_only=True, keep_links=False) for item in raw]
        for book in books:
            stack.callback(book.close)
        fte, organik, composition = books
        members, matched = roster_data(organik[ROSTER], composition[COMPOSITION])
        training, rejected = training_data(organik[LMS], members)
        workload, summary = observations(fte[FTE_ROWS], fte[FTE_TOTALS], members, workbook_capacity(raw[0]))
    summary.update(roster=len(members), roster_confirmed_in_composition=matched,
                   job_titles=dict(Counter(row["position"] or "Belum tercatat" for row in members.values())),
                   service_categories=dict(Counter(row["service_area"] or "Belum tercatat" for row in members.values())),
                   source_portfolios=dict(Counter(row["staff_portfolio"] or "Belum tercatat" for row in members.values())),
                   training_rows=len(training), training_rejected=rejected,
                   training_certificates_recorded=sum(row["status"] == "selesai" for _, row in training),
                   inputs={"roster": organik_path.name, "composition": composition_path.name, "workload": fte_path.name})
    return StaffBundle(fte_path.name, checksum, members, workload, training, summary)


def apply_roster(conn, members, stats):
    e, u, p = s.employee.c, s.unit.c, s.portfolio.c
    semarang = conn.scalar(select(u.id).where(u.name == SEMARANG, u.archived.is_(False)))
    if not semarang:
        raise ValueError("Master unit Cabang Semarang belum tersedia.")
    ports = dict(conn.execute(select(p.code, p.id)).all())
    existing = conn.execute(select(s.employee)).mappings().all()
    by_npp, by_name = defaultdict(list), defaultdict(list)
    for item in existing:
        if item["npp"]:
            by_npp[item["npp"]].append(item)
        by_name[exact_person(item["name"])].append(item)
    staff_ids = {}
    counts = Counter()
    for npp, item in members.items():
        possible = by_npp[npp] or by_name[exact_person(item["name"])]
        if len(possible) > 1 or (possible and (possible[0]["archived"] or possible[0]["npp"] not in (npp, None, ""))):
            raise ValueError("Ada identitas pegawai BIU yang bertabrakan dengan master existing.")
        current = possible[0] if possible else None
        # The HR label remains available even when the application has no verified portfolio mapping.
        code = PORTFOLIOS.get(exact_person(item["staff_portfolio"]))
        changes = dict(item, npp=npp, unit=BIU, unit_id=semarang, biu_roster=True)
        if code in ports:
            changes["portfolio_id"] = ports[code]
        elif exact_person(item["staff_portfolio"]) == "non portofolio":
            changes["portfolio_id"] = None
        if current is None:
            staff_ids[npp] = new_id(conn, s.employee, changes)
            counts["inserted"] += 1
        else:
            staff_ids[npp] = current["id"]
            revised = {k: v for k, v in changes.items() if current[k] != v}
            if revised:
                updated = conn.execute(s.employee.update().where(
                    e.id == current["id"], e.version == current["version"],
                ).values(**revised, version=e.version + 1))
                if updated.rowcount != 1:
                    raise ValueError("Master personel berubah selama proses impor.")
            counts["updated" if revised else "unchanged"] += 1
    if len(set(staff_ids.values())) != len(members):
        raise ValueError("Dua baris roster mengacu ke satu pegawai ONWRD.")
    result = conn.execute(s.employee.update().where(
        e.biu_roster.is_(True), e.id.not_in(staff_ids.values()),
    ).values(biu_roster=False, version=e.version + 1))
    stats.update(employees_inserted=counts["inserted"], employees_updated=counts["updated"],
                 employees_unchanged=counts["unchanged"], roster_markers_expired=result.rowcount)
    return staff_ids


def apply_training(conn, evidence, staff_ids):
    c = s.training.c
    keys = {(person, exact_person(title), start)
            for person, title, start in conn.execute(select(c.employee_id, c.title, c.start_on)
                                                     .where(c.employee_id.in_(staff_ids.values())))}
    inserted = []
    for (npp, title, start), record in evidence:
        person = staff_ids[npp]
        key = (person, title, start)
        if key not in keys:
            inserted.append(dict(record, employee_id=person, created_by="import-biu-staff", updated_by="import-biu-staff"))
            keys.add(key)
    if inserted:
        conn.execute(s.training.insert(), inserted)
    return len(inserted)


def apply_observations(conn, workload, staff_ids, run, checksum, stats):
    o, service, unit = s.order.c, s.service.c, s.unit.c
    erps = {erp for row in workload for erp in order_numbers(row["source_orders"])}
    keys = defaultdict(list)
    query = select(o.erp_no, o.id).select_from(
        s.order.join(s.service, o.service_id == service.id).join(s.unit, o.unit_id == unit.id)
    ).where(o.archived.is_(False), o.erp_no.in_(erps), service.code.in_((TKDN_SERVICE, "TKDN")), unit.name == SEMARANG)
    for erp, oid in conn.execute(query):
        keys[erp].append(oid)
    obs = []
    pending = {}
    for source in workload:
        row = dict(source)
        staff = staff_ids[row.pop("npp")]
        key = digest_json([checksum, FTE_ROWS, row["source_row"]])
        pending[key] = {keys[number][0] for number in order_numbers(row["source_orders"]) if len(keys[number]) == 1}
        obs.append(dict(row, source_key=key, import_id=run, employee_id=staff))
    links = []
    if obs:
        # Give optional numeric fields explicit values so executemany keeps a consistent column set.
        for row in obs:
            for column in ("quantity", "hours", "person_days", "effective_days", "fte"):
                row.setdefault(column, None)
        inserted = conn.execute(s.fte_observation.insert().returning(
            s.fte_observation.c.id, s.fte_observation.c.source_key,
        ), obs)
        links = [{"observation_id": ident, "order_id": oid} for ident, key in inserted for oid in sorted(pending[key])]
    if links:
        conn.execute(s.fte_order_link.insert(), links)
    stats.update(fte_inserted=len(obs), fte_order_links=len(links),
                 onwrd_distinct_orders=len({row["order_id"] for row in links}),
                 source_order_numbers_without_link=sum(len(keys[erp]) != 1 for erp in erps))


def apply_staff_bundle(conn, bundle):
    if conn.dialect.name == "postgresql":
        conn.exec_driver_sql("SELECT pg_advisory_xact_lock(78202395)")
    imp = s.imports.c
    old = conn.execute(select(imp.id, imp.summary).where(
        imp.dataset == STAFF_FTE_DATASET, imp.sha256 == bundle.fingerprint,
    )).mappings().first()
    if old:
        return dict(old["summary"], already_imported=True, import_id=old["id"])
    stats = dict(bundle.summary)
    run = new_id(conn, s.imports, {"dataset": STAFF_FTE_DATASET, "filename": bundle.filename,
                                    "sha256": bundle.fingerprint, "summary": {}})
    staff_ids = apply_roster(conn, bundle.members, stats)
    stats["training_inserted"] = apply_training(conn, bundle.training, staff_ids)
    apply_observations(conn, bundle.workload, staff_ids, run, bundle.fingerprint, stats)
    conn.execute(s.imports.update().where(imp.id == run).values(summary=stats))
    log(conn, "import-biu-staff", "import", "import_runs", run, detail={"dataset": STAFF_FTE_DATASET, "rows": stats})
    return dict(stats, already_imported=False, import_id=run)
