from contextlib import contextmanager
from functools import lru_cache

from sqlalchemy import create_engine, event
from sqlalchemy.pool import NullPool

from .config import connect_options, settings


@lru_cache
def engine():
    config = settings()
    url = config.database_url
    if url.get_backend_name() == "sqlite":
        if url.database != ":memory:":
            config.local_dir.mkdir(exist_ok=True)
        db = create_engine(url, connect_args={"check_same_thread": False, "timeout": 15})

        @event.listens_for(db, "connect")
        def sqlite_options(conn, _):
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute("PRAGMA journal_mode = WAL")

        return db

    url, connect_args = connect_options(url)
    options = {"connect_args": connect_args}
    if config.production or "-pooler" in (url.host or ""):
        options["poolclass"] = NullPool
    else:
        options.update(pool_pre_ping=True, pool_size=4, max_overflow=2)
    return create_engine(url, **options)


@contextmanager
def transaction():
    with engine().begin() as conn:
        if conn.dialect.name == "sqlite":
            conn.exec_driver_sql("BEGIN IMMEDIATE")
        yield conn


def connection():
    with engine().connect() as conn:
        yield conn
