"""Run the intelligence evaluation with a dedicated, entirely synthetic SQLite database."""

import os
from datetime import timedelta
from hashlib import sha256
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import select
import uvicorn

from onwrd.config import ROOT, settings

LOGIN = "admin-demo-intel"
LOCAL = ROOT / ".local"
DATABASE = LOCAL / "intelligence-demo.sqlite"
CREDENTIALS = LOCAL / "intelligence-demo-login.txt"
DATASET = "demo_intelligence"
SEED = sha256(b"onwrd-intelligence-demo-v1").hexdigest()


def configure():
    LOCAL.mkdir(exist_ok=True)
    if DATABASE.is_symlink() or not DATABASE.resolve().is_relative_to(LOCAL) or CREDENTIALS.is_symlink():
        raise ValueError("Direktori demo atau lokasi kredensial di luar penyimpanan lokal proyek.")
    demo_url = "sqlite:///" + DATABASE.resolve().as_posix()
    os.environ.update(
        ONWRD_ENV="local", ONWRD_DATASET="demo", ONWRD_ALLOW_REMOTE_IMPORT="false",
        ONWRD_BROWSER_DEMO_IMPORT="true", ONWRD_SYNTHETIC_DEMO="true",
        DATABASE_URL="sqlite:///" + (LOCAL / "unused-demo-main.sqlite").as_posix(),
        DEMO_DATABASE_URL=demo_url, DIRECT_DEMO_DATABASE_URL=demo_url,
    )
    os.environ.pop("VERCEL", None)
    settings.cache_clear()
    cfg = settings()
    if not cfg.demo or cfg.production or any(
        url.get_backend_name() != "sqlite" or Path(url.database).resolve() != DATABASE.resolve()
        for url in (cfg.database_url, cfg.migration_url)
    ):
        raise ValueError("Target migrasi demo harus database SQLite khusus demo.")
    command.upgrade(Config(str(ROOT / "alembic.ini")), "head")


def seed():
    from onwrd import schema as s
    from onwrd.actions import dispatch
    from onwrd.common import local_today, log, new_id
    from onwrd.db import transaction
    from onwrd.order_finance import after_months
    from onwrd.records import create, update_row

    with transaction() as conn:
        if conn.scalar(select(s.imports.c.id).where(s.imports.c.dataset == DATASET, s.imports.c.sha256 == SEED)):
            return
        conn.execute(select(s.users.c.id).where(s.users.c.username == LOGIN, s.users.c.role == "admin")).scalar_one()
        today = local_today()
        workday = today - timedelta(days=1)
        while workday.weekday() >= 5:
            workday -= timedelta(days=1)
        future = after_months(today.replace(day=1), 1)
        future_end = after_months(future, 1) - timedelta(days=1)
        portfolio = conn.scalar(select(s.portfolio.c.id).where(s.portfolio.c.code == "PIK"))

        def add(resource, **fields):
            return create(conn, s.RESOURCES[resource], fields, LOGIN)

        def approve(resource, row, action):
            table = s.RESOURCES[resource].table
            values, _ = dispatch(conn, table, row, action, {}, None, LOGIN)
            return update_row(conn, table, row, values)

        sector = add("industry_sectors", code="DEMO-SEKTOR", name="DEMO | Industri simulasi", source_ref="DEMO")
        first = add("employees", name="DEMO | Personel A", daily_hours=8)
        second = add("employees", name="DEMO | Personel B", daily_hours=8)
        customer = add("customers", name="DEMO | Pelanggan evaluasi", sector_id=sector["id"], owner_id=first["id"])
        site = add("customer_sites", customer_id=customer["id"], name="DEMO | Site inspeksi", source_ref="DEMO")
        service = add("services", code="DEMO-JASA-001", name="DEMO | Inspeksi peralatan", portfolio_id=portfolio)
        tracked = add(
            "orders", erp_no="DEMO-INTEL-001", title="DEMO | Inspeksi peralatan", customer_id=customer["id"],
            portfolio_id=portfolio, service_id=service["id"], site_id=site["id"], coordinator_id=first["id"],
            received_on=after_months(today.replace(day=1), -15), target_on=today + timedelta(days=10),
            contract_value=25000000, reference_document="DEMO | Referensi simulasi",
        )
        for person, role, hours in ((first, "PIC", 6), (second, "Assessor", 4)):
            assignment = approve("assignments", add(
                "assignments", order_id=tracked["id"], employee_id=person["id"], assignment_role=role,
                start_on=workday - timedelta(days=2), end_on=today + timedelta(days=10),
            ), "approve")
            activity = add(
                "activities", assignment_id=assignment["id"], work_day=workday, hours=hours,
                description="DEMO | Pemeriksaan",
            )
            approve("activities", activity, "approve")
            estimate = add(
                "workload_estimates", order_id=tracked["id"], name="DEMO | Pemeriksaan", activity_type="survei",
                start_on=workday, end_on=workday, person_hours=hours + 2, assumption="DEMO | Simulasi aktivitas",
            )
            add("workload_allocations", estimate_id=estimate["id"], assignment_id=assignment["id"],
                work_day=workday, hours=hours + 2)
        add("training_records", employee_id=first["id"], title="DEMO | Pelatihan inspeksi", status="selesai",
            start_on=workday, end_on=workday)
        add("competencies", employee_id=first["id"], service_id=service["id"], name="DEMO | Brevet inspeksi",
            certificate_no="DEMO-B-001", issued_on=today - timedelta(days=120),
            expires_on=today + timedelta(days=21), validation_state="tervalidasi")
        add("certificates", order_id=tracked["id"], number="DEMO-CERT-001", issued_on=today - timedelta(days=350),
            expires_on=today + timedelta(days=15), evidence="DEMO | Bukti penerbitan")
        add("prospects", customer_id=customer["id"], service_id=service["id"], site_id=site["id"],
            title="DEMO | Peluang pemeriksaan berkala", source_kind="akun_existing", status="terkualifikasi",
            amount=5000000, probability=40, probability_basis="DEMO | Asumsi simulasi",
            recognition_from=future, recognition_to=future_end, next_action="DEMO | Klarifikasi ruang lingkup")
        add("backlog_recognition", order_id=tracked["id"], from_on=future, to_on=future_end, portion=100,
            status="divalidasi", assumption="DEMO | Pengakuan bulan depan", source_ref="DEMO")
        for months_ago in range(1, 16):
            month = after_months(today.replace(day=1), -months_ago)
            entry = add(
                "revenue_actuals", order_id=tracked["id"], portfolio_id=portfolio,
                reference=f"DEMO-J-{months_ago:02d}", recognized_on=month, amount=900000 + 11000 * (16 - months_ago),
                evidence="DEMO | Jurnal simulasi",
            )
            approve("revenue_actuals", entry, "recognize")

        batch = new_id(conn, s.imports, {
            "dataset": DATASET, "filename": "DEMO | Data simulasi internal", "sha256": SEED,
            "summary": {"state": "synthetic", "source": "scripts/intelligence_demo.py"},
        })
        log(conn, LOGIN, "seed-demo", "import_runs", batch)


def main():
    import argparse
    import secrets

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8022)
    parser.add_argument("--prepare", action="store_true", help="Siapkan database tanpa menjalankan server.")
    args = parser.parse_args()
    configure()
    from onwrd.cli import admin

    if not CREDENTIALS.exists():
        admin(LOGIN, secrets.token_urlsafe(24), automatic=True, credential_file=CREDENTIALS)
    seed()
    from scripts.intelligence_demo_corrections import prepare_corrections

    prepare_corrections(os.environ.pop("ONWRD_DEMO_VIEWER_PASSWORD", None))
    print(f"DEMO | Kredensial lokal: {CREDENTIALS.relative_to(ROOT)}")
    if not args.prepare:
        print(f"DEMO | http://127.0.0.1:{args.port}/")
        uvicorn.run("onwrd.app:app", host="127.0.0.1", port=args.port, access_log=False)


if __name__ == "__main__":
    main()
