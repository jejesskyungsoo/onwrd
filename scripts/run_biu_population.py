"""One-time, repeatable BIU reconciliation from the consolidation and RKAP sources."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, func, select
from sqlalchemy.pool import NullPool

from onwrd import schema as s
from onwrd.biu import invoice_issued
from onwrd.biu_import import DATASET, ingest_biu
from onwrd.common import as_json, log, new_id
from onwrd.config import connect_options, settings
from onwrd.imports import workbook_bytes
from onwrd.tkdn_recap import DATASET as ADMIN_RECAP, apply_admin_recap
from scripts.run_population import (
    backup_tables, count_tables, current_revision, select_target, target_fingerprint, write_report,
)


def inputs(args):
    workbook, coa = workbook_bytes(args.workbook), workbook_bytes(args.coa)
    report_bytes, image = args.rkap.read_bytes(), args.image.read_bytes()
    rkap = json.loads(report_bytes)
    paths = (args.workbook, args.coa, args.rkap, args.image)
    hashes = {p.name: sha256(raw).hexdigest() for p, raw in zip(paths, (workbook, coa, report_bytes, image))}
    if rkap["image_name"] != args.image.name or rkap["image_sha256"] != hashes[args.image.name]:
        raise ValueError("Transkripsi RKAP tidak merujuk gambar yang diperiksa.")
    recap = getattr(args, "admin_recap", None)
    if recap and recap.name in hashes:
        raise ValueError("Nama file rekap admin sama dengan sumber BIU lain.")
    admin = workbook_bytes(recap) if recap else None
    if recap:
        hashes[recap.name] = sha256(admin).hexdigest()
    return workbook, coa, rkap, hashes, admin


def ledger_control(conn):
    l = s.ledger.c
    rows = conn.execute(select(l.currency, func.count(), func.sum(l.amount)).group_by(l.currency)).all()
    return {currency: [total, str(signed)] for currency, total, signed in rows}


def approved_review(args, fingerprint, hashes):
    if not args.production:
        return None
    if not args.review or not args.review.is_file():
        raise ValueError("Impor production membutuhkan laporan uji dan persetujuan atas workbook baru.")
    review = json.loads(args.review.read_text(encoding="utf-8"))
    if (review.get("mode") != "isolated-test" or review.get("input_sha256") != hashes
            or not review.get("validated") or review.get("approved_production") is not True
            or review.get("production_fingerprint") != fingerprint):
        raise ValueError("Persetujuan, kontrol sumber, atau target production tidak cocok.")
    return review


def process(args):
    folder = settings().local_dir / "biu"
    destination = (args.report or folder / ("production.json" if args.production else "dry-run.json")).resolve()
    if destination.suffix.lower() != ".json" or not destination.is_relative_to(folder.resolve()):
        raise ValueError("Laporan BIU harus berupa file JSON di .local/biu.")
    workbook, coa, rkap, hashes, admin = inputs(args)
    target = select_target(args)
    fingerprint = target_fingerprint(target)
    review = approved_review(args, fingerprint, hashes)
    db, options = connect_options(target)
    if target.drivername != "postgresql+pg8000":
        raise ValueError("Jalankan import BIU dengan pg8000 dari Python venv Windows.")
    engine = create_engine(db, connect_args=options, poolclass=NullPool, hide_parameters=True,
                           isolation_level="REPEATABLE READ")
    folder.mkdir(parents=True, exist_ok=True)
    revision = ScriptDirectory.from_config(Config("alembic.ini")).get_current_head()
    base_inputs = {name: value for name, value in hashes.items()
                   if admin is None or name != args.admin_recap.name}
    import_key = sha256(json.dumps(base_inputs, sort_keys=True).encode()).hexdigest()
    report = {"mode": "production" if args.production else "isolated-test",
              "input_sha256": hashes, "target_fingerprint": fingerprint, "revision": revision, "backup": None}
    try:
        with engine.connect() as conn:
            tx = conn.begin()
            try:
                if conn.exec_driver_sql("SELECT current_database()").scalar_one() != target.database:
                    raise ValueError("Database berbeda dari target konfigurasi.")
                if current_revision(conn) != revision:
                    raise ValueError("Jalankan migration BIU pada database tujuan.")
                if args.production:
                    conn.exec_driver_sql("SET LOCAL lock_timeout = '12s'")
                    conn.exec_driver_sql(
                        "LOCK TABLE orders, project_stages, services, workflows, workflow_steps, customers, "
                        "account_mappings, ledger_reviews, fte_observations, annual_revenue_targets, products, prospects "
                        "IN SHARE ROW EXCLUSIVE MODE"
                    )
                if not conn.exec_driver_sql("SELECT pg_try_advisory_xact_lock(78202331)").scalar_one():
                    raise ValueError("Impor ONWRD lain sedang berjalan.")
                before = count_tables(conn)
                accounts = conn.execute(select(s.users).order_by(s.users.c.id)).all()
                ledger = ledger_control(conn)
                if not before["revenue_ledger"]:
                    raise ValueError("Ledger historis harus tersedia agar nomor order dapat diverifikasi.")
                prior = conn.execute(select(s.imports).where(s.imports.c.dataset == DATASET)).mappings().first()
                if prior and prior["sha256"] != import_key:
                    raise ValueError("Konsolidasi BIU dengan sumber berbeda sudah tercatat.")
                admin_present = conn.scalar(select(s.imports.c.id).where(s.imports.c.dataset == ADMIN_RECAP))
                if args.production and (not prior or admin is not None and not admin_present):
                    setup = review.get("production_before", {})
                    live_tables = {"login_limits", "audit_events", "sessions", "users"}
                    if any(setup.get(name) != tally for name, tally in before.items() if name not in live_tables):
                        raise ValueError("Isi database berubah dari pemeriksaan production sebelum persetujuan.")
                    report["backup"] = backup_tables(conn, folder, before)
                    print("Cadangan sebelum impor BIU terverifikasi.", flush=True)
                if prior:
                    summary = prior["summary"]
                    report["dataset_state"] = "already_imported"
                else:
                    run_id = new_id(conn, s.imports, {
                        "dataset": DATASET, "filename": args.workbook.name, "sha256": import_key, "summary": {},
                    })
                    summary = as_json(ingest_biu(conn, workbook, coa, args.coa.name, rkap, run_id))
                    conn.execute(s.imports.update().where(s.imports.c.id == run_id).values(summary=summary))
                    log(conn, "local-biu-import", "import", DATASET, run_id, detail=summary)
                    report["dataset_state"] = "imported"
                if admin is not None:
                    report["admin_recap"] = apply_admin_recap(conn, admin, args.admin_recap.name)
                after = count_tables(conn)
                if ledger != ledger_control(conn) or accounts != conn.execute(select(s.users).order_by(s.users.c.id)).all():
                    raise ValueError("Ledger asli atau akun existing berubah selama impor.")
                if any(after[key] < value for key, value in before.items()):
                    raise ValueError("Jumlah data existing berkurang.")
                if inputs(args)[3] != hashes:
                    raise ValueError("Sumber berubah sebelum commit.")
                invoiced = conn.scalar(select(func.count()).select_from(s.order).where(
                    s.order.c.archived.is_(False), s.order.c.status.not_in(("selesai", "batal")), invoice_issued(),
                ))
                report.update(before=before, after=after, ledger_unchanged=True, accounts_preserved=True,
                              orders_at_invoicing=invoiced, summary=summary)
                report["state"] = "validated-before-commit" if args.apply else "rolled_back"
                if args.apply:
                    write_report(folder, destination, report)
                    tx.commit()
                    report["state"] = "committed"
                else:
                    tx.rollback()
            except BaseException:
                if tx.is_active:
                    tx.rollback()
                raise
        with engine.connect() as conn:
            report["persisted"] = count_tables(conn)
            if ledger != ledger_control(conn):
                raise ValueError("Kontrol ledger pasca-impor berbeda.")
        reference = report["after"] if args.apply else report["before"]
        mutable = {"users", "sessions", "login_limits", "audit_events"} if args.production else set()
        if any(report["persisted"][k] != reference[k] for k in reference.keys() - mutable):
            raise ValueError("Jumlah record pasca-impor berbeda dari hasil transaksi.")
        write_report(folder, destination, report)
        print(f"BIU {report['state']}, {report['dataset_state']}, {len(report['persisted'])} tabel direkonsiliasi.")
        print(json.dumps(summary, ensure_ascii=False))
        return report
    finally:
        engine.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("workbook", "coa", "rkap", "image"):
        parser.add_argument("--" + arg, required=True, type=Path)
    for arg in ("review", "database", "report", "admin-recap"):
        parser.add_argument("--" + arg, type=Path)
    parser.add_argument("--production", action="store_true")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--confirm-target")
    args = parser.parse_args()
    try:
        process(args)
    except ValueError as error:
        parser.exit(1, f"Impor BIU dihentikan. {error}\n")


if __name__ == "__main__":
    main()
