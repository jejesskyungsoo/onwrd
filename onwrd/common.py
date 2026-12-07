import re
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import insert, select
from sqlalchemy.sql.sqltypes import Numeric

from .access import visible
from .config import settings
from .schema import RESOURCES, audit

DEMO_VIEWER_RECORDS = frozenset({
    "activities", "assignments", "calendar_days", "certificate_files", "certificates",
    "competencies", "contacts", "customer_legal_documents", "customer_sites", "customers",
    "employees", "fte_observations", "industry_sectors", "orders", "org_units",
    "prospects", "services", "task_letters", "training_records", "workload_estimates",
})


def local_today():
    return datetime.now(ZoneInfo("Asia/Jakarta")).date()


def fail(message, status=422):
    raise HTTPException(status_code=status, detail=message)


def one(conn, table, record_id, *, include_archived=False, lock=False):
    query = select(table).where(table.c.id == record_id, visible(table))
    if "archived" in table.c and not include_archived:
        query = query.where(table.c.archived.is_(False))
    if lock:
        query = query.with_for_update()
    row = conn.execute(query).mappings().first()
    if row is None:
        fail(f"Record pada {RESOURCES[table.name].title} tidak ditemukan.", 404)
    return row


def policy_allows(resource, user, write=False):
    restrictions = user.get("role_policy", {}).get(resource.table.name, {})
    return user["role"] == "admin" or not (restrictions.get("deny_read") or (write and restrictions.get("deny_write")))


def can_access(resource, user, write=False):
    roles = resource.writers if write else resource.readers
    demo_reader = (
        not write and user["role"] == "viewer" and resource.table.name in DEMO_VIEWER_RECORDS
        and settings().synthetic_demo
    )
    return (user["role"] in roles or demo_reader) and policy_allows(resource, user, write)


def allowed(resource, user, write=False):
    if not can_access(resource, user, write):
        fail("Akses tidak tersedia untuk peran ini.", 403)


def as_json(value):
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, dict):
        return {key: as_json(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [as_json(item) for item in value]
    return value


def serialize(resource, row):
    fields = {field.name for field in resource.fields if field.visible}
    columns = fields | {"id", "version", "archived", "created_at", "updated_at"}
    return as_json({key: value for key, value in row.items() if key in columns})


def log(conn, actor, action, entity, record_id=None, reason=None, detail=None):
    conn.execute(insert(audit).values(
        actor=actor, action=action, entity=entity, record_id=record_id, reason=reason,
        detail=as_json(detail) if detail is not None else None,
    ))


def new_id(conn, table, values):
    return conn.execute(insert(table).values(**values).returning(table.c.id)).scalar_one()


def required_text(value, label, limit=255):
    if not isinstance(value, str) or not (text := value.strip()) or len(text) > limit:
        fail(f"{label} wajib diisi (maksimal {limit} karakter).")
    return text


def parse_field(field, value):
    if value is None or value == "":
        if field.required:
            fail(f"{field.label} wajib diisi.")
        return None

    kind = field.kind
    try:
        if kind == "boolean":
            if type(value) is not bool:
                raise ValueError()
        elif kind in {"integer", "reference"}:
            if type(value) is bool or not re.fullmatch(r"[-+]?\d+", str(value)):
                raise ValueError()
            value = int(value)
            if abs(value) > 2_147_483_647 or (kind == "reference" and value < 1):
                raise ValueError()
        elif kind in {"number", "money"}:
            dec = Decimal(str(value))
            scale = 6 if kind == "number" else 4
            if not dec.is_finite() or abs(dec) >= Decimal(10) ** (24 - scale):
                raise ValueError()
            if dec != dec.quantize(Decimal(1).scaleb(-scale)):
                raise ValueError()
            value = dec
        elif kind == "date":
            value = date.fromisoformat(str(value))
        elif kind == "select":
            if value not in field.choices:
                raise ValueError()
        elif kind in {"memo", "text"}:
            value = required_text(value, field.label, 10000 if kind == "memo" else 255)
        else:
            raise ValueError()
    except (ArithmeticError, ValueError, TypeError):
        fail(f"Format {field.label} tidak valid.")
    return value
