import hashlib
import re
import secrets
from datetime import timedelta
from functools import lru_cache

from argon2 import PasswordHasher, Type
from argon2.exceptions import VerificationError
from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, select, update

from .common import fail, log, required_text
from .config import settings
from .db import connection, transaction
from .schema import ROLE_KEYS, login_limits, role_policy, sessions, users, utcnow

router = APIRouter(prefix="/auth", tags=["auth"])
HASHER = PasswordHasher(time_cost=2, memory_cost=32768, parallelism=2, type=Type.ID)
COOKIE = "onwrd_session"
LIFETIME = timedelta(hours=8)
WINDOW = timedelta(minutes=15)


class Credentials(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=256)


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=12, max_length=256)


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


@lru_cache
def dummy_hash():
    return HASHER.hash(secrets.token_urlsafe(48))


def check_password(hash_value, password):
    try:
        return HASHER.verify(hash_value, password)
    except VerificationError:
        return False


def password_hash(value):
    if not isinstance(value, str) or not 12 <= len(value) <= 256:
        fail("Kata sandi harus berisi 12–256 karakter.")
    return HASHER.hash(value)


def username_value(value):
    username = required_text(value, "Nama pengguna", 80).lower()
    if not re.fullmatch(r"[a-z0-9_.@-]+", username):
        fail("Format nama pengguna tidak valid.")
    return username


def user_info(row):
    fields = ("id", "username", "name", "role", "employee_id", "scope_unit_id", "scope_portfolio_id", "scope_personal")
    return {key: row[key] for key in fields}


def authenticated_user(request: Request, conn=Depends(connection)):
    token = request.cookies.get(COOKIE, "")
    if not (32 <= len(token) <= 100):
        fail("Sesi berakhir. Masuk kembali.", 401)
    row = conn.execute(
        select(users).join(sessions, sessions.c.user_id == users.c.id).where(
            sessions.c.token_hash == digest(token),
            sessions.c.expires_at > utcnow(),
            users.c.active.is_(True),
        )
    ).mappings().first()
    if not row:
        fail("Sesi berakhir. Masuk kembali.", 401)
    account = user_info(row)
    if row["role"] != "admin":
        p = role_policy.c
        account["role_policy"] = {entry["resource_name"]: dict(entry) for entry in conn.execute(select(
            p.resource_name, p.deny_read, p.deny_write,
        ).where(p.role == row["role"], p.archived.is_(False))).mappings()}
    return account


async def current_user(user=Depends(authenticated_user)):
    from .access import actor

    token = actor.set(user)
    try:
        yield user
    finally:
        actor.reset(token)


def check_limit(conn, key, now):
    from sqlalchemy.dialects.postgresql import insert as pg_insert
    from sqlalchemy.dialects.sqlite import insert as sqlite_insert

    insert_into = pg_insert if conn.dialect.name == "postgresql" else sqlite_insert
    conn.execute(delete(login_limits).where(login_limits.c.until < now))
    conn.execute(insert_into(login_limits).values(
        key=key, count=0, until=now + WINDOW,
    ).on_conflict_do_nothing(index_elements=[login_limits.c.key]))
    count = conn.scalar(select(login_limits.c.count).where(login_limits.c.key == key).with_for_update())
    if count >= 12:
        fail("Terlalu banyak percobaan masuk. Coba kembali dalam 15 menit.", 429)
    conn.execute(update(login_limits).where(login_limits.c.key == key).values(count=count + 1))


@router.post("/login")
def login(body: Credentials, response: Response, request: Request):
    username = username_value(body.username)
    key = digest(username)
    now = utcnow()
    with transaction() as conn:
        check_limit(conn, key, now)
        row = conn.execute(select(users).where(users.c.username == username)).mappings().first()
        valid = check_password(row["password_hash"] if row else dummy_hash(), body.password)
        if valid and row and row["active"]:
            token = secrets.token_urlsafe(48)
            conn.execute(delete(login_limits).where(login_limits.c.key == key))
            conn.execute(delete(sessions).where(sessions.c.expires_at <= now))
            conn.execute(sessions.insert().values(
                token_hash=digest(token), user_id=row["id"], expires_at=now + LIFETIME,
            ))
            log(conn, username, "login", "users", row["id"])
        else:
            token = None
    if token is None:
        fail("Nama pengguna atau kata sandi tidak cocok.", 401)
    response.set_cookie(
        COOKIE, token, httponly=True, secure=settings().production, samesite="strict",
        max_age=int(LIFETIME.total_seconds()), path="/",
    )
    return user_info(row)


@router.get("/me")
def me(user=Depends(current_user)):
    return user_info(user)


@router.post("/logout", status_code=204)
def logout(request: Request):
    token = request.cookies.get(COOKIE)
    if token:
        with transaction() as conn:
            conn.execute(delete(sessions).where(sessions.c.token_hash == digest(token)))
    response = Response(status_code=204)
    response.delete_cookie(COOKIE, httponly=True, samesite="strict", secure=settings().production)
    return response


@router.post("/password", status_code=204)
def change_password(body: PasswordChange, request: Request, user=Depends(current_user)):
    with transaction() as conn:
        row = conn.execute(select(users).where(users.c.id == user["id"]).with_for_update()).mappings().one()
        if not check_password(row["password_hash"], body.current_password):
            fail("Kata sandi saat ini tidak cocok.", 403)
        conn.execute(update(users).where(users.c.id == user["id"]).values(
            password_hash=password_hash(body.new_password), version=users.c.version + 1,
        ))
        conn.execute(delete(sessions).where(sessions.c.user_id == user["id"]))
        log(conn, user["username"], "password", "users", user["id"])
    response = Response(status_code=204)
    response.delete_cookie(COOKIE, httponly=True, samesite="strict", secure=settings().production)
    return response
