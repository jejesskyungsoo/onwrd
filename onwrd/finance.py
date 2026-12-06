from decimal import Decimal

from sqlalchemy import func, select

from .common import fail, one, local_today
from .operations import ordered_dates
from .schema import (
    allocation, invoice, order, pad, payment, revenue_actual, revenue_forecast, revenue_target,
)


def invoice_amounts(conn, invoice_id, skip=None, table=None):
    result = {}
    for entity, key in ((payment, "paid"), (allocation, "allocated")):
        expr = select(func.sum(entity.c.amount)).where(
            entity.c.invoice_id == invoice_id, entity.c.archived.is_(False),
        )
        if entity is table and skip:
            expr = expr.where(entity.c.id != skip)
        result[key] = conn.scalar(expr) or Decimal(0)
    return result


def validate_finance(conn, table, r, old):
    if table is pad:
        if r.get("issued_on") and (r.get("actual_amount") is None or r["issued_on"] > local_today()):
            fail("Gunakan tanggal PAD yang sudah terbit dengan nilai aktual.")
        if old and old["status"] not in ("draf", "dikembalikan"):
            fail("Kembalikan PAD untuk melakukan revisi.", 409)
        for metric in ("forecast", "actual"):
            if (r.get(metric + "_amount") is None) != (r.get(metric + "_on") is None):
                fail("Isi nilai dan tanggal untuk setiap kategori PAD yang tersedia.")
    elif table is invoice:
        ordered_dates(r, "issued_on", "due_on", "tagihan")
        if old:
            if old["status"] == "void":
                fail("Tagihan void bersifat tetap.", 409)
            amounts = invoice_amounts(conn, old["id"])
            if r["amount"] < max(amounts.values()):
                fail("Nilai tagihan lebih kecil dari pembayaran atau alokasi terdaftar.", 409)
            if (r["order_id"], r["kind"]) != (old["order_id"], old["kind"]) and max(amounts.values()) > 0:
                fail("Order dan jenis tagihan dengan transaksi terkait bersifat tetap.", 409)
    elif table in (payment, allocation):
        bill = one(conn, invoice, r["invoice_id"], lock=True)
        if bill["status"] == "void":
            fail("Tagihan sudah dibatalkan.", 409)
        if old and old["invoice_id"] != r["invoice_id"]:
            fail("Tagihan yang tertaut bersifat tetap.", 409)
        if table is allocation:
            linked = one(conn, pad, r["pad_id"], lock=True)
            if linked["order_id"] != bill["order_id"] or linked["status"] != "disetujui":
                fail("Alokasi membutuhkan PAD disetujui dari order tagihan yang sama.")
            if linked["actual_amount"] is not None and linked["actual_amount"] >= 0:
                booked = select(func.sum(allocation.c.amount)).select_from(
                    allocation.join(invoice, allocation.c.invoice_id == invoice.c.id)
                ).where(allocation.c.pad_id == r["pad_id"], allocation.c.archived.is_(False), invoice.c.status == "terbit")
                if old:
                    booked = booked.where(allocation.c.id != old["id"])
                if (conn.scalar(booked) or 0) + r["amount"] > linked["actual_amount"]:
                    fail("Jumlah alokasi melebihi PAD aktual.", 409)
        values = invoice_amounts(conn, bill["id"], old["id"] if old else None, table)
        used = values["paid" if table is payment else "allocated"]
        if used + r["amount"] > bill["amount"]:
            fail("Jumlah transaksi melebihi nilai tagihan.", 409)
    elif table in (revenue_actual, revenue_forecast):
        if r.get("order_id") and one(conn, order, r["order_id"])["portfolio_id"] != r["portfolio_id"]:
            fail("Portofolio pendapatan harus sama dengan portofolio order.")
        if old and old["status"] not in {"draf"}:
            fail("Record yang sudah divalidasi bersifat tetap.", 409)
        if table is revenue_forecast and r.get("pad_id"):
            linked = one(conn, pad, r["pad_id"])
            if not r.get("order_id") or r["order_id"] != linked["order_id"]:
                fail("PAD terkait harus berasal dari order forecast yang sama.")
    elif table is revenue_target and r["month"].day != 1:
        fail("Periode RKAP harus tanggal pertama pada bulan tersebut.")
