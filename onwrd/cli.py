import argparse
import getpass
import json
import os
import secrets
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import select

from . import schema as s
from .auth import password_hash, username_value
from .common import log, new_id
from .config import settings
from .db import transaction
from .imports import FILES, ingest, locate


def admin(username, password, automatic=False, credential_file=None):
    with transaction() as conn:
        if conn.dialect.name == "postgresql":
            conn.exec_driver_sql("SELECT pg_advisory_xact_lock(78202332)")
        if conn.scalar(select(s.users.c.id).where(s.users.c.role == "admin", s.users.c.active.is_(True)).limit(1)):
            print("Akun admin aktif sudah tersedia.")
            return
        row = new_id(conn, s.users, {
            "username": username_value(username), "name": "Administrator ONWRD", "role": "admin",
            "password_hash": password_hash(password),
        })
        log(conn, "local-setup", "bootstrap", "users", row)
        if automatic:
            cfg = settings()
            prefix = "demo-" if cfg.demo else ""
            if cfg.database_url.get_backend_name() == "sqlite":
                prefix += "sqlite-"
            file = credential_file or cfg.local_dir / (prefix + "first-login.txt")
            file.parent.mkdir(exist_ok=True)
            flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
            with os.fdopen(os.open(file, flags, 0o600), "w", encoding="utf-8") as stream:
                stream.write(f"Nama pengguna: {username}\nKata sandi awal: {password}\n")
            print(f"Kredensial awal dibuat di {file.relative_to(file.parent.parent)}. Simpan dengan aman dan ganti saat masuk.")


def main():
    parser = argparse.ArgumentParser(prog="ONWRD")
    commands = parser.add_subparsers(dest="command", required=True)
    bootstrap = commands.add_parser("bootstrap")
    bootstrap.add_argument("--username", default="admin")
    bootstrap.add_argument("--local-auto", action="store_true")
    import_cmd = commands.add_parser("import-sources")
    import_cmd.add_argument("--directory", type=Path, default=settings().source_dir)
    import_cmd.add_argument("--dataset", choices=[*FILES, "all"], default="all")
    import_cmd.add_argument("--preview", action="store_true")
    args = parser.parse_args()
    try:
        if args.command == "bootstrap":
            if args.local_auto and (settings().production or not settings().local_database):
                raise ValueError("Pembuatan kredensial otomatis hanya didukung untuk database lokal.")
            password = secrets.token_urlsafe(24) if args.local_auto else getpass.getpass("Kata sandi admin ONWRD: ")
            admin(args.username, password, automatic=args.local_auto)
        else:
            selected = ("revenue", "requirements", "workflow", "competency", "workload") if args.dataset == "all" else (args.dataset,)
            paths = {key: locate(args.directory, key) for key in selected}
            for key, path in paths.items():
                result = ingest(path, key, args.preview)
                print(json.dumps({"dataset": key, "file": path.name, **result}, ensure_ascii=False), flush=True)
    except (HTTPException, ValueError, FileExistsError) as error:
        parser.exit(1, f"ONWRD: {error.detail if isinstance(error, HTTPException) else error}\n")


if __name__ == "__main__":
    main()
