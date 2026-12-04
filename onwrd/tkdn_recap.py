"""Read-only evidence from the TKDN admin recap, linked by the documented ERP or SPH."""

from collections import Counter, defaultdict
from hashlib import sha256
from io import BytesIO
import re

from openpyxl import load_workbook
from sqlalchemy import select, update

from . import schema as s
from .biu import TKDN_SERVICE
from .biu_import import KEY, SPH, day, digits, exact_person, number, text
from .common import log, new_id
from .imports import digest_json, insert_batch, reference_values

DATASET = "biu-tkdn-admin"
PROJECT_SHEETS = {
    "ON PROCESS REKAP KOMERSIL 2026": (1, 11, 9, 10, 15),
    "REKAP TERBIT KOMERSIL 2026": (1, 11, 9, 10, 14),
    "REKAP KOMERSIL 2025": (1, 11, 9, 10, 14),
    "REKAP KOMERSIL 2024": (1, 9, 7, 8, 12),
    "REKAP KOMERSIL 2023": (2, 9, 7, 8, 12),
    "REKAP PENGAJUAN 2026 YANG SUDAH": (2, 9, 7, 8, 12),
}
PHASES = {"collect data": "Collect Data", "qc": "QC", "reviu": "Reviu", "review": "Reviu",
          "terbit": "Terbit (rekap)", "terbit sertifikat": "Terbit (rekap)", "opening": "Opening",
          "survey": "Survei", "survei": "Survei", "laporan": "Penyusunan laporan"}


def apply_admin_recap(conn, raw, filename):
    checksum = sha256(raw).hexdigest()
    prior = conn.execute(select(s.imports).where(s.imports.c.dataset == DATASET)).mappings().first()
    if prior:
        if prior["sha256"] != checksum:
            raise ValueError("Rekap admin berubah. Cocokkan versi sumber sebelum mengimpor kembali.")
        return dict(prior["summary"], state="already_imported")

    book = load_workbook(BytesIO(raw), read_only=True, data_only=True, keep_links=False)
    try:
        return capture(conn, book, filename, checksum)
    finally:
        book.close()


def capture(conn, book, filename, checksum):
    required = set(PROJECT_SHEETS) | {"DOKUMEN PUSAT", "KURANG BAYAR TKDN", "REKAP DIPA 2024"}
    if not required.issubset(book.sheetnames):
        raise ValueError("Rekap admin kehilangan worksheet yang diperlukan.")
    stage = s.order.c
    rows = conn.execute(select(stage.id, stage.erp_no, stage.quotation_no).join(
        s.service, s.service.c.id == stage.service_id,
    ).where(s.service.c.code == TKDN_SERVICE, stage.archived.is_(False))).all()
    order_by_erp = {r.erp_no: r.id for r in rows}
    order_by_sph = defaultdict(set)
    for r in rows:
        quotation = text(r.quotation_no).upper()
        if SPH.fullmatch(quotation):
            order_by_sph[quotation].add(r.id)

    refs = []
    observed = defaultdict(set)
    norm_refs = set()
    counts = Counter()

    def save(dataset, sheet, row, label, evidence):
        entry = dict(evidence, source_file=filename)
        refs.append(reference_values("biu-tkdn-" + dataset, sheet, row, label, entry))
        counts[dataset] += 1

    for sheet, (header, quote_at, status_at, cert_at, doc_at) in PROJECT_SHEETS.items():
        for index, row in enumerate(book[sheet].iter_rows(
            min_row=header + 1, max_col=max(quote_at, status_at, cert_at, doc_at) + 1, values_only=True,
        ), header + 1):
            quotation = text(row[quote_at]).upper()
            if not SPH.fullmatch(quotation) or not text(row[1]) or not text(row[2]):
                continue
            linked = order_by_sph[quotation]
            order_id = next(iter(linked)) if len(linked) == 1 else None
            status = text(row[status_at])
            qty = number(row[cert_at])
            document = text(row[doc_at])
            evidence = {"order_id": order_id, "sph": quotation, "customer": text(row[1]),
                        "product_scope": text(row[2]), "reported_status": status or None}
            if order_id:
                counts["project_rows_linked"] += 1
                if phase := PHASES.get(status.casefold()):
                    observed[order_id].add((phase, quotation))
            if sheet.startswith("REKAP PENGAJUAN"):
                save("submissions", sheet, index, f"Pengajuan rekap · {quotation}", evidence)
            if phase_is_issued(status) or qty is not None and qty > 0:
                key = ("certificates", quotation, status.casefold(), qty)
                if key not in norm_refs:
                    norm_refs.add(key)
                    save("certificates", sheet, index, f"Penerbitan rekap · {quotation}",
                         dict(evidence, certificate_quantity=qty, certificate_identity="memerlukan nomor dan tanggal"))
            if document:
                key = ("documents", quotation, document.casefold())
                if key not in norm_refs:
                    norm_refs.add(key)
                    save("documents", sheet, index, f"Dokumen rujukan · {quotation}",
                         dict(evidence, reference=document))

    for order_id, positions in observed.items():
        if len(positions) != 1:
            counts["ambiguous_project_positions"] += 1
            continue
        phase, sph = next(iter(positions))
        save("progress", "Status tertaut SPH", order_id, f"{phase} · {sph}",
             {"order_id": order_id, "sph": sph, "phase": phase})

    for i, row in enumerate(book["DOKUMEN PUSAT"].iter_rows(min_row=7, max_col=9, values_only=True), 7):
        erp = digits(row[3])
        if erp not in order_by_erp or "TKDN" not in text(row[2]).upper() or not text(row[6]):
            continue
        save("team", "DOKUMEN PUSAT", i, f"Tim verifikator · {erp}", {
            "order_id": order_by_erp[erp], "order_no": erp, "date": day(row[1]), "team": text(row[6]),
            "consultant": text(row[7]) or None,
        })
    for i, row in enumerate(book["KURANG BAYAR TKDN"].iter_rows(min_row=3, max_col=7, values_only=True), 3):
        erp = digits(row[4])
        if not KEY.fullmatch(erp) or erp not in order_by_erp or not text(row[5]):
            continue
        save("billing", "KURANG BAYAR TKDN", i, f"Catatan penagihan · {erp}", {
            "order_id": order_by_erp[erp], "order_no": erp, "reported_year": number(row[2]),
            "invoice_type": text(row[3]) or None, "observation": text(row[5]),
        })

    insert_batch(conn, s.source_reference, refs)
    counts.update(attach_personnel(conn, book))
    result = {"state": "imported", "source_evidence_records": len(refs), "counts": dict(counts)}
    run_id = new_id(conn, s.imports, {"dataset": DATASET, "filename": filename, "sha256": checksum, "summary": result})
    log(conn, "local-biu-import", "import", DATASET, run_id, detail=result)
    return result


def phase_is_issued(status):
    return PHASES.get(status.casefold()) == "Terbit (rekap)"


def name_key(value):
    tokens = exact_person(value).split()
    # Remove repeated suffixes introduced by the Sheet1 name consolidation.
    for size in range(1, (len(tokens) - 1) // 2 + 1):
        if tokens[-size:] == tokens[-2 * size:-size]:
            tokens = tokens[:-size]
            break
    return "".join(tokens)


def attach_personnel(conn, book):
    masters = defaultdict(set)
    for ident, full_name in conn.execute(select(s.employee.c.id, s.employee.c.name).where(s.employee.c.archived.is_(False))):
        masters[name_key(full_name)].add(ident)
    corroborated = defaultdict(set)
    for sheet, start, columns in (("DOKUMEN PUSAT", 7, (6, 7)), ("REKAP DIPA 2024", 2, (5, 6))):
        for row in book[sheet].iter_rows(min_row=start, max_col=max(columns) + 1, values_only=True):
            for col in columns:
                for name in re.split(r"(?i)\s+dan\s+|[;&\n]", str(row[col] or "")):
                    clean = text(name).strip(".-/")
                    if len(exact_person(clean).split()) >= 2 and not re.search(r"\d", clean):
                        corroborated[name_key(clean)].add(clean)
    f = s.fte_observation.c
    stats = Counter()
    pending = conn.execute(select(f.id, f.source_person).where(f.employee_id.is_(None))).all()
    for ident, full_name in pending:
        key = name_key(full_name)
        if not masters[key] and len(corroborated[key]) == 1:
            new = new_id(conn, s.employee, {
                "name": next(iter(corroborated[key])),
                "source_key": digest_json(["biu-personel-rekap-admin", key]),
            })
            masters[key].add(new)
            stats["personnel_from_corroborated_names"] += 1
        if len(masters[key]) == 1:
            conn.execute(update(s.fte_observation).where(f.id == ident, f.employee_id.is_(None)).values(
                employee_id=next(iter(masters[key])), version=f.version + 1,
            ))
            stats["workload_names_linked"] += 1
        else:
            stats["workload_names_pending"] += 1
    return stats
