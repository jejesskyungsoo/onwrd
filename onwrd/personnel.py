"""Order responsibility, weighted workload, and evidence-based personnel ranking."""

from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal, ROUND_DOWN

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Date, Integer, Numeric, and_, exists, func, literal, or_, select, union_all

from . import schema as s
from .access import visible
from .actual_workload import actual_work, period
from .biu import order_number
from .auth import current_user
from .common import allowed, as_json, fail, local_today, log, one, parse_field
from .db import connection

router = APIRouter(prefix="/personnel", tags=["personnel"])
OPEN = ("baru", "berjalan")
ZERO = Decimal(0)
HUNDRED = Decimal(100)
MICRO = Decimal("0.000001")
LEVEL_FIELDS = dict(zip(s.COMPLEXITIES, ("light", "medium", "complex")))


def role_name(value):
    normalized = (value or "").strip().casefold()
    return {"pic": "PIC", "assessor": "Assessor", "asesor": "Assessor"}.get(normalized, value)


def policy(conn):
    return dict(conn.execute(select(s.workload_policy).where(s.workload_policy.c.id == 1)).mappings().one())


def validate_policy(values):
    if not 0 < values["light"] <= values["medium"] <= values["complex"]:
        fail("Gunakan bobot positif berurutan untuk ringan, sedang, dan kompleks.")
    if not 0 < values["low_points"] < values["high_points"]:
        fail("Batas poin rendah harus positif dan lebih kecil dari batas tinggi.")
    if not 0 < values["low_percent"] < values["high_percent"] <= 100:
        fail("Gunakan batas persentase berurutan antara 0 dan 100.")
    weights = [values[key + "_weight"] for key in ("availability", "experience", "competence")]
    if min(weights) <= 0 or sum(weights) != 100:
        fail("Ketiga bobot rekomendasi harus positif dan berjumlah 100%.")
    if values["experience_target"] <= 0:
        fail("Target pengalaman harus lebih besar dari nol.")


def validate_catalog(conn, service_id, work_type_id, catalog_product_id):
    selected = {}
    for ident, kind in ((work_type_id, "jenis pekerjaan"), (catalog_product_id, "produk")):
        if ident:
            row = one(conn, s.work_catalog, ident)
            if row["kind"] != kind or row["service_id"] != service_id:
                fail(f"Pilih {kind} dari katalog layanan yang sama.")
            selected[kind] = row
    return selected


def parse_order_requirements(value):
    if not isinstance(value, list) or len(value) > 50:
        fail("Gunakan daftar maksimal 50 syarat kompetensi per order.")
    rows = []
    seen = set()
    for item in value:
        if not isinstance(item, dict) or set(item) - {"name", "assignment_role", "certificate_required"}:
            fail("Format syarat kompetensi order tidak valid.")
        name = parse_field(s.f("name", "Nama kompetensi", required=True), item.get("name"))
        role = item.get("assignment_role", "semua")
        if role not in ("semua", *s.TEAM_ROLES):
            fail("Pilih peran yang memerlukan kompetensi.")
        certificate = parse_field(s.f("certificate_required", "Sertifikat wajib", "boolean", required=True),
                                  item.get("certificate_required", False))
        key = (name.casefold(), role)
        if key in seen:
            fail("Syarat kompetensi yang sama sudah tercatat untuk peran ini.")
        seen.add(key)
        rows.append({"name": name, "assignment_role": role, "certificate_required": certificate})
    return rows


def order_requirements(conn, order_id):
    req = s.order_requirement.c
    return [dict(row) for row in conn.execute(select(req.name, req.assignment_role, req.certificate_required)
                                            .where(req.order_id == order_id).order_by(req.id)).mappings()]


def save_order_requirements(conn, order_id, requirements, actor):
    table = s.order_requirement
    conn.execute(table.delete().where(table.c.order_id == order_id))
    if requirements:
        conn.execute(table.insert(), [dict(row, order_id=order_id) for row in requirements])
    log(conn, actor, "order-competencies", "orders", order_id, detail={"requirements": requirements})


def product_scope(conn, service_id, product_id=None, *, order_id=None, names=()):
    catalog = s.work_catalog.c
    entries = [(product_id, None)] if product_id else []
    if order_id is not None:
        p = s.product.c
        entries.extend(conn.execute(select(p.catalog_product_id, p.name).where(
            p.order_id == order_id, p.archived.is_(False), visible(s.product),
        )).all())
    entries.extend((None, name) for name in names)
    if not entries:
        return [], []
    by_id = {row["id"]: row for row in conn.execute(select(s.work_catalog).where(
        catalog.service_id == service_id, catalog.kind == "produk", catalog.archived.is_(False),
    )).mappings()}
    by_name = defaultdict(list)
    for row in by_id.values():
        by_name[row["name"].strip().casefold()].append(row)
    matched, unmapped = {}, {}
    for ident, name in entries:
        namesakes = by_name.get((name or "").strip().casefold(), ())
        row = by_id.get(ident) if ident else None
        if not ident and len(namesakes) == 1:
            row = namesakes[0]
        if row:
            matched[row["id"]] = row
        elif name:
            unmapped[name.strip().casefold()] = name.strip()
    return list(matched.values()), list(unmapped.values())


def requirements_for(conn, service_id, work_type_id, product_ids, role, additional=()):
    req = s.service_requirement.c
    rows = conn.execute(select(req.name, req.assignment_role, req.certificate_required).where(
        req.service_id == service_id, req.archived.is_(False),
        or_(req.work_type_id.is_(None), req.work_type_id == work_type_id),
        or_(req.catalog_product_id.is_(None), req.catalog_product_id.in_(product_ids)),
    ).order_by(req.id)).mappings().all()
    matched = {}
    for row in (*rows, *additional):
        scoped_role = row["assignment_role"]
        if scoped_role in (None, "semua") or role_name(scoped_role) == role_name(role):
            key = row["name"].casefold()
            matched[key] = {"name": row["name"], "service_id": service_id, "certificate": row["certificate_required"] or
                           matched.get(key, {}).get("certificate", False)}
    return matched


def assignment_requirements(conn, order_id, service_id, work_type_id, catalog_product_id, role, *, assigned_product=None):
    if assigned_product is None:
        products, _ = product_scope(conn, service_id, catalog_product_id, order_id=order_id)
    else:
        product_id, name = assigned_product
        products, _ = product_scope(conn, service_id, product_id, names=() if product_id else (name,))
    return requirements_for(conn, service_id, work_type_id, [product["id"] for product in products],
                            role, order_requirements(conn, order_id))

def evaluate_competence(requirements, records, start, end):
    if not requirements:
        return {"status": "belum tersedia", "score": None, "matched": [], "missing": [], "required": [],
                "reason": "Syarat kompetensi belum dipetakan pada layanan atau produk ini."}
    matched = []
    missing = []
    incomplete = False
    for key, requirement in requirements.items():
        same = [row for row in records if row["name"].casefold() == key and row.get("service_id") in (None, requirement.get("service_id"))]
        certificate = requirement["certificate"]
        verified = any(
            row.get("validation_state") not in {"belum_divalidasi", "dicabut"} and row["issued_on"] and row["issued_on"] <= start
            and (row["expires_on"] >= end if row["expires_on"] else not certificate)
            and (not certificate or row["certificate_no"])
            for row in same
        )
        if verified:
            matched.append(requirement["name"])
        else:
            missing.append(requirement["name"])
            incomplete |= any(not r["issued_on"] or (certificate and (not r["certificate_no"] or not r["expires_on"]))
                              for r in same)
    required = [r["name"] for r in requirements.values()]
    if not records or (not matched and incomplete):
        return {"status": "belum tersedia", "score": None, "matched": matched, "missing": missing,
                "required": required, "reason": "Bukti kompetensi yang berlaku belum lengkap."}
    score = HUNDRED * len(matched) / len(requirements)
    return {"status": "sesuai" if not missing else "sebagian" if matched else "tidak sesuai",
            "score": score, "matched": matched, "missing": missing, "required": required, "reason": None}


def competence_rows(conn, employee_ids):
    if not employee_ids:
        return {}
    result = defaultdict(list)
    c = s.competency.c
    for row in conn.execute(select(
        c.employee_id, c.name, c.category, c.certificate_no, c.issued_on, c.expires_on, c.service_id, c.validation_state,
    ).where(c.employee_id.in_(employee_ids), c.archived.is_(False)).order_by(c.name, c.id)).mappings():
        result[row["employee_id"]].append(row)
    return result


def order_team_rows(conn, order):
    t, employee = s.order_team.c, s.employee.c
    rows = conn.execute(select(s.order_team, employee.name.label("name")).join(s.employee).where(
        t.order_id == order["id"], t.released_on.is_(None),
    ).order_by(t.sequence, t.id)).mappings().all()
    team = [dict(row) for row in rows]
    if order["pic_id"] and not any(row["employee_id"] == order["pic_id"] and row["role"] == "PIC" for row in team):
        label = conn.scalar(select(employee.name).where(employee.id == order["pic_id"]))
        team.insert(0, {"employee_id": order["pic_id"], "name": label, "role": "PIC", "contribution": None,
                        "reason": None, "assigned_on": None, "source": "PIC lama"})
    return team


def is_order_pic(order, employee_id):
    t, a = s.order_team.c, s.assignment.c
    return or_(
        order.pic_id == employee_id,
        exists(select(t.id).where(t.order_id == order.id, t.employee_id == employee_id,
                                  t.role == "PIC", t.released_on.is_(None))),
        exists(select(a.id).where(a.order_id == order.id, a.employee_id == employee_id, a.archived.is_(False),
                                  func.lower(func.trim(a.assignment_role)) == "pic",
                                  or_(a.status == "disetujui", and_(a.status == "berakhir", order.status == "selesai")))),
    )


def approved_roles(conn, order_id):
    a = s.assignment.c
    return {(row.employee_id, role_name(row.assignment_role)) for row in conn.execute(select(
        a.employee_id, a.assignment_role,
    ).where(a.order_id == order_id, a.archived.is_(False), a.status == "disetujui"))}


def validate_st_role(conn, order, employee_id, role):
    if role_name(role) not in s.TEAM_ROLES or policy(conn)["allow_dual_role"]:
        return
    roles = approved_roles(conn, order["id"]) | {(row["employee_id"], row["role"])
                                                   for row in order_team_rows(conn, order)}
    requested = (employee_id, role_name(role))
    if requested not in roles and any(ident == employee_id and previous in s.TEAM_ROLES for ident, previous in roles):
        fail("Kebijakan saat ini meminta personel berbeda untuk peran PIC dan Assessor.", 409)


def parse_team(value):
    if not isinstance(value, list) or len(value) > 200:
        fail("Gunakan daftar maksimal 200 penugasan.")
    result = []
    used = set()
    for item in value:
        if not isinstance(item, dict) or set(item) - {"employee_id", "role", "contribution", "reason"}:
            fail("Format penugasan tidak valid.")
        employee = parse_field(s.ref("employee_id", "Personel", "employees", required=True), item.get("employee_id"))
        role = item.get("role")
        if role not in s.TEAM_ROLES:
            fail("Pilih peran PIC atau Assessor.")
        pair = (employee, role)
        if pair in used:
            fail("Personel yang sama hanya dapat dipilih sekali pada peran yang sama.")
        used.add(pair)
        contribution = parse_field(s.f("contribution", "Kontribusi", "number"), item.get("contribution"))
        if contribution is not None and contribution <= 0:
            fail("Kontribusi harus lebih besar dari nol.")
        reason = parse_field(s.f("reason", "Alasan pemilihan"), item.get("reason"))
        result.append({"employee_id": employee, "role": role, "contribution": contribution, "reason": reason})
    return result


def team_signature(team):
    keys = ("employee_id", "role", "contribution", "reason")
    return [tuple(row.get(key) for key in keys) for row in team]


def order_team_change(conn, body, old=None):
    changes = dict(body)
    explicit = "team" in changes
    if not explicit and "pic_id" not in changes:
        return changes, None
    current = order_team_rows(conn, old) if old else []
    if explicit:
        selected = parse_team(changes.pop("team"))
    else:
        primary = parse_field(s.ref("pic_id", "PIC utama", "employees"), changes["pic_id"])
        if old and primary == old["pic_id"]:
            return changes, None
        selected = [dict(row) for row in current if row["role"] != "PIC" or row["employee_id"] != old["pic_id"]]
        if primary:
            existing = next((row for row in selected if row["role"] == "PIC" and row["employee_id"] == primary), None)
            if existing:
                selected.remove(existing)
            selected.insert(0, existing or {"employee_id": primary, "role": "PIC", "contribution": None, "reason": None})
    primary = next((row["employee_id"] for row in selected if row["role"] == "PIC"), None)
    if explicit and "pic_id" in changes and parse_field(s.ref("pic_id", "PIC utama", "employees"), changes["pic_id"]) != primary:
        fail("PIC utama harus sesuai dengan PIC pertama pada tim order.")
    changes["pic_id"] = primary
    if old and team_signature(current) == team_signature(selected):
        return changes, None
    if (old or selected) and changes.get("status", old["status"] if old else "baru") not in OPEN:
        fail("Tim hanya dapat diubah pada order baru atau berjalan.", 409)

    ids = sorted({row["employee_id"] for row in selected})
    e = s.employee.c
    if ids:
        enabled = set(conn.scalars(select(e.id).where(e.id.in_(ids), e.archived.is_(False), visible(s.employee)).order_by(e.id).with_for_update()))
        if set(ids) != enabled:
            fail("Tim memuat personel yang sudah diarsipkan atau tidak terdaftar.")
    if not policy(conn)["allow_dual_role"]:
        official = approved_roles(conn, old["id"]) if old else set()
        previous = official | {(row["employee_id"], row["role"]) for row in current}
        updated = official | {(row["employee_id"], row["role"]) for row in selected}
        before = Counter(ident for ident, role in previous if role in s.TEAM_ROLES)
        after = Counter(ident for ident, role in updated if role in s.TEAM_ROLES)
        if any(count > 1 and before[ident] < count for ident, count in after.items()):
            fail("Kebijakan saat ini meminta personel berbeda untuk peran PIC dan Assessor.")
    return changes, selected


def save_order_team(conn, order_id, selected, actor):
    t = s.order_team.c
    before = {(row["employee_id"], row["role"]): row for row in conn.execute(select(s.order_team).where(
        t.order_id == order_id, t.released_on.is_(None),
    )).mappings()}
    today = local_today()
    for sequence, row in enumerate(selected, 1):
        ident, role = row["employee_id"], row["role"]
        previous = before.pop((ident, role), None)
        values = {"sequence": sequence, "contribution": row.get("contribution"), "reason": row.get("reason")}
        if previous:
            if any(previous[key] != value for key, value in values.items()):
                conn.execute(s.order_team.update().where(t.id == previous["id"]).values(**values))
        else:
            conn.execute(s.order_team.insert().values(
                **values, order_id=order_id, employee_id=ident, role=role, assigned_on=today,
            ))
    if before:
        conn.execute(s.order_team.update().where(t.id.in_([row["id"] for row in before.values()])).values(released_on=today))
    log(conn, actor, "order-team", "orders", order_id, detail={
        "team": [dict(employee_id=row["employee_id"], role=row["role"], contribution=row.get("contribution"),
                      reason=row.get("reason")) for row in selected],
        "released": [{"employee_id": ident, "role": role} for ident, role in before],
    })


def order_weight(complexity, settings):
    return settings[LEVEL_FIELDS[complexity or "sedang"]]


def allocate(weight, members, settings):
    if not members:
        return {}
    factors = {ident: sum((r["contribution"] or ZERO for r in rows), ZERO) for ident, rows in members.items()}
    explicit = settings["allocation"] == "kontribusi" and all(factors.values())
    factors = factors if explicit else dict.fromkeys(factors, Decimal(1))
    total = sum(factors.values())
    shares = {ident: (weight * factor / total).quantize(MICRO, rounding=ROUND_DOWN)
              for ident, factor in sorted(factors.items())}
    shares[next(reversed(shares))] += weight - sum(shares.values())
    return shares


def load_level(weight, capacity, settings):
    if capacity:
        relative = HUNDRED * weight / capacity
        low, high, denominator = settings["low_percent"], settings["high_percent"], capacity
    else:
        relative = weight
        low, high, denominator = settings["low_points"], settings["high_points"], settings["high_points"]
    level = "Tinggi" if relative >= high else "Rendah" if relative < low else "Sedang"
    return {"status": level, "availability": max(ZERO, HUNDRED * (1 - weight / denominator)),
            "capacity_percent": relative if capacity else None}


def participation():
    t, a, o = s.order_team.c, s.assignment.c, s.order.c
    return union_all(
        select(t.order_id, t.employee_id, t.role, t.assigned_on.label("start_on"),
               literal(None, Date).label("end_on"), literal(None, Integer).label("product_id"),
               literal("Tim order").label("source"), literal(True).label("responsible"), t.contribution)
        .where(t.released_on.is_(None)),
        select(a.order_id, a.employee_id, a.assignment_role, a.start_on, a.end_on, a.product_id, literal("ST"),
               a.status == "disetujui", literal(None, Numeric))
        .where(a.archived.is_(False), a.status.in_(("disetujui", "berakhir"))),
        # Existing integrations still write the primary PIC column, including the prospect conversion.
        select(o.id, o.pic_id, literal("PIC"), literal(None, Date), literal(None, Date), literal(None, Integer),
               literal("PIC lama"), literal(True), literal(None, Numeric)).where(o.pic_id.is_not(None)),
    ).subquery("participation")


def responsibility_rows(conn, settings, *, exclude=None, service_id=None, work_type_id=None,
                        catalog_product_id=None, status=None, start=None, end=None):
    # Build shares before applying person/period filters so a filtered team keeps its original share.
    p = participation()
    o, serv, catalog, product = s.order.c, s.service.c, s.work_catalog.c, s.product.c
    participants = p.c
    terms = [o.archived.is_(False), visible(s.order)]
    terms.extend(column == value for column, value in (
        (o.service_id, service_id), (o.work_type_id, work_type_id), (o.status, status),
    ) if value is not None)
    if exclude:
        terms.append(o.id != exclude)
    if catalog_product_id:
        other_product = exists(select(product.id).where(
            product.order_id == o.id, product.catalog_product_id == catalog_product_id, product.archived.is_(False),
        ))
        terms.append(or_(o.catalog_product_id == catalog_product_id, other_product))
    select_rows = select(
        *participants, order_number().label("erp_no"), o.title, o.status, o.service_id, o.work_type_id, o.catalog_product_id,
        o.report_ready_on,
        o.complexity, o.received_on, o.source_seen_on, o.target_on, serv.name.label("service"), serv.code.label("service_code"),
        catalog.name.label("work_type"),
    ).select_from(p.join(s.order, participants.order_id == o.id).join(
        s.service, o.service_id == serv.id,
    ).outerjoin(s.work_catalog, o.work_type_id == catalog.id)).where(*terms)
    by_order = defaultdict(lambda: defaultdict(list))
    for row in conn.execute(select_rows.order_by(o.id, participants.employee_id)).mappings():
        by_order[row["order_id"]][row["employee_id"]].append(row)
    if not by_order:
        return []
    # Operational product lines provide context only when they belong to this order.
    product_query = select(product.id, product.order_id, product.name, product.catalog_product_id).where(
        product.archived.is_(False), product.order_id.in_(select(select_rows.subquery().c.order_id)),
    )
    product_lines = defaultdict(list)
    for line in conn.execute(product_query):
        product_lines[line.order_id].append(line)
    catalog_data = {row.id: row for row in conn.execute(select(catalog.id, catalog.name, catalog.group_name).where(catalog.kind == "produk"))}

    result = []
    for people in by_order.values():
        order = next(iter(people.values()))[0]
        active = {ident: [r for r in rows if r["responsible"]] for ident, rows in people.items()}
        active = {ident: rows for ident, rows in active.items() if rows and order["status"] in OPEN}
        weight = order_weight(order["complexity"], settings)
        shares = allocate(weight, active, settings) if order["report_ready_on"] is None else {}
        for ident, rows in people.items():
            roles = active.get(ident, rows)
            explicit_pic = any(row["source"] != "PIC lama" and role_name(row["role"]) == "PIC" for row in roles)
            if explicit_pic:
                roles = [row for row in roles if row["source"] != "PIC lama"]
            displayed = []
            specific_products = set()
            order_scope = False
            for row in roles:
                first = row["start_on"] or row["received_on"] or row["source_seen_on"]
                last = row["end_on"] or row["target_on"]
                if ((start or end) and first is None and last is None
                        or (start and last and last < start) or (end and first and first > end)):
                    continue
                displayed.append({"role": role_name(row["role"]), "assigned_on": row["start_on"],
                                  "target_on": last, "source": row["source"]})
                order_scope |= row["product_id"] is None
                if row["product_id"]:
                    specific_products.add(row["product_id"])
            if not displayed:
                continue
            lines = [line for line in product_lines[order["order_id"]] if order_scope or line.id in specific_products]
            product_ids = {line.catalog_product_id for line in lines if line.catalog_product_id}
            if order_scope and order["catalog_product_id"]:
                product_ids.add(order["catalog_product_id"])
            if catalog_product_id and catalog_product_id not in product_ids:
                continue
            groups = {catalog_data[item].group_name.strip().casefold() for item in product_ids
                      if item in catalog_data and catalog_data[item].group_name}
            products = {line.name for line in lines} | {catalog_data[item].name for item in product_ids if item in catalog_data}
            result.append({
                "employee_id": ident, "order_id": order["order_id"], "erp_no": order["erp_no"], "title": order["title"],
                "status": order["status"], "active": ident in active, "service_id": order["service_id"],
                "work_type_id": order["work_type_id"], "work_type": order["work_type"] or order["service"],
                "service": order["service"], "service_code": order["service_code"],
                "product_ids": sorted(product_ids), "product_groups": sorted(groups), "products": sorted(products),
                "roles": displayed, "complexity": order["complexity"] or "sedang",
                "default_complexity": order["complexity"] is None,
                "order_weight": weight, "weight": shares.get(ident, ZERO),
            })
    return result


def active_people(conn):
    e = s.employee.c
    return conn.execute(select(e.id, e.name, e.workload_capacity).where(e.archived.is_(False), visible(s.employee)).order_by(e.name, e.id)).mappings().all()


def experience(history, service_id, work_type_id, products):
    count = 0
    relevance = ZERO
    product_fit = "Belum ada riwayat"
    catalog = [(product["id"], product["name"].strip().casefold(), (product["group_name"] or "").strip().casefold())
               for product in products]
    fits = {"Belum ada riwayat": 0, "Tidak sesuai": 1, "Sebagian": 2, "Sesuai": 3}
    for row in history:
        same_service = row["service_id"] == service_id
        job = Decimal(1) if same_service and (not work_type_id or row["work_type_id"] == work_type_id) else Decimal("0.5") if same_service else ZERO
        if catalog:
            known_names = {name.strip().casefold() for name in row["products"]} if same_service else set()
            matches = [Decimal(1) if ident in row["product_ids"] or name in known_names else
                       Decimal("0.5") if group and group in row["product_groups"] else ZERO
                       for ident, name, group in catalog]
            matched = sum(matches, ZERO) / len(matches)
            fit = "Sesuai" if matched == 1 else "Sebagian" if matched or same_service else "Tidak sesuai"
            value = (job + matched) / 2
        else:
            fit = "Sesuai" if same_service else "Tidak sesuai"
            value = job
        if fits[fit] > fits[product_fit]:
            product_fit = fit
        if value:
            count += 1
            relevance += value
    return count, relevance, product_fit


class RecommendationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    service_id: int = Field(gt=0)
    work_type_id: int | None = Field(default=None, gt=0)
    catalog_product_id: int | None = Field(default=None, gt=0)
    order_id: int | None = Field(default=None, gt=0)
    complexity: str | None = None
    received_on: date | None = None
    target_on: date | None = None
    team: list[dict] = Field(default_factory=list, max_length=200)
    competency_requirements: list[dict] | None = Field(default=None, max_length=50)
    product_names: list[str] = Field(default_factory=list, max_length=200)


@router.post("/recommendations")
def recommendations(request: RecommendationRequest, conn=Depends(connection), user=Depends(current_user)):
    allowed(s.RESOURCES["orders"], user, write=True)
    one(conn, s.service, request.service_id)
    validate_catalog(conn, request.service_id, request.work_type_id, request.catalog_product_id)
    if request.order_id and one(conn, s.order, request.order_id)["service_id"] != request.service_id:
        fail("Layanan harus sesuai dengan order yang diedit.")
    names = [parse_field(s.f("name", "Nama produk", required=True), name) for name in request.product_names]
    products, unmapped = product_scope(conn, request.service_id, request.catalog_product_id,
                                       order_id=request.order_id, names=names)
    product_ids = [row["id"] for row in products]
    additional = parse_order_requirements(request.competency_requirements) if request.competency_requirements is not None else (
        order_requirements(conn, request.order_id) if request.order_id else []
    )
    if request.complexity and request.complexity not in LEVEL_FIELDS:
        fail("Pilih tingkat kompleksitas yang valid.")
    cfg = policy(conn)
    start = max(local_today(), request.received_on or local_today())
    end = max(start, request.target_on or start)
    people = active_people(conn)
    actual_start, actual_end = period(None, None)
    actual = {item["id"]: item for item in actual_work(conn, actual_start, actual_end)["people"]}
    skills = competence_rows(conn, [row["id"] for row in people])
    rows = defaultdict(list)
    for item in responsibility_rows(conn, cfg, exclude=request.order_id):
        rows[item["employee_id"]].append(item)
    members = defaultdict(list)
    for member in parse_team(request.team):
        members[member["employee_id"]].append(member)
    if request.order_id:
        a = s.assignment.c
        for ident in conn.scalars(select(a.employee_id).distinct().where(
            a.order_id == request.order_id, a.archived.is_(False), a.status == "disetujui",
        )):
            if ident not in members:
                members[ident].append({"contribution": None})
    projection = allocate(order_weight(request.complexity, cfg), members, cfg)
    by_role, required_by_role = {}, {}
    for role in s.TEAM_ROLES:
        requirement = requirements_for(conn, request.service_id, request.work_type_id, product_ids, role, additional)
        required_by_role[role] = list(requirement.values())
        choices = []
        for person in people:
            ident = person["id"]
            past = [row for row in rows[ident] if row["status"] == "selesai"]
            active = [row for row in rows[ident] if row["active"]]
            weight = sum((row["weight"] for row in active), ZERO)
            capacity = person["workload_capacity"]
            load = load_level(weight, capacity, cfg)
            pending = weight + projection.get(ident, ZERO)
            projected = load_level(pending, capacity, cfg)
            load_recorded = bool(rows[ident]) or actual.get(ident, {}).get("actual_fte") is not None
            count, equivalent, fit = experience(past, request.service_id, request.work_type_id, products)
            exp_score = min(HUNDRED, HUNDRED * equivalent / cfg["experience_target"])
            skill = evaluate_competence(requirement, skills.get(ident, []), start, end)
            high = (load["status"] == "Tinggi" or (ident in projection and projected["status"] == "Tinggi"))
            priority = load_recorded and not high and not unmapped and skill["status"] == "sesuai"
            base = None if skill["score"] is None or not load_recorded else (
                load["availability"] * cfg["availability_weight"] + exp_score * cfg["experience_weight"]
                + skill["score"] * cfg["competence_weight"]
            ) / HUNDRED
            score = None if base is None else (base if priority else min(base, Decimal(49))).quantize(Decimal("0.01"))
            reasons = [f"Workload {load['status'].lower()}."] if load_recorded else []
            if count:
                reasons.append(f"{count} order selesai yang relevan.")
            if fit == "Sesuai":
                reasons.append("Pengalaman produk atau layanan sesuai.")
            if skill["matched"]:
                reasons.append(f"{len(skill['matched'])} syarat kompetensi terverifikasi.")
            warnings = []
            if not load_recorded:
                warnings.append("Belum ada riwayat beban penugasan personel.")
            if high:
                warnings.append("Workload tinggi saat ini atau setelah penugasan yang dipilih.")
            if skill["status"] != "sesuai":
                warnings.append(skill["reason"] or "Syarat kompetensi belum terpenuhi seluruhnya.")
            choices.append({
                "id": ident, "name": person["name"], "active_orders": len(active), "active_weight": weight,
                "actual_fte": actual.get(ident, {}).get("actual_fte"),
                "worked_orders": actual.get(ident, {}).get("order_count"),
                "incomplete_orders": actual.get(ident, {}).get("incomplete_orders"),
                "load": load, "load_recorded": load_recorded, "projected_weight": pending, "projected_status": projected["status"],
                "experience": count, "experience_score": exp_score, "product_fit": fit, "competence": skill,
                "score": score, "base_score": base, "priority": "Prioritas utama" if priority else "Alternatif",
                "reasons": reasons, "warnings": warnings,
            })
        choices.sort(key=lambda row: (row["score"] is None, -(row["score"] or ZERO),
                                      row["active_weight"], -row["experience"], row["name"].casefold(), row["id"]))
        by_role[role] = choices
    return as_json({"roles": by_role, "requirements": required_by_role, "unmapped_products": unmapped,
                    "allow_dual_role": cfg["allow_dual_role"], "allocation": cfg["allocation"],
                    "order_weight": order_weight(request.complexity, cfg),
                    "weights": {key: cfg[key + "_weight"] for key in ("availability", "experience", "competence")}})


@router.get("/workload")
def personnel_workload(
    person: int | None = Query(None, ge=1), service_id: int | None = Query(None, ge=1),
    work_type_id: int | None = Query(None, ge=1), catalog_product_id: int | None = Query(None, ge=1),
    status: str | None = None, since: date | None = Query(None, alias="from"),
    until: date | None = Query(None, alias="to"), offset: int = Query(0, ge=0),
    limit: int = Query(25, ge=1, le=100), q: str = Query("", max_length=120),
    service_name: str = Query("", max_length=120), work_name: str = Query("", max_length=120),
    product_name: str = Query("", max_length=120), conn=Depends(connection), user=Depends(current_user),
):
    allowed(s.RESOURCES["assignments"], user)
    status = status.strip().lower() if status else None
    if status and status not in (*OPEN, "selesai", "batal"):
        fail("Status pekerjaan tidak tersedia.")
    if since and until and since > until:
        fail("Awal periode harus sebelum akhir periode.")
    cfg = policy(conn)
    grouped = defaultdict(list)
    service_query, work_query, product_query = [text.strip().casefold() for text in (service_name, work_name, product_name)]
    for row in responsibility_rows(conn, cfg, service_id=service_id, work_type_id=work_type_id,
                                   catalog_product_id=catalog_product_id, status=status or None, start=since, end=until):
        service_text = (row["service"] + " " + row["service_code"]).casefold()
        if (service_query and service_query not in service_text
                or work_query and work_query not in row["work_type"].casefold()
                or product_query and not any(product_query in value.casefold() for value in row["products"])):
            continue
        grouped[row["employee_id"]].append(row)
    needle = q.strip().casefold()
    has_text_filter = service_query or work_query or product_query
    roster = [row for row in active_people(conn)
              if (not person or person == row["id"]) and (not needle or needle in row["name"].casefold())
              and (not has_text_filter or row["id"] in grouped)]
    summary = []
    for member in roster:
        ident = member["id"]
        active = [row for row in grouped[ident] if row["active"]]
        completed = [row for row in grouped[ident] if row["status"] == "selesai"]
        weight = sum((row["weight"] for row in active), ZERO)
        summary.append({"id": ident, "name": member["name"], "capacity": member["workload_capacity"],
                        "active_orders": len(active), "active_weight": weight, "completed_orders": len(completed),
                        "status": load_level(weight, member["workload_capacity"], cfg)["status"]})
    summary.sort(key=lambda row: (row["active_weight"], row["name"].casefold(), row["id"]))
    details = None
    if person and roster:
        items = sorted(grouped[person], key=lambda row: (row["active"], row["order_id"]), reverse=True)
        completed = [row for row in items if row["status"] == "selesai"]
        staff_skills = competence_rows(conn, [person]).get(person, [])
        details = {"orders": items[offset:offset + limit], "total": len(items),
                   "work_types": dict(Counter(row["work_type"] for row in completed)),
                   "products": dict(Counter(product for row in completed for product in row["products"])),
                   "competencies": [dict(name=row["name"], category=row["category"], expires_on=row["expires_on"])
                                    for row in staff_skills]}
    return as_json({"people": summary, "detail": details, "allocation": cfg["allocation"]})
