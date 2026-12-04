"""One-time workbook import with an explicit production gate."""

import argparse
from collections import Counter, defaultdict
from datetime import UTC, datetime, date
from decimal import Decimal
from hashlib import sha256
from functools import partial
from io import BytesIO
from pathlib import Path
import json
import os
import sys
from tempfile import NamedTemporaryFile
from zipfile import ZIP_DEFLATED, ZipFile

from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi import HTTPException
from openpyxl import load_workbook
from sqlalchemy import create_engine, func, select
from sqlalchemy.pool import NullPool

from onwrd import schema as s
from onwrd.common import as_json
from onwrd.config import connect_options, normalize_url, settings
from onwrd.imports import ingest_on, ingest_revenue, locate, workbook_bytes
from onwrd.lhu_import import DATASET as LHU, ingest_lhu

SOURCE_ORDER = ("revenue", "requirements", "workflow", "competency", "workload")
LHU_NAME = "LHU TEMPLATE NOV 02.12.26 06.45.xlsx"
AMOUNTS = ("raw_signed_amount", "retained_signed_amount")
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}


def json_text(value):
    return json.dumps(as_json(value), ensure_ascii=False, indent=2, sort_keys=True)


def read_inputs(folder):
    paths = {dataset: locate(folder, dataset) for dataset in SOURCE_ORDER}
    paths[LHU] = folder / LHU_NAME
    arrived = {p.name for p in folder.iterdir() if p.is_file() and not p.name.startswith("~$")
               and p.suffix.lower() in {".xlsx", ".xls", ".xlsm"}}
    if arrived != {p.name for p in paths.values()}:
        raise ValueError("Daftar workbook bergeser. Periksa file yang belum dipetakan sebelum impor.")
    return {dataset: (path, workbook_bytes(path)) for dataset, path in paths.items()}


def target_fingerprint(url):
    host = (url.host or "").lower().replace("-pooler.", ".", 1)
    return sha256(f"{host}/{url.database}".encode()).hexdigest()[:16]


def select_target(args):
    if args.production:
        cfg = settings()
        direct, pooled = cfg.migration_url, cfg.main_url
        if cfg.demo or not (direct.host or "").endswith(".neon.tech") or (
            target_fingerprint(direct) != target_fingerprint(pooled)
            or "-pooler." in direct.host or "-pooler." not in (pooled.host or "")
        ):
            raise ValueError("Endpoint pooled dan direct harus menunjuk ke branch dan database Neon yang sama.")
        if not args.apply or not cfg.allow_remote_import or args.confirm_target != target_fingerprint(direct):
            raise ValueError("Impor production memerlukan persetujuan, ONWRD_ALLOW_REMOTE_IMPORT=true dan konfirmasi target.")
        return direct
    if args.database is None:
        raise ValueError("Pilih file koneksi PostgreSQL lokal untuk database uji terisolasi.")
    info = json.loads(args.database.read_text(encoding="utf-8"))
    url = normalize_url(info["databaseUrl"])
    if url.get_backend_name() != "postgresql" or url.host not in LOCAL_HOSTS or not url.database.startswith("onwrd_population_"):
        raise ValueError("Uji hanya dapat menggunakan database PostgreSQL lokal onwrd_population_…")
    return url


def ledger_controls(raw):
    """Independent controls built from actual worksheet rows before transformation."""
    book = load_workbook(BytesIO(raw), read_only=True, data_only=True, keep_links=False)
    groups = defaultdict(lambda: {"rows": 0, "duplicate_candidates": 0, "negative_rows": 0,
                                  "raw_signed_amount": Decimal(0), "retained_signed_amount": Decimal(0)})
    observed = Counter()
    try:
        for row in book.worksheets[0].iter_rows(min_row=2, values_only=True):
            if not any(value is not None for value in row):
                continue
            unit, currency, year = row[9].strip(), row[5].strip().upper(), "20" + str(row[4])[-2:]
            value = Decimal(str(row[7]))
            stats = groups[year, unit, currency]
            observed[row] += 1
            stats["rows"] += 1
            stats["raw_signed_amount"] += value
            stats["negative_rows"] += value < 0
            if observed[row] == 1:
                stats["retained_signed_amount"] += value
            else:
                stats["duplicate_candidates"] += 1
    finally:
        book.close()
    return [dict(year=key[0], unit=key[1], currency=key[2], **stats) for key, stats in sorted(groups.items())]


def compare_ledger(conn, expected):
    from sqlalchemy import case, extract, Integer, cast

    run_id = conn.scalar(select(s.imports.c.id).where(s.imports.c.dataset == "revenue"))
    l = s.ledger.c
    year = cast(extract("year", l.invoice_on), Integer)
    rows = conn.execute(select(
        year.label("year"), l.unit, l.currency, func.count().label("rows"),
        func.sum(case((l.duplicate_candidate.is_(True), 1), else_=0)).label("duplicate_candidates"),
        func.sum(case((l.amount < 0, 1), else_=0)).label("negative_rows"),
        func.sum(l.amount).label("raw_signed_amount"),
        func.sum(case((l.duplicate_candidate.is_(False), l.amount), else_=0)).label("retained_signed_amount"),
    ).where(l.import_id == run_id).group_by(year, l.unit, l.currency).order_by(year, l.unit, l.currency)).mappings().all()

    def canonical(items):
        return {(str(item["year"]), item["unit"], item["currency"]): (
            item["rows"], item["duplicate_candidates"], item["negative_rows"],
            *(Decimal(item[name]) for name in AMOUNTS),
        ) for item in items}

    if canonical(rows) != canonical(expected):
        raise ValueError("Nilai ledger tidak cocok dengan kontrol independen workbook per tahun, unit, dan mata uang.")
    l = s.ledger.c
    linked = l.order_no.in_(select(s.order.c.erp_no).where(s.order.c.archived.is_(False)))
    mapping = s.account.c
    classified = select(mapping.id).where(
        mapping.account_code == l.account_code, mapping.source_type == l.kind,
        mapping.archived.is_(False), mapping.portfolio_id.is_not(None),
    ).exists()
    matched, unclassified = conn.execute(select(
        func.count(case((linked, 1))),
        func.count(case((~classified, 1))),
    ).where(l.import_id == run_id)).one()
    return {"order_linked_rows": matched, "portfolio_unmapped_rows": unclassified, "year_unit_currency_groups": len(rows)}


def compare_lhu(conn, summary):
    if summary["existing_conflicts"]:
        raise ValueError("Ada konflik LHU dengan data keuangan existing. Impor dibatalkan untuk rekonsiliasi.")
    keys = {row["portfolio"]: row for row in summary["values"]}
    month = date.fromisoformat(keys["PIK"]["month"])
    codes = tuple(keys)
    a, p, t = s.revenue_actual.c, s.portfolio.c, s.revenue_target.c
    amounts = conn.execute(select(p.code, a.amount, a.cost_amount, t.amount).select_from(
        s.revenue_actual.join(s.portfolio, a.portfolio_id == p.id).join(
            s.revenue_target, (t.portfolio_id == p.id) & (t.month == month)
        )
    ).where(a.reference.in_(f"LHU-SMG:{month:%Y-%m}:{code}" for code in codes),
            a.status == "diakui", a.archived.is_(False), t.archived.is_(False))).all()
    observed = {code: (actual, cost, target) for code, actual, cost, target in amounts}
    expected = {k: tuple(Decimal(row[name]) for name in ("actual", "direct_cost", "target")) for k, row in keys.items()}
    if observed != expected:
        raise ValueError("Nilai LHU yang tersimpan berbeda dari laporan bulanan.")
    return dict(zip(("actual", "direct_cost", "target"), (sum(i) for i in zip(*observed.values()))))


def count_tables(conn):
    return {t.name: conn.scalar(select(func.count()).select_from(t)) for t in s.metadata.sorted_tables}


def backup_tables(conn, folder, counts):
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    path = folder / f"backup-before-{stamp}.zip"
    incomplete = path.with_suffix(".partial")
    manifest = {"format": "postgresql-copy-csv", "revision": current_revision(conn), "tables": {}}
    cursor = conn.connection.driver_connection.cursor()
    try:
        with ZipFile(incomplete, mode="x", compression=ZIP_DEFLATED) as archive:
            quoted = conn.dialect.identifier_preparer.quote
            for table in s.metadata.sorted_tables:
                columns = [c.name for c in table.columns]
                csv = f"{table.name}.csv"
                order = ", ".join(quoted(c.name) for c in table.primary_key)
                manifest["tables"][table.name] = {"columns": columns, "rows": counts[table.name]}
                query = f"COPY (SELECT {', '.join(map(quoted, columns))} FROM {quoted(table.name)} ORDER BY {order}) TO STDOUT WITH (FORMAT CSV, HEADER TRUE, ENCODING 'UTF8')"
                with archive.open(csv, "w") as stream:
                    cursor.execute(query, stream=stream)
            sequences = conn.exec_driver_sql(
                "SELECT sequencename, last_value, increment_by FROM pg_sequences WHERE schemaname = current_schema()"
            ).mappings().all()
            manifest["sequences"] = [dict(row) for row in sequences]
            archive.writestr("manifest.json", json_text(manifest))
    finally:
        cursor.close()
    with ZipFile(incomplete) as archive:
        if archive.testzip() or json.loads(archive.read("manifest.json")) != manifest:
            raise ValueError("Backup CSV tidak lolos pemeriksaan integritas.")
    incomplete.replace(path)
    return path.name


def current_revision(conn):
    return conn.exec_driver_sql("SELECT version_num FROM alembic_version").scalar_one()


def source_checksums(inputs):
    return {path.name: sha256(raw).hexdigest() for path, raw in inputs.values()}


def validate_review(args, manifest, target):
    if not args.production:
        return
    if not args.review or not args.review.is_file():
        raise ValueError("Laporan hasil uji diperlukan untuk produksi.")
    review = json.loads(args.review.read_text(encoding="utf-8"))
    deployment = review.get("vercel_target", {})
    if (
        review.get("mode") != "isolated-test"
        or review.get("input_sha256") != manifest
        or not review.get("verified_api")
        or review.get("approved_production") is not True
        or review.get("target_preflight", {}).get("fingerprint") != target
        or review.get("same_origin_browser") != "passed"
        or deployment.get("fingerprint") != target
        or not str(deployment.get("url", "")).startswith("https://")
    ):
        raise ValueError("Laporan uji dan kecocokan target database dari deployment Vercel harus terverifikasi.")
    return review


def write_report(folder, destination, value):
    path = destination.resolve()
    if path.suffix.lower() != ".json" or not path.is_relative_to(folder.resolve()):
        raise ValueError("Laporan dengan angka internal harus berupa JSON di .local/data-population.")
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, suffix=".json.partial", delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(json_text(value) + "\n")
    temporary.replace(path)
    return path


def run(args):
    cfg = settings()
    url = select_target(args)
    if args.production and url.drivername != "postgresql+pg8000":
        raise ValueError("Backup COPY pada workstation ini memerlukan pg8000 di URL direct.")
    inputs = read_inputs(args.sources or cfg.source_dir)
    checksum = source_checksums(inputs)
    target = target_fingerprint(url)
    review = validate_review(args, checksum, target)
    folder = cfg.local_dir / "data-population"
    report_path = (args.report or folder / ("production.json" if args.production else "local-test.json")).resolve()
    if report_path.suffix.lower() != ".json" or not report_path.is_relative_to(folder.resolve()):
        raise ValueError("Laporan dengan angka internal harus berupa JSON di .local/data-population.")
    folder.mkdir(parents=True, exist_ok=True)
    controls = ledger_controls(inputs["revenue"][1])
    db_url, options = connect_options(url)
    pg = create_engine(db_url, connect_args=options, poolclass=NullPool, hide_parameters=True,
                       isolation_level="REPEATABLE READ")
    report = {"input_sha256": checksum, "mode": "production" if args.production else "isolated-test",
              "applied": bool(args.apply), "datasets": {}, "target_fingerprint": target, "backup": None}
    expected_revision = ScriptDirectory.from_config(Config("alembic.ini")).get_current_head()
    try:
        with pg.connect() as conn:
            tx = conn.begin()
            try:
                if args.production:
                    conn.exec_driver_sql("SET LOCAL lock_timeout = '12s'")
                    conn.exec_driver_sql(
                        "LOCK TABLE customers, employees, services, workflows, orders, competencies, "
                        "revenue_actuals, revenue_targets, account_mappings IN SHARE ROW EXCLUSIVE MODE"
                    )
                if not conn.exec_driver_sql("SELECT pg_try_advisory_xact_lock(78202331)").scalar_one():
                    raise ValueError("Impor lain sedang aktif. Coba kembali setelah proses tersebut selesai.")
                if conn.exec_driver_sql("SELECT current_database()").scalar_one() != url.database:
                    raise ValueError("Database aktif tidak cocok dengan konfigurasi.")
                revision = current_revision(conn)
                if revision != expected_revision:
                    raise ValueError("Revisi database tidak cocok dengan schema ONWRD.")
                before = count_tables(conn)
                already_applied = False
                if args.production:
                    recorded = dict(conn.execute(select(s.imports.c.dataset, s.imports.c.sha256)).all())
                    already_applied = all(recorded.get(k) == checksum[source_path.name] for k, (source_path, _) in inputs.items())
                    check = review["target_preflight"]["counts"]
                    activity_tables = {"users", "sessions", "login_limits", "audit_events"}
                    if not already_applied and any(before[key] != check[key] for key in before.keys() - activity_tables):
                        raise ValueError("Data production berubah setelah preflight. Rekonsiliasi baseline diperlukan.")
                prior_accounts = conn.execute(select(s.users).order_by(s.users.c.id)).all()
                if args.apply and args.production and not already_applied:
                    report["backup"] = backup_tables(conn, folder, before)
                    print("Backup database sebelum penulisan lolos pemeriksaan integritas.", flush=True)
                for name, (source_path, raw) in inputs.items():
                    if name == LHU:
                        def handler(conn, book, _):
                            return ingest_lhu(conn, book, source_path.name)
                    elif name == "revenue" and pg.dialect.driver == "pg8000":
                        handler = partial(ingest_revenue, use_copy=True)
                    else:
                        handler = None
                    result = ingest_on(conn, source_path, name, raw, handler)
                    report["datasets"][name] = result
                    print(f"{name}: {result['state']}", flush=True)
                ledger = compare_ledger(conn, controls)
                totals = compare_lhu(conn, report["datasets"][LHU])
                if any(sha256(workbook_bytes(p)).hexdigest() != checksum[p.name] for p, _ in inputs.values()):
                    raise ValueError("Workbook berubah setelah pembacaan. Membatalkan transaksi.")
                after = count_tables(conn)
                if any(after[key] < value for key, value in before.items()):
                    raise ValueError("Jumlah data existing berkurang. Membatalkan seluruh transaksi.")
                if conn.execute(select(s.users).order_by(s.users.c.id)).all() != prior_accounts:
                    raise ValueError("Data akun berubah. Membatalkan seluruh transaksi.")
                report.update(before=before, after=after, revision=revision, ledger=ledger, signed_controls=controls,
                              lhu_november_idr=totals, verified_api=False)
                if args.apply:
                    if args.production:
                        write_report(folder, report_path, dict(report, state="validated_before_commit"))
                    tx.commit()
                else:
                    tx.rollback()
            except BaseException:
                if tx.is_active:
                    tx.rollback()
                raise
        report["state"] = "committed" if args.apply else "rolled_back"
        try:
            with pg.connect() as conn:
                report["persisted"] = count_tables(conn)
                if args.production:
                    compare_ledger(conn, controls)
                    compare_lhu(conn, report["datasets"][LHU])
            if not args.production and report["persisted"] != (after if args.apply else before):
                raise ValueError("Jumlah record pada database terisolasi berbeda dari yang diharapkan.")
        except Exception:
            write_report(folder, report_path, dict(report, post_commit_verification="failed"))
            if args.production:
                raise ValueError("Commit selesai. Verifikasi pasca-commit gagal dan perlu diperiksa di laporan lokal.") from None
            raise
        write_report(folder, report_path, report)
        print(f"Rekonsiliasi selesai. {'Commit' if args.apply else 'Rollback dry run'} terverifikasi. {report_path.name}", flush=True)
        return report
    finally:
        pg.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, help="File koneksi database uji yang terisolasi")
    parser.add_argument("--sources", type=Path)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--production", action="store_true")
    parser.add_argument("--confirm-target")
    parser.add_argument("--review", type=Path)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    try:
        run(args)
    except (ValueError, HTTPException) as error:
        parser.exit(1, f"Impor dihentikan: {error.detail if isinstance(error, HTTPException) else error}\n")
    except Exception as error:
        parser.exit(1, f"Impor dihentikan: {type(error).__name__}.\n")


if __name__ == "__main__":
    main()
