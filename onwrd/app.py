import logging

from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from . import actions, analytics, auth, excel_api, records, schema as s
from .common import as_json, one
from .config import ROOT, flag
from .db import connection

logger = logging.getLogger("onwrd")
app = FastAPI(title="ONWRD", version="0.1.0", docs_url=None, redoc_url=None, openapi_url=None)
api = APIRouter(prefix="/api")


@app.middleware("http")
async def protect(request: Request, call_next):
    if request.url.path.startswith("/api"):
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            fetch = request.headers.get("sec-fetch-site")
            if fetch in {"cross-site", "same-site"}:
                return JSONResponse({"detail": "Gunakan asal yang sama untuk perubahan data."}, status_code=403)
            if request.headers.get("content-length", "").isdigit() and int(request.headers["content-length"]) > 4_000_000:
                return JSONResponse({"detail": "Ukuran permintaan melebihi batas."}, status_code=413)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
    else:
        response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    return response


@app.exception_handler(IntegrityError)
def invalid_relation(_, error):
    logger.info("Database constraint rejected a record (%s)", type(error.orig).__name__)
    return JSONResponse({"detail": "Nilai unik atau relasi yang digunakan tidak valid."}, status_code=409)


@app.exception_handler(SQLAlchemyError)
def unavailable(_, error):
    logger.error("Database operation failed (%s)", type(error).__name__)
    return JSONResponse({"detail": "Database gagal memproses permintaan. Coba kembali."}, status_code=503)


@api.get("/health")
def health(conn=Depends(connection)):
    conn.execute(text("SELECT 1"))
    return {"status": "ok", "application": "ONWRD", "database": conn.dialect.name}


@api.get("/orders/{record_id}/context")
def order_context(record_id: int, conn=Depends(connection), user=Depends(auth.current_user)):
    r = records.resource_for("orders", user)
    row = one(conn, s.order, record_id, include_archived=True)
    links = [
        "applications", "products", "project_stages", "documents", "issues", "assignments", "pad", "invoices",
    ]
    summary = {}
    for name in links:
        child = s.RESOURCES[name]
        if user["role"] not in child.readers:
            continue
        t = child.table
        archived = [t.c.archived.is_(False)] if child.archive else []
        summary[name] = conn.scalar(select(func.count()).select_from(t).where(t.c.order_id == record_id, *archived))
    finished = conn.scalar(select(func.count()).select_from(s.stage).where(
        s.stage.c.order_id == record_id, s.stage.c.status == "selesai",
    )) if "project_stages" in summary else None
    return as_json({"item": records.serialize(r, row), "related_counts": summary, "stages_completed": finished})


@api.get("/units")
def units(user=Depends(auth.current_user), conn=Depends(connection)):
    records.resource_for("revenue_ledger", user)
    return conn.execute(select(s.ledger.c.unit).distinct().order_by(s.ledger.c.unit)).scalars().all()


@api.get("/document-checklist")
def checklist(user=Depends(auth.current_user), conn=Depends(connection)):
    records.resource_for("documents", user)
    c = s.document.c
    pairs = dict(conn.execute(select(c.status, func.count()).where(
        c.archived.is_(False), c.required.is_(True), c.applicable.is_(True),
    ).group_by(c.status)).all())
    total = sum(pairs.values())
    valid = pairs.get("disetujui", 0)
    return {"required": total, "approved": valid, "rate": 100 * valid / total if total else None}


for route in (auth.router, records.router, actions.router, analytics.router, excel_api.router):
    api.include_router(route)
app.include_router(api)
dist = ROOT / "frontend" / "dist"
if dist.is_dir() or flag("VERCEL"):
    app.frontend("/", directory=dist, fallback=None, check_dir=False)
