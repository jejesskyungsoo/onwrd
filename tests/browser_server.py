"""Start a separate test server with a disposable local database."""

import os
from tempfile import TemporaryDirectory

from alembic import command
from alembic.config import Config
import uvicorn

from onwrd.config import ROOT, settings


def main():
    working = ROOT / ".local"
    working.mkdir(exist_ok=True)
    with TemporaryDirectory(prefix="onwrd-browser-", dir=working) as tmp:
        path = os.path.join(tmp, "test.sqlite").replace("\\", "/")
        env = dict(DATABASE_URL="sqlite:///" + path, DIRECT_DATABASE_URL="sqlite:///" + path,
                   ONWRD_DATASET="production", ONWRD_ENV="local")
        os.environ.update(env)
        os.environ.pop("VERCEL", None)
        settings.cache_clear()
        from onwrd.cli import admin

        command.upgrade(Config("alembic.ini"), "head")
        admin("admin", os.environ["ONWRD_E2E_PASSWORD"])
        uvicorn.run("onwrd.app:app", host="127.0.0.1", port=8011, access_log=False)


if __name__ == "__main__":
    main()
