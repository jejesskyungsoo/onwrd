"""Reconcile ONWRD's existing ledger with the Semarang BIU consolidation."""

from collections import Counter, defaultdict
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
import re

from openpyxl import load_workbook
from sqlalchemy import func, literal, select, update

from . import schema as s
from .biu import PORTFOLIO_SEGMENTS, SEMARANG, TKDN_PAIR, TKDN_SERVICE, standard_workflow
from .common import new_id
from .imports import customer_index, digest_json, insert_batch, load_customers, normalized, reference_values

DATASET = "biu-consolidation"
BILLING_TYPES = {"INVOICE", "CM-INVOICE"}
KEY = re.compile(r"[0-9]{10,16}")
SPH = re.compile(r"(?i)(?:REV[-. ]*)?[0-9]+(?:[-.][0-9]+)*/SMG-[IVXL]+/PDO/20[0-9]{2}")
EXPECTED_SHEETS = {
    "workload", "Sheet2", "REKAP ANALISIS", "LOG VALIDASI", "Parameter FTE",
    "Sheet1", "Input Hari", "FTE per Orang", "Standar & Kebutuhan",
}


def text(value):
    return " ".join(str(value).split()) if value is not None else ""


def digits(value, width=None):
    if type(value) is float and value.is_integer():
        value = int(value)
    value = text(value)
    return value.zfill(width) if width and value.isascii() and value.isdigit() else value


def number(value):
    if type(value) not in (int, float, Decimal):
        return None
    amount = Decimal(str(value))
    return amount if amount.is_finite() else None


def day(value):
    return value.date() if isinstance(value, datetime) else (value if isinstance(value, date) else None)


def account_pair(code):
    parts = code.split("-")
    if len(parts) > 7:
        segment = (digits(parts[6], 2), digits(parts[7], 3))
        return segment if segment[0] in PORTFOLIO_SEGMENTS else None
    return None


def portfolio_name(value):
    return {"PIK": "11", "LSI": "12", "MINERAL": "16", "BATUBARA": "17", "KSP": "19"}.get(text(value).upper())


def coa_services(raw):
    book = load_workbook(BytesIO(raw), read_only=True, data_only=True, keep_links=False)
    try:
        labels = {}
        segment = ""
        for row in book["SEG 7-8"].iter_rows(min_row=13, max_col=8, values_only=True):
            if text(row[4]):
                segment = digits(row[4], 2)
            sub = digits(row[5], 3)
            if segment in PORTFOLIO_SEGMENTS and re.fullmatch(r"\d{3}", sub):
                label = text(row[7])
                labels[segment, sub] = label if label and label != "-" else "Kode historis " + sub
        segment = None
        for row in book["SEG 8"].iter_rows(min_row=8, max_col=7, values_only=True):
            if text(row[0]):
                segment = portfolio_name(row[0])
            sub = digits(row[1], 3)
            if segment and re.fullmatch(r"\d{3}", sub) and text(row[2]):
                labels[segment, sub] = text(row[2])
        if TKDN_PAIR not in labels or {pair[0] for pair in labels} != set(PORTFOLIO_SEGMENTS):
            raise ValueError("COA tidak memetakan kelima portofolio BIU dan subportofolio TKDN.")
        return labels
    finally:
        book.close()


def chart_of_accounts(conn, labels, coa_name, stats):
    port_id = dict(conn.execute(select(s.portfolio.c.code, s.portfolio.c.id)).all())
    services = dict(conn.execute(select(s.service.c.code, s.service.c.id)).all())
    service_ids = {}
    for (segment, sub), label in sorted(labels.items()):
        portfolio = PORTFOLIO_SEGMENTS[segment]
        pair = (segment, sub)
        code = TKDN_SERVICE if pair == TKDN_PAIR else f"{portfolio}-{sub}"
        if code not in services:
            services[code] = new_id(conn, s.service, {
                "portfolio_id": port_id[portfolio], "name": "TKDN" if pair == TKDN_PAIR else label,
                "code": code, "requires_application": pair == TKDN_PAIR,
                "description": f"Subportofolio {segment}/{sub} menurut {coa_name}, SEG 7-8 dan SEG 8.",
            })
            stats["service_inserted"] += 1
        service_ids[pair] = services[code]
    ledger = s.ledger.c
    keys = conn.execute(select(ledger.account_code, ledger.kind).where(ledger.unit == SEMARANG).distinct()).all()
    current = {(r.account_code, r.source_type): r for r in conn.execute(select(s.account))}
    records = []
    for account, kind in keys:
        pair = account_pair(account)
        if pair not in labels:
            continue
        value = port_id[PORTFOLIO_SEGMENTS[pair[0]]]
        previous = current.get((account, kind))
        if previous:
            if previous.portfolio_id != value or previous.archived:
                stats["account_mapping_conflict"] += 1
            continue
        records.append({
            "account_code": account, "source_type": kind, "portfolio_id": value,
            "recognized_revenue": kind in BILLING_TYPES,
            "evidence": f"{coa_name} SEG 7-8 / SEG 8; klasifikasi ledger historis ONWRD",
        })
    insert_batch(conn, s.account, records)
    stats["account_mappings_inserted"] = len(records)
    return service_ids, port_id


def ledger_profile(conn, labels):
    l = s.ledger.c
    rows = conn.execute(select(
        l.order_no, l.account_code, l.customer_id, func.min(l.invoice_on),
    ).where(
        l.unit == SEMARANG, l.order_no.is_not(None), l.customer_id.is_not(None),
    ).group_by(l.order_no, l.account_code, l.customer_id))
    results = {}
    for order_no, account, customer_id, first_day in rows:
        if not KEY.fullmatch(order_no):
            continue
        record = results.setdefault(order_no, {"pairs": set(), "customers": set(), "first_day": first_day})
        # None is retained to flag an ERP number spanning BIU and a different portfolio.
        pair = account_pair(account)
        record["pairs"].add(pair if pair in labels else None)
        record["customers"].add(customer_id)
        record["first_day"] = min(record["first_day"], first_day)
    return results


def seed_open_stages(conn, order_ids):
    # Historical ERP evidence proves the opening only. Other steps can be activated on the order.
    o, step, stage = s.order.c, s.workflow_step.c, s.stage.c
    ids = sorted(set(order_ids))
    for offset in range(0, len(ids), 1000):
        query = select(
            o.id, step.id, step.name, step.sequence, o.pic_id, step.optional,
            literal("selesai"), o.received_on, literal("Nomor order ERP tersedia pada sumber"),
        ).select_from(s.order.join(s.workflow_step, o.workflow_id == step.workflow_id)).where(
            o.id.in_(ids[offset:offset + 1000]), step.milestone == "open_order", step.archived.is_(False),
            ~select(stage.id).where(stage.order_id == o.id, stage.step_id == step.id).exists(),
        )
        conn.execute(s.stage.insert().from_select(
            ("order_id", "step_id", "name", "sequence", "pic_id", "optional", "status", "completed_on", "evidence"),
            query,
        ))


def order_and_prospect_data(conn, book, service_ids, port_ids, labels, stats):
    profile = ledger_profile(conn, labels)
    customer_names = dict(conn.execute(select(s.customer.c.id, s.customer.c.name)).all())
    semarang_id = conn.scalar(select(s.unit.c.id).where(s.unit.c.code == "SEMARANG"))
    existing = {r["erp_no"]: r for r in conn.execute(select(s.order).where(s.order.c.erp_no.is_not(None))).mappings()}
    known_tkdn = {order: r for order, r in existing.items()
                  if r["portfolio_id"] == port_ids["PIK"] and r["service_id"] == service_ids[TKDN_PAIR]
                  and not r["archived"]}
    prospects = {}
    references = []
    eligible = {}
    duplicate_orders = set()
    orders_with_sph = defaultdict(set)
    for index, r in enumerate(book["Sheet2"].iter_rows(min_row=2, max_col=34, values_only=True), 2):
        customer, title, sph, oid = text(r[1]), text(r[4]), text(r[5]), digits(r[15])
        pair = (digits(r[2], 2), digits(r[3], 3))
        note = text(r[30])
        stats["order_sheet_rows"] += 1
        if pair not in labels:
            if pair[0] not in PORTFOLIO_SEGMENTS and pair[0]:
                stats["order_rows_outside_biu"] += 1
                continue
            if not pair[0] and customer and title:
                references.append(reference_values(DATASET, "Sheet2", index, "Rekap tanpa nomor ERP", {
                    "customer": customer, "project": title, "sph": sph or None, "portfolio": "PIK",
                    "amount": number(r[7]), "notes": note,
                }))
                if SPH.fullmatch(sph) and "belum ada invoice di ledger" in note.lower():
                    prospects.setdefault(sph.upper(), (index, customer, title, number(r[7])))
                stats["order_rows_without_classification"] += 1
                continue
            stats["order_rows_unknown_service"] += 1
            continue
        if not KEY.fullmatch(oid) or oid not in profile:
            stats["order_rows_without_verified_erp"] += 1
            continue
        observed = profile[oid]
        if pair not in observed["pairs"] or any(k is None or k[0] != pair[0] for k in observed["pairs"]):
            stats["order_rows_portfolio_conflict"] += 1
            continue
        if pair[0] == "11" and TKDN_PAIR in observed["pairs"] and len(observed["pairs"]) > 1:
            stats["order_rows_mixed_tkdn"] += 1
            continue
        matches = [ident for ident in observed["customers"] if normalized(customer_names[ident]) == normalized(customer)]
        if len(matches) != 1:
            stats["order_rows_customer_conflict"] += 1
            continue
        quote = sph.upper() if SPH.fullmatch(sph) else None
        if quote:
            orders_with_sph[quote].add(oid)
        if oid in eligible:
            duplicate_orders.add(oid)
            continue
        eligible[oid] = {
            "erp_no": oid, "customer_id": matches[0], "service_id": service_ids[pair],
            "portfolio_id": port_ids[PORTFOLIO_SEGMENTS[pair[0]]], "title": (title or labels[pair])[:255],
            "received_on": day(r[18]), "source_seen_on": observed["first_day"],
            "quotation_no": quote, "contract_value": number(r[7]) if number(r[7]) is not None and number(r[7]) >= 0 else None,
            "source_origin": "Konsolidasi BIU · Sheet2", "unit_id": semarang_id,
            "notes": f"Sheet2 baris {index}. Kode COA {pair[0]}/{pair[1]}.",
        }
    stats["order_rows_duplicate_erp"] = len(duplicate_orders)
    for oid in duplicate_orders:
        eligible.pop(oid, None)
    attached = {}
    to_insert = []
    workflows = {sid: standard_workflow(conn, sid) for sid in sorted({r["service_id"] for r in eligible.values()})}
    for oid, row in eligible.items():
        stats["order_verified_" + str(next(k for k, v in port_ids.items() if v == row["portfolio_id"]))] += 1
        row["workflow_id"] = workflows[row["service_id"]]
        if oid not in existing:
            to_insert.append(row)
            continue
        prior = existing[oid]
        if (prior["archived"] or prior["unit_id"] not in (None, semarang_id)
                or any(prior[k] != row[k] for k in ("portfolio_id", "service_id", "customer_id"))):
            stats["existing_order_conflict"] += 1
            continue
        fields = ("source_seen_on", "quotation_no", "contract_value", "received_on", "workflow_id", "unit_id")
        fill = {name: row[name] for name in fields if prior[name] is None and row[name] is not None}
        if fill:
            conn.execute(update(s.order).where(s.order.c.id == prior["id"]).values(
                **fill, version=s.order.c.version + 1,
            ))
            stats["existing_order_enriched"] += 1
        attached[oid] = prior["id"]
    if to_insert:
        rows = conn.execute(s.order.insert().returning(s.order.c.erp_no, s.order.c.id), to_insert)
        attached.update(dict(rows.all()))
    stats["orders_inserted"] = len(to_insert)
    seed_open_stages(conn, attached.values())
    tkdn = {oid: attached[oid] for oid, r in eligible.items()
            if r["service_id"] == service_ids[TKDN_PAIR] and oid in attached}
    tkdn.update({oid: r["id"] for oid, r in known_tkdn.items()})
    basis = known_prospects(conn)
    customers, ambiguous = customer_index(conn)
    missing = [c for sph, (_, c, _, _) in prospects.items()
               if sph not in orders_with_sph and digest_json(normalized(c)) not in ambiguous]
    load_customers(conn, customers, ambiguous, missing)
    new_prospects = []
    for sph, (index, customer, title, amount) in prospects.items():
        key = digest_json(normalized(customer))
        if sph in orders_with_sph or key in ambiguous:
            continue
        identity = (customers[key], service_ids[TKDN_PAIR], normalized(title[:255]))
        if identity in basis:
            continue
        basis.add(identity)
        new_prospects.append({
            "customer_id": customers[key], "service_id": service_ids[TKDN_PAIR],
            "title": title[:255], "amount": amount if amount is not None and amount >= 0 else None,
            "status": "penawaran",
        })
    insert_batch(conn, s.prospect, new_prospects)
    stats["prospects_inserted"] = len(new_prospects)
    return tkdn, references


def known_prospects(conn):
    p = s.prospect.c
    return {(customer, service, normalized(title)) for customer, service, title in conn.execute(
        select(p.customer_id, p.service_id, p.title).where(p.archived.is_(False)),
    )}


def exact_person(value):
    return " ".join(re.findall(r"\w+", text(value).casefold()))


def source_index(sheet, header_rows, maximum):
    entries = {}
    for index, row in enumerate(sheet.iter_rows(min_row=header_rows + 1, max_col=maximum, values_only=True), header_rows + 1):
        value = number(row[0])
        if value is not None and value > 0 and value == value.to_integral_value() and text(row[1]):
            if int(value) in entries:
                raise ValueError(f"Nomor baris sumber berulang pada {sheet.title}, baris {index}.")
            entries[int(value)] = (index, row)
    return entries


def workload_data(conn, book, run_id, orders, stats):
    peers = defaultdict(set)
    for ident, name in conn.execute(select(s.employee.c.id, s.employee.c.name).where(s.employee.c.archived.is_(False))):
        peers[exact_person(name)].add(ident)
    aliases = source_index(book["Sheet1"], 2, 19)
    workload = source_index(book["workload"], 1, 15)
    entered = source_index(book["Input Hari"], 1, 19)
    if set(workload) != set(entered):
        raise ValueError("Nomor baris workload tidak sama dengan Input Hari.")
    caps = {}
    param = book["Parameter FTE"]
    hours_per_day = number(next(param.iter_rows(min_row=5, max_row=5, min_col=3, max_col=3, values_only=True))[0])
    if hours_per_day is None or hours_per_day <= 0:
        raise ValueError("Jam per hari pada Parameter FTE tidak valid.")
    for row in param.iter_rows(min_row=10, max_row=45, max_col=4, values_only=True):
        key, capacity = day(row[0]), number(row[3])
        if key and capacity is not None:
            caps[key] = capacity
    observations = []
    pending_links = {}
    products = {}
    for number_row, (index, input_row) in entered.items():
        _, w = workload[number_row]
        if text(input_row[1]) != text(w[1]) or text(input_row[2]) != text(w[3]) or text(input_row[3]) != text(w[4]):
            raise ValueError(f"Baris Input Hari dan workload tidak cocok pada nomor {number_row}.")
        stats["fte_source_rows"] += 1
        person = text(w[1])
        canonical = aliases.get(number_row)
        if canonical and [text(v) for v in canonical[1][2:5]] == [text(v) for v in input_row[2:5]]:
            person = text(canonical[1][1]) or person
        identities = peers[exact_person(person)] or peers[exact_person(w[1])]
        employee = next(iter(identities)) if len(identities) == 1 else None
        if employee is None:
            stats["fte_person_unmatched_rows"] += 1
        month, work_type = day(input_row[5]), text(input_row[7])
        category = text(input_row[18]).lower()
        basis = category if category in {"aktual", "estimasi"} else "belum tersedia"
        days = number(input_row[12])
        capacity = caps.get(month)
        if days is not None and days < 0:
            raise ValueError(f"Hari-orang negatif pada Input Hari baris {index}.")
        if basis != "belum tersedia" and days is None:
            raise ValueError(f"Dasar hari-orang tanpa nilai pada Input Hari baris {index}.")
        if basis == "aktual":
            actual = sum((number(v) or Decimal(0) for v in input_row[9:12]), Decimal(0))
            if abs(actual - days) > Decimal("0.000001"):
                raise ValueError(f"Hari aktual berbeda dari komponennya pada Input Hari baris {index}.")
        hours = days * hours_per_day if days is not None else None
        fte = days / capacity if days is not None and capacity else None
        for calculated, cached in ((fte, number(input_row[14])), (fte, number(w[13]))):
            if calculated is None and cached is None:
                continue
            if calculated is None or cached is None or abs(calculated - cached) > Decimal("0.000001"):
                raise ValueError(f"FTE berbeda dari sumber pada Input Hari baris {index}.")
        qty = number(w[10])
        source_order = digits(w[2])
        candidates = [token.strip() for token in source_order.split(";")]
        erps = {token for token in candidates if KEY.fullmatch(token) and token in orders}
        if erps:
            stats["fte_rows_linked"] += 1
        if len(erps) > 1:
            stats["fte_rows_shared_across_orders"] += 1
        if not month:
            stats["fte_rows_without_month"] += 1
        if fte is not None:
            stats["fte_rows_calculable"] += 1
        stats["fte_basis_" + basis] += 1
        key = digest_json([DATASET, "Input Hari", number_row])
        pending_links[key] = sorted(orders[erp] for erp in erps)
        observations.append({
            "source_key": key, "import_id": run_id, "source_row": index, "source_person": person[:255],
            "employee_id": employee, "month": month, "source_orders": source_order or None,
            "source_customer": text(w[3])[:255] or None, "work": text(w[4]) or None, "work_type": work_type or None,
            "quantity": qty, "basis": basis, "person_days": days, "effective_days": capacity, "hours": hours, "fte": fte,
        })
        if len(candidates) == len(erps) == 1 and qty == 1 and normalized(text(w[9])) == "produk":
            label = text(w[4])
            if label and len(label) <= 255 and "dll" not in label.lower():
                logical = (orders[next(iter(erps))], normalized(label))
                products.setdefault(logical, {"order_id": logical[0], "name": label})
    if observations:
        returned = conn.execute(
            s.fte_observation.insert().returning(s.fte_observation.c.source_key, s.fte_observation.c.id), observations,
        ).all()
        links = [{"observation_id": ident, "order_id": order} for key, ident in returned for order in pending_links[key]]
        if links:
            conn.execute(s.fte_order_link.insert(), links)
        stats["fte_order_links"] = len(links)
    existing = {(oid, normalized(name)) for oid, name in conn.execute(select(s.product.c.order_id, s.product.c.name))}
    new_products = [row for key, row in products.items() if key not in existing]
    insert_batch(conn, s.product, new_products)
    stats["single_product_scopes_inserted"] = len(new_products)
    return [
        reference_values(DATASET, "Parameter FTE", 5, "Metode FTE TKDN", {
            "hours_per_day": hours_per_day, "source_basis": "asumsi workbook",
            "effective_days": {m.isoformat(): n for m, n in caps.items()},
            "estimates_are_provisional": True,
        }),
    ]


def annual_rkap(conn, report, portfolios, stats):
    required = {(code, year) for code in PORTFOLIO_SEGMENTS.values() for year in (2026, 2027)}
    targets = {(item["portfolio"], item["year"]): Decimal(str(item["amount"])) for item in report["targets"]}
    if len(report["targets"]) != len(required) or targets.keys() != required:
        raise ValueError("RKAP tahunan harus berisi lima portofolio masing-masing untuk 2026 dan 2027.")
    totals = Counter()
    for (code, year), amount in targets.items():
        if not amount.is_finite() or amount < 0:
            raise ValueError("Nilai target RKAP tahunan tidak valid.")
        totals[str(year)] += amount
        t = s.annual_target.c
        prev = conn.execute(select(s.annual_target).where(t.portfolio_id == portfolios[code], t.year == year)).mappings().first()
        if prev:
            if prev["amount"] != amount or prev["archived"]:
                raise ValueError("Target RKAP existing berbeda dari lampiran.")
            continue
        new_id(conn, s.annual_target, {
            "portfolio_id": portfolios[code], "year": year, "amount": amount,
            "source_reference": report["image_name"] + " · RKAP BIU",
        })
        stats["annual_targets_inserted"] += 1
    if totals != {year: Decimal(str(value)) for year, value in report["biu_control_totals"].items()}:
        raise ValueError("Target lima portofolio tidak cocok dengan total BIU pada gambar.")
    return dict(totals)


def ingest_biu(conn, workbook_raw, coa_raw, coa_name, rkap, run_id):
    labels = coa_services(coa_raw)
    book = load_workbook(BytesIO(workbook_raw), read_only=True, data_only=True, keep_links=False)
    try:
        if set(book.sheetnames) != EXPECTED_SHEETS:
            raise ValueError("Struktur workbook konsolidasi berubah.")
        stats = Counter()
        service_ids, port_ids = chart_of_accounts(conn, labels, coa_name, stats)
        orders, references = order_and_prospect_data(conn, book, service_ids, port_ids, labels, stats)
        references.extend(workload_data(conn, book, run_id, orders, stats))
        insert_batch(conn, s.source_reference, references)
        totals = annual_rkap(conn, rkap, port_ids, stats)
        return {"counts": dict(stats), "sheets": list(book.sheetnames), "annual_target_idr": totals,
                "tkdn_references": len(references)}
    finally:
        book.close()
