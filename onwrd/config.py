import os
import ssl
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env", override=False)


def flag(name):
    return os.getenv(name, "").lower() in {"1", "true", "yes"}


def normalize_url(value):
    url = make_url(value)
    if url.drivername in {"postgres", "postgresql"}:
        url = url.set(drivername="postgresql+psycopg")
    if url.drivername not in {"sqlite", "postgresql+psycopg", "postgresql+pg8000"}:
        raise ValueError("Gunakan URL PostgreSQL/psycopg atau SQLite lokal.")
    return url


class Settings:
    def __init__(self):
        self.production = flag("VERCEL") or os.getenv("ONWRD_ENV") == "production"
        self.profile = os.getenv("ONWRD_DATASET", "production")
        if self.profile not in {"production", "demo"}:
            raise ValueError("ONWRD_DATASET harus production atau demo.")
        self.demo = self.profile == "demo"
        self.source_dir = (ROOT / os.getenv("ONWRD_SOURCE_DIR", "../FILES")).resolve()
        self.allow_remote_import = flag("ONWRD_ALLOW_REMOTE_IMPORT")
        self.local_dir = ROOT / ".local"
        local_main = self.local_dir / "onwrd.sqlite"
        local_demo = self.local_dir / "demo.sqlite"
        main = os.getenv("DATABASE_URL") or ("sqlite:///" + local_main.as_posix())
        demo = os.getenv("DEMO_DATABASE_URL") or ("sqlite:///" + local_demo.as_posix())
        self.main_url = normalize_url(main)
        self.database_url = normalize_url(demo) if self.demo else self.main_url
        if self.production and self.database_url.get_backend_name() != "postgresql":
            raise ValueError("Runtime produksi memerlukan URL PostgreSQL.")
        if self.demo:
            main_db = self.main_url
            demo_db = self.database_url
            if main_db.get_backend_name() != demo_db.get_backend_name():
                pass
            elif demo_db.get_backend_name() == "sqlite":
                if Path(main_db.database).resolve() == Path(demo_db.database).resolve():
                    raise ValueError("Database demo harus terpisah.")
            elif (
                (main_db.host or "").lower().replace("-pooler.", "."),
                main_db.database,
            ) == (
                (demo_db.host or "").lower().replace("-pooler.", "."),
                demo_db.database,
            ):
                raise ValueError("Database demo harus terpisah dari database utama.")
        direct = os.getenv("DIRECT_DATABASE_URL") if not self.demo else os.getenv("DIRECT_DEMO_DATABASE_URL")
        self.migration_url = normalize_url(direct) if direct else self.database_url

    @property
    def synthetic_demo(self):
        demo_db = self.local_dir / "intelligence-demo.sqlite"
        return (
            self.demo and not self.production and flag("ONWRD_SYNTHETIC_DEMO")
            and self.database_url.get_backend_name() == "sqlite" and not demo_db.is_symlink()
            and Path(self.database_url.database).resolve() == demo_db.resolve()
        )

    @property
    def local_database(self):
        return self.database_url.get_backend_name() == "sqlite" or self.database_url.host in {
            "localhost", "127.0.0.1", "::1",
        }


@lru_cache
def settings():
    return Settings()


def connect_options(url):
    if url.drivername == "postgresql+psycopg":
        return url, {"connect_timeout": 8, "prepare_threshold": None}
    if url.drivername == "postgresql+pg8000":
        if url.query.get("channel_binding") == "require":
            raise ValueError("Gunakan psycopg untuk koneksi yang memerlukan channel binding.")
        ssl_context = False if url.host in {"localhost", "127.0.0.1", "::1"} and not url.query.get("sslmode") else ssl.create_default_context()
        return url.difference_update_query(["sslmode", "channel_binding"]), {"timeout": 30, "ssl_context": ssl_context}
    return url, {}
