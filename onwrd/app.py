import logging

from fastapi import APIRouter, Depends, FastAPI, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from . import actions, actual_workload, analytics, auth, capacity, commercial, continuity, excel_api, forecast, governance, personnel, personnel_history, records, schema as s, workload_fte
from .access import visible
from .order_finance import billing_for_orders
from .biu import invoice_issued, operational_position, order_number, order_period, position, progress_state, result_order_id
from .common import as_json, can_access, fail, local_today, log, one
from .config import ROOT, flag
from .db import connection, transaction
from .operations import SIINAS_SERVICE_CODES, generate_stages, order_uses_siinas, tkdn_schedule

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
        "applications", "products", "project_stages", "documents", "issues", "assignments", "pad", "invoices", "certificates",
    ]
    summary = {}
    for name in links:
        child = s.RESOURCES[name]
        if not can_access(child, user):
            continue
        t = child.table
        archived = [t.c.archived.is_(False)] if child.archive else []
        linked = result_order_id() if t is s.certificate else t.c.order_id
        summary[name] = conn.scalar(select(func.count()).select_from(t).where(linked == record_id, visible(t), *archived))
    finished = conn.scalar(select(func.count()).select_from(s.stage).where(
        s.stage.c.order_id == record_id, s.stage.c.status == "selesai",
    )) if "project_stages" in summary else None
    result = {"item": records.serialize(r, row), "related_counts": summary, "stages_completed": finished,
              "uses_siinas": order_uses_siinas(conn, row)}
    if can_access(s.RESOURCES["task_letters"], user):
        result["has_tkdn_letters"] = conn.scalar(select(s.service.c.id).where(
            s.service.c.id == row["service_id"], s.service.c.code.in_(SIINAS_SERVICE_CODES),
        )) is not None
    if "project_stages" in summary:
        op, combined, state = conn.execute(select(
            operational_position(), position(), progress_state(),
        ).where(s.order.c.id == record_id)).one()
        result.update(operational_position=op, position=combined, registration_state=state,
                      tkdn_schedule=tkdn_schedule(conn, row))
    p, catalog = s.product.c, s.work_catalog.c
    result["product_types"] = conn.scalar(select(func.count(func.distinct(
        func.lower(func.trim(func.coalesce(catalog.name, p.name))),
    ))).select_from(s.product.outerjoin(s.work_catalog, p.catalog_product_id == catalog.id)).where(
        p.order_id == record_id, p.archived.is_(False), visible(s.product),
    )) if "products" in summary else None
    if can_access(s.RESOURCES["invoices"], user):
        result["billing"] = billing_for_orders(conn, [row], local_today()).get(record_id)
    if can_access(s.RESOURCES["fte_observations"], user):
        result["source_fte_rows"] = conn.scalar(select(func.count()).select_from(s.fte_order_link).where(
            s.fte_order_link.c.order_id == record_id,
        ))
    if can_access(s.RESOURCES["assignments"], user):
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
    active, invoiced, op = conn.execute(select(position(), invoice_issued(), operational_position()).where(s.order.c.id == record_id)).one()
    steps = conn.execute(select(s.workflow_step).where(
        s.workflow_step.c.workflow_id == order["workflow_id"], s.workflow_step.c.archived.is_(False),
    ).order_by(s.workflow_step.c.sequence)).mappings().all() if order["workflow_id"] else []
    rows = []
    for step in steps:
        row = by_step.get(step["id"])
        status = row["status"] if row else "Belum tercatat"
        rows.append({
            "id": row["id"] if row else None, "step_id": step["id"], "sequence": step["sequence"],
            "name": step["name"], "optional": step["optional"], "status": status, "milestone": step["milestone"],
            "started_on": row["started_on"] if row else None, "target_on": row["target_on"] if row else None,
            "completed_on": row["completed_on"] if row else None,
        })
    return {"position": active, "operational_position": op, "invoiced": invoiced,
            "rows": rows, "can_activate": order["status"] in {"baru", "berjalan"}
            and can_access(s.RESOURCES["project_stages"], user, True) and any(r["id"] is None for r in rows)}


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
    invoiced: bool = False, registration: str | None = None, billing_only: bool = False,
    limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0, le=1000000),
    conn=Depends(connection), user=Depends(auth.current_user),
):
    records.resource_for("invoices" if billing_only else "project_stages", user)
    order, customer, portfolio = s.order.c, s.customer.c, s.portfolio.c
    terms = analytics.order_terms(sc)
    if billing_only:
        terms.extend((order.erp_no.is_not(None), order.status != "batal"))
    if registration:
        if registration not in {"draf", "belum_mulai", "aktif", "historis", "selesai", "batal"}:
            fail("Kategori pencatatan order tidak tersedia.")
        terms.append(progress_state() == registration)
    if q.strip():
        terms.append(order_number().icontains(q.strip(), autoescape=True) |
                     customer.name.icontains(q.strip(), autoescape=True))
    if invoiced:
        terms.extend((order.status.not_in(("selesai", "batal")), invoice_issued(order)))
    source = s.order.join(s.customer).join(s.portfolio)
    effective_date = order_period(order)
    page = conn.execute(select(
        order.id, order.erp_no, order.title, portfolio.code.label("portfolio"),
        customer.name.label("customer"), effective_date.label("reference_date"), position(order).label("position"),
        operational_position(order).label("operational_position"), progress_state(order).label("registration_state"),
        order_number().label("order_number"), invoice_issued(order).label("invoiced"), order.contract_value,
        order.status, order.report_ready_on, order.pic_id, order.target_on,
    ).select_from(source).where(*terms).order_by(
        effective_date.desc().nulls_last(), order.id.desc(),
    ).limit(limit).offset(offset)).mappings().all()
    total = conn.scalar(select(func.count()).select_from(source).where(*terms))
    items = [dict(row) for row in page]
    if can_access(s.RESOURCES["invoices"], user):
        billing = billing_for_orders(conn, items, local_today())
        for item in items:
            item["billing"] = billing.get(item["id"])
    for item in items:
        item.pop("contract_value")
    return as_json({"items": items, "total": total})


@api.get("/dashboard/drafts")
def dashboard_drafts(
    sc: analytics.Scope = Depends(analytics.scope), limit: int = Query(25, ge=1, le=100),
    offset: int = Query(0, ge=0, le=1000000), conn=Depends(connection), user=Depends(auth.current_user),
):
    records.resource_for("orders", user)
    o, customer = s.order.c, s.customer.c
    terms = [*analytics.order_terms(sc), o.erp_no.is_(None), o.status != "batal"]
    rows = conn.execute(select(o, customer.name.label("customer")).select_from(s.order.join(s.customer))
                        .where(*terms).order_by(o.id.desc()).limit(limit).offset(offset)).mappings().all()
    return as_json({
        "items": [{"id": row["id"], "draft_no": row["draft_no"], "customer": row["customer"],
                   "people": sorted({member["name"] for member in personnel.order_team_rows(conn, row)})}
                  for row in rows],
        "total": conn.scalar(select(func.count()).select_from(s.order).where(*terms)),
    })


@api.get("/units")
def units(user=Depends(auth.current_user), conn=Depends(connection)):
    records.resource_for("orders", user)
    historical = set(conn.scalars(select(s.ledger.c.unit).where(visible(s.ledger)).distinct())) if (
        can_access(s.RESOURCES["revenue_ledger"], user)
    ) else set()
    names = set(conn.scalars(select(s.unit.c.name).where(s.unit.c.archived.is_(False), visible(s.unit))))
    return sorted(historical | names)


@api.get("/document-checklist")
def checklist(user=Depends(auth.current_user), conn=Depends(connection)):
    records.resource_for("documents", user)
    c = s.document.c
    pairs = dict(conn.execute(select(c.status, func.count()).where(
        c.archived.is_(False), c.required.is_(True), c.applicable.is_(True), visible(s.document),
    ).group_by(c.status)).all())
    total = sum(pairs.values())
    valid = pairs.get("disetujui", 0)
    return {"required": total, "approved": valid, "rate": 100 * valid / total if total else None}


for route in (auth.router, records.router, actions.router, analytics.router, personnel.router,
              actual_workload.router, capacity.router, continuity.router, commercial.router, forecast.router, governance.router, workload_fte.router, personnel_history.router, excel_api.router):
    api.include_router(route)
app.include_router(api)
dist = ROOT / "frontend" / "dist"
if dist.is_dir() or flag("VERCEL"):
    @app.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
    @app.api_route("/index.html", methods=["GET", "HEAD"], include_in_schema=False)
    def frontend_index():
        index = dist / "index.html"
        if not index.is_file():
            fail("Build frontend ONWRD belum tersedia.", 503)
        # A deployment can reuse the file timestamp and size with different asset names.
        return HTMLResponse(index.read_bytes(), headers={"Cache-Control": "no-store"})

    app.frontend("/", directory=dist, fallback=None, check_dir=False)
