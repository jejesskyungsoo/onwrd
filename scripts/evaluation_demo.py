"""Prepare a local-only ONWRD evaluation database and run the existing app."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
from secrets import token_urlsafe
from zipfile import ZipFile

from alembic import command
from alembic.config import Config
from fastapi import HTTPException
from sqlalchemy import create_engine, func, inspect, select
from sqlalchemy.pool import NullPool
import uvicorn

from onwrd import schema as s
from onwrd.common import as_json, local_today, log, new_id
from onwrd.config import ROOT, connect_options, normalize_url, settings
from onwrd.db import engine
from scripts.evaluation_scenarios import ACTOR, add, seed_examples

DB_NAME = "onwrd_demo_evaluasi"
LOCAL = ROOT / ".local"
FOLDER = LOCAL / "demo-evaluasi"
DATASET = "demo-evaluasi-menu-v1"
SKIP = {"users", "sessions", "login_limits", "audit_events", "portfolios"}


def bind_demo_database():
    if settings().production:
        raise ValueError("Persiapan evaluasi tersedia hanya di lingkungan lokal.")
    ready = LOCAL / "postgres-ready.json"
    if not ready.is_file():
        raise ValueError("Jalankan node scripts\\local-postgres.mjs di CMD untuk menyiapkan PostgreSQL lokal.")
    local = normalize_url(json.loads(ready.read_text(encoding="utf-8"))["databaseUrl"])
    if local.host != "127.0.0.1" or local.database != "onwrd_app" or local.drivername != "postgresql+pg8000":
        raise ValueError("Konfigurasi PostgreSQL lokal tidak sesuai untuk evaluasi.")
    demo = local.set(database=DB_NAME)
    os.environ.update({
        "ONWRD_DATASET": "demo",
        "ONWRD_ALLOW_REMOTE_IMPORT": "false",
        "DEMO_DATABASE_URL": demo.render_as_string(hide_password=False),
        "DIRECT_DEMO_DATABASE_URL": demo.render_as_string(hide_password=False),
    })
    settings.cache_clear()
    cfg = settings()
    if not (cfg.demo and cfg.local_database and not cfg.production and cfg.migration_url == demo):
        raise ValueError("Database evaluasi belum terisolasi.")
    return local


def provision(local):
    url, options = connect_options(local.set(database="postgres"))
    admin = create_engine(url, connect_args=options, poolclass=NullPool, isolation_level="AUTOCOMMIT", hide_parameters=True)
    try:
        with admin.connect() as conn:
            conn.exec_driver_sql("SELECT pg_advisory_lock(78202343)")
            existing = conn.exec_driver_sql("SELECT 1 FROM pg_database WHERE datname = 'onwrd_demo_evaluasi'").scalar()
            if not existing:
                conn.exec_driver_sql("CREATE DATABASE onwrd_demo_evaluasi TEMPLATE template0 ENCODING 'UTF8'")
    finally:
        admin.dispose()
    command.upgrade(Config(str(ROOT / "alembic.ini")), "head")


def verify_demo(conn):
    name, address = conn.exec_driver_sql("SELECT current_database(), inet_server_addr()::text").one()
    if name != DB_NAME or address not in {"127.0.0.1", "127.0.0.1/32"}:
        raise ValueError("Koneksi aktual bukan database evaluasi lokal.")


def snapshot_file(path):
    if path is not None:
        return path.resolve(strict=True)
    options = sorted((LOCAL / "biu").glob("backup-before-schema-0005-*.zip"))
    if not options:
        raise ValueError("Cadangan BIU lokal belum tersedia. Berikan --snapshot dengan arsip CSV yang terverifikasi.")
    return options[-1]


def count_rows(conn, table):
    return conn.scalar(select(func.count()).select_from(table))


def restore_snapshot(conn, path):
    """Restore business rows from a vetted PostgreSQL COPY archive."""
    if count_rows(conn, s.order) or count_rows(conn, s.imports):
        raise ValueError("Database evaluasi sudah berisi data tanpa penanda seed. Pilih salinan kosong untuk restore.")
    names = {table.name for table in s.metadata.tables.values()}
    quote = conn.dialect.identifier_preparer.quote
    restored = {}
    with ZipFile(path) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        actual = manifest["tables"]
        if manifest["revision"] != "0004" or not {"orders", "revenue_ledger", "fte_observations"} <= actual.keys():
            raise ValueError("Arsip yang dipilih bukan snapshot BIU skema 0004.")
        if actual.keys() - names - {"alembic_version"} or archive.testzip() is not None:
            raise ValueError("Struktur atau integritas arsip tidak sesuai.")
        mapping = dict(conn.execute(select(s.portfolio.c.id, s.portfolio.c.code)).all())
        if mapping != {index: code for index, (code, _) in enumerate(s.PORTFOLIOS, 1)}:
            raise ValueError("ID portofolio demo tidak sama dengan snapshot BIU.")
        for table in s.metadata.sorted_tables:
            source = actual.get(table.name)
            if table.name in SKIP or not source or source["rows"] == 0:
                continue
            columns = source["columns"]
            if set(columns) - set(table.columns.keys()):
                raise ValueError(f"Kolom cadangan tidak sesuai pada {table.name}.")
            sql = f"COPY {quote(table.name)} ({', '.join(map(quote, columns))}) FROM STDIN WITH (FORMAT CSV, HEADER TRUE, ENCODING 'UTF8')"
            cursor = conn.connection.driver_connection.cursor()
            try:
                with archive.open(table.name + ".csv") as stream:
                    cursor.execute(sql, stream=stream)
            finally:
                cursor.close()
            count = count_rows(conn, table)
            if count != source["rows"]:
                raise ValueError(f"Jumlah baris hasil restore berbeda pada {table.name}.")
            restored[table.name] = count
            if "id" in table.c:
                # COPY supplies explicit IDs and leaves serial sequences unchanged.
                seq = conn.exec_driver_sql("SELECT pg_get_serial_sequence(%s, 'id')", (table.name,)).scalar_one()
                if seq:
                    maximum = conn.scalar(select(func.max(table.c.id)))
                    conn.exec_driver_sql("SELECT setval(%s, %s)", (seq, maximum))
    ledger = s.ledger.c
    signed, negative = conn.execute(select(func.sum(ledger.amount), func.count().filter(ledger.amount < 0))).one()
    controls = manifest["controls"]
    if str(signed) != controls["ledger_signed_amount"] or negative != controls["negative_transactions"]:
        raise ValueError("Nilai transaksi bertanda berbeda dari cadangan.")
    return restored


def credentials(conn):
    user = conn.scalar(select(s.users.c.id).where(s.users.c.username == ACTOR))
    path = FOLDER / "login.txt"
    if user is not None:
        return
    if path.is_file():
        phrase = path.read_text(encoding="utf-8").split("Kata sandi: ", 1)[-1].strip()
    else:
        phrase = token_urlsafe(21)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            out.write(f"Nama pengguna: {ACTOR}\nKata sandi: {phrase}\n")
    add(conn, s.users, username=ACTOR, name="Administrator Evaluasi ONWRD", role="admin", password=phrase)


def seed(path):
    local = bind_demo_database()
    provision(local)
    FOLDER.mkdir(parents=True, exist_ok=True)
    sentinels = s.imports.c
    with engine().begin() as conn:
        verify_demo(conn)
        conn.exec_driver_sql("SELECT pg_advisory_xact_lock(78202344)")
        done = conn.scalar(select(sentinels.summary).where(sentinels.dataset == DATASET))
        if done is not None:
            print(json.dumps({"status": "sudah disiapkan", "order_demo": len(done["orders"])}), flush=True)
            return
        path = snapshot_file(path)
        print("Memulihkan salinan bisnis BIU ke database evaluasi lokal.", flush=True)
        preserved = restore_snapshot(conn, path)
        credentials(conn)
        baseline = {table.name: count_rows(conn, table) for table in s.metadata.sorted_tables}
        orders = seed_examples(conn, local_today())
        changes = {table.name: count_rows(conn, table) - baseline[table.name] for table in s.metadata.sorted_tables}
        report = as_json({"snapshot": path.name, "restored": preserved, "orders": orders,
                          "synthetic": {key: value for key, value in changes.items() if value}})
        new_id(conn, s.imports, {"dataset": DATASET, "filename": "DEMO | skenario evaluasi menu",
                                "sha256": sha256(DATASET.encode()).hexdigest(), "summary": report})
        log(conn, ACTOR, "seed", "demo", detail={"orders": len(orders)})
    (FOLDER / "ringkasan.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"status": "siap", "order_demo": len(orders), "menu_resources": len(report["synthetic"])}), flush=True)


def serve(port):
    bind_demo_database()
    with engine().connect() as conn:
        verify_demo(conn)
        if not inspect(conn).has_table(s.imports.name) or not conn.scalar(select(s.imports.c.id).where(s.imports.c.dataset == DATASET)):
            raise ValueError("Siapkan data dengan python -m scripts.evaluation_demo seed.")
    if not (ROOT / "frontend" / "dist" / "index.html").is_file():
        raise ValueError("Build React belum tersedia. Jalankan npm run build dari root ONWRD.")
    uvicorn.run("onwrd.app:app", host="127.0.0.1", port=port)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    modes.add_parser("seed").add_argument("--snapshot", type=Path)
    modes.add_parser("serve").add_argument("--port", type=int, default=8018)
    args = parser.parse_args()
    try:
        seed(args.snapshot) if args.mode == "seed" else serve(args.port)
    except HTTPException as error:
        parser.exit(1, f"ONWRD evaluasi: {error.detail}\n")
    except ValueError as error:
        parser.exit(1, f"ONWRD evaluasi: {error}\n")


if __name__ == "__main__":
    main()
