import logging

from fastapi import APIRouter, Depends, FastAPI, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from . import actions, analytics, auth, excel_api, personnel, records, schema as s, workload_fte
from .biu import invoice_issued, position
from .common import as_json, fail, log, one
from .config import ROOT, flag
from .db import connection, transaction
from .operations import generate_stages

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
    result = {"item": records.serialize(r, row), "related_counts": summary, "stages_completed": finished}
    if "project_stages" in summary:
        result["position"] = conn.scalar(select(position()).where(s.order.c.id == record_id))
    if user["role"] in s.RESOURCES["fte_observations"].readers:
        result["source_fte_rows"] = conn.scalar(select(func.count()).select_from(s.fte_order_link).where(
            s.fte_order_link.c.order_id == record_id,
        ))
    if user["role"] in s.RESOURCES["assignments"].readers:
        result["team"] = [{key: member[key] for key in ("employee_id", "name", "role", "assigned_on")}
                          for member in personnel.order_team_rows(conn, row)]
        t = s.order_team.c
        result["previous_team"] = [dict(member) for member in conn.execute(select(
            s.employee.c.name, t.role, t.assigned_on, t.released_on,
        ).select_from(s.order_team.join(s.employee)).where(t.order_id == record_id, t.released_on.is_not(None))
          .order_by(t.released_on.desc(), t.id.desc()).limit(50)).mappings()]
    return as_json(result)



@api.get("/orders/{record_id}/tracking")
def tracking_template(record_id: int, conn=Depends(connection), user=Depends(auth.current_user)):
    records.resource_for("project_stages", user)
    order = one(conn, s.order, record_id)
    observed = conn.execute(select(s.stage).where(s.stage.c.order_id == record_id)).mappings().all()
    by_step = {r["step_id"]: r for r in observed}
    active = conn.scalar(select(position()).where(s.order.c.id == record_id))
    steps = conn.execute(select(s.workflow_step).where(
        s.workflow_step.c.workflow_id == order["workflow_id"], s.workflow_step.c.archived.is_(False),
    ).order_by(s.workflow_step.c.sequence)).mappings().all() if order["workflow_id"] else []
    rows = []
    for step in steps:
        row = by_step.get(step["id"])
        status = row["status"] if row else "Belum tercatat"
        if step["milestone"] == "invoicing" and active == "Invoicing":
            status = "Invoicing"
        rows.append({
            "id": row["id"] if row else None, "step_id": step["id"], "sequence": step["sequence"],
            "name": step["name"], "optional": step["optional"], "status": status,
            "started_on": row["started_on"] if row else None, "target_on": row["target_on"] if row else None,
            "completed_on": row["completed_on"] if row else None,
        })
    return {"position": active, "rows": rows, "can_activate": order["status"] in {"baru", "berjalan"}
            and user["role"] in s.RESOURCES["project_stages"].writers and any(r["id"] is None for r in rows)}


@api.post("/orders/{record_id}/tracking")
def track_order(record_id: int, user=Depends(auth.current_user)):
    records.resource_for("project_stages", user, True)
    with transaction() as conn:
        order = one(conn, s.order, record_id, lock=True)
        if order["status"] in {"selesai", "batal"} or not order["workflow_id"]:
            fail("Order ini belum memiliki workflow aktif atau sudah ditutup.", 409)
        generate_stages(conn, record_id, order)
        log(conn, user["username"], "activate-workflow", "orders", record_id)
    return {"order_id": record_id}


@api.get("/project-progress")
def project_progress(
    sc: analytics.Scope = Depends(analytics.scope), q: str = Query("", max_length=100),
    invoiced: bool = False, limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0, le=1000000),
    conn=Depends(connection), user=Depends(auth.current_user),
):
    records.resource_for("project_stages", user)
    order, customer, portfolio = s.order.c, s.customer.c, s.portfolio.c
    terms = analytics.order_terms(sc)
    if q.strip():
        terms.append(order.erp_no.icontains(q.strip(), autoescape=True) |
                     customer.name.icontains(q.strip(), autoescape=True))
    if invoiced:
        terms.extend((order.status.not_in(("selesai", "batal")), invoice_issued(order)))
    source = s.order.join(s.customer).join(s.portfolio)
    effective_date = func.coalesce(order.received_on, order.source_seen_on)
    page = conn.execute(select(
        order.id, order.erp_no, order.title, portfolio.code.label("portfolio"),
        customer.name.label("customer"), effective_date.label("reference_date"), position(order).label("position"),
    ).select_from(source).where(*terms).order_by(
        effective_date.desc().nulls_last(), order.id.desc(),
    ).limit(limit).offset(offset)).mappings().all()
    total = conn.scalar(select(func.count()).select_from(source).where(*terms))
    return as_json({"items": [dict(row) for row in page], "total": total})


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


for route in (auth.router, records.router, actions.router, analytics.router, personnel.router, workload_fte.router, excel_api.router):
    api.include_router(route)
app.include_router(api)
dist = ROOT / "frontend" / "dist"
if dist.is_dir() or flag("VERCEL"):
    app.frontend("/", directory=dist, fallback=None, check_dir=False)
