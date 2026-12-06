"""Run a roster/workload review or apply it on an explicitly selected local database."""

import argparse
import json
import os
from pathlib import Path

from sqlalchemy import create_engine, inspect
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool

from onwrd.biu_staff import apply_staff_bundle, read_staff_bundle
from onwrd.config import connect_options, normalize_url


def local_target():
    value = os.getenv("ONWRD_STAFF_DB_URL")
    if not value:
        raise ValueError("Set ONWRD_STAFF_DB_URL ke database uji yang sudah dimigrasikan.")
    target = make_url(value)
    if target.get_backend_name() == "sqlite":
        if not target.database or not Path(target.database).is_file():
            raise ValueError("Database SQLite uji belum dibuat.")
    elif target.get_backend_name() != "postgresql" or target.host not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError("Perintah ini menerima SQLite lokal atau PostgreSQL loopback.")
    return connect_options(normalize_url(value))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fte", required=True, type=Path)
    parser.add_argument("--organik", required=True, type=Path)
    parser.add_argument("--komposisi", required=True, type=Path)
    parser.add_argument("--apply", action="store_true", help="Simpan hasil ke database uji lokal.")
    args = parser.parse_args()
    bundle = read_staff_bundle(args.fte, args.organik, args.komposisi)
    url, options = local_target()
    engine = create_engine(url, poolclass=NullPool, connect_args=options, hide_parameters=True)
    try:
        with engine.connect() as conn:
            if conn.dialect.name == "sqlite":
                conn.exec_driver_sql("PRAGMA foreign_keys = ON")
                conn.commit()
            with conn.begin() as tx:
                roster_columns = {"biu_roster", "staff_portfolio", "service_area"}
                if not roster_columns <= {column["name"] for column in inspect(conn).get_columns("employees")}:
                    raise ValueError("Terapkan migrasi ONWRD 0014 atau yang lebih baru pada database uji.")
                report = apply_staff_bundle(conn, bundle)
                if not args.apply:
                    tx.rollback()
        print(json.dumps(dict(report, mode="apply" if args.apply else "dry run"), ensure_ascii=False, indent=2))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
