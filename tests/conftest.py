import os
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from onwrd.app import app
from onwrd.auth import password_hash
from onwrd.config import connect_options, normalize_url, settings
from onwrd.db import engine, transaction
from onwrd.schema import users

TEST_PASSWORD = "unit-integration-only-2026"


@pytest.fixture
def client(tmp_path, monkeypatch):
    pg = os.getenv("ONWRD_TEST_PG_URL")
    admin_db = None
    target = "onwrd_test_" + uuid4().hex
    if pg:
        url = normalize_url(pg)
        if url.host not in {"localhost", "127.0.0.1", "::1"}:
            raise ValueError("Pengujian ini hanya dapat membuat database sementara pada loopback.")
        admin_url, options = connect_options(url.set(database="postgres"))
        admin_db = create_engine(admin_url, connect_args=options, isolation_level="AUTOCOMMIT")
        with admin_db.connect() as management:
            management.exec_driver_sql(f"CREATE DATABASE {target} TEMPLATE template0 ENCODING 'UTF8' LC_COLLATE 'C' LC_CTYPE 'C'")
        bench = url.set(database=target).render_as_string(hide_password=False)
        demo = url.set(database=target + "_production").render_as_string(hide_password=False)
    else:
        bench = "sqlite:///" + (tmp_path / "test.sqlite").as_posix()
        demo = "sqlite:///" + (tmp_path / "prod.sqlite").as_posix()
    monkeypatch.setenv("ONWRD_ENV", "local")
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.setenv("ONWRD_DATASET", "production")
    monkeypatch.setenv("DATABASE_URL", bench)
    monkeypatch.setenv("DIRECT_DATABASE_URL", bench)
    monkeypatch.setenv("DEMO_DATABASE_URL", demo)
    settings.cache_clear()
    engine.cache_clear()
    try:
        command.upgrade(Config("alembic.ini"), "head")
        with transaction() as conn:
            digest = password_hash(TEST_PASSWORD)
            for role in ("admin", "manager", "coordinator", "pic", "reviewer", "finance", "bd"):
                conn.execute(users.insert().values(username=role, name="QA " + role, role=role, password_hash=digest))
        with TestClient(app) as browser:
            response = browser.post("/api/auth/login", json={"username": "admin", "password": TEST_PASSWORD})
            assert response.status_code == 200, response.text
            yield browser
    finally:
        engine().dispose()
        engine.cache_clear()
        settings.cache_clear()
        if admin_db:
            with admin_db.connect() as management:
                management.exec_driver_sql(f"DROP DATABASE {target}")
            admin_db.dispose()
