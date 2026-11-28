"""Reconcile signed source transactions independently of the import implementation."""

from collections import Counter, defaultdict
from decimal import Decimal
import json
import os

from openpyxl import load_workbook
from sqlalchemy import func, select

from onwrd import schema as s
from onwrd.config import settings
from onwrd.db import engine


def main():
    config = settings()
    ready = config.local_dir / "postgres-ready.json"
    if not os.getenv("DATABASE_URL") and ready.is_file():
        os.environ["DATABASE_URL"] = json.loads(ready.read_text(encoding="utf8"))["databaseUrl"]
        settings.cache_clear()
        config = settings()
    if not config.local_database:
        raise ValueError("Rekonsiliasi ini harus menggunakan database lokal.")
    paths = list(config.source_dir.glob("PENDAPATAN*.xlsx"))
    if len(paths) != 1:
        raise ValueError("Diperlukan satu workbook pendapatan di direktori sumber.")
    book = load_workbook(paths[0], read_only=True, data_only=True)
    raw, retained = defaultdict(Decimal), defaultdict(Decimal)
    count, signed, repeats = Counter(), Counter(), Counter()
    for row in book.worksheets[0].iter_rows(min_row=2, values_only=True):
        if not any(v is not None for v in row):
            continue
        currency, value = row[5], Decimal(row[7])
        count[currency] += 1
        signed[currency] += value < 0
        raw[currency] += value
        repeats[row] += 1
        if repeats[row] == 1:
            retained[currency] += value
    book.close()
    l = s.ledger.c
    with engine().connect() as conn:
        got_raw = dict(conn.execute(select(l.currency, func.sum(l.amount)).group_by(l.currency)).all())
        got_retained = dict(conn.execute(select(l.currency, func.sum(l.amount)).where(
            l.duplicate_candidate.is_(False),
        ).group_by(l.currency)).all())
        got_count = dict(conn.execute(select(l.currency, func.count()).select_from(s.ledger).group_by(l.currency)).all())
        got_negative = dict(conn.execute(select(l.currency, func.count()).select_from(s.ledger).where(
            l.amount < 0,
        ).group_by(l.currency)).all())
        summary = dict(conn.execute(select(s.imports.c.dataset, s.imports.c.summary)).all())
    assert got_raw == raw and got_retained == retained
    assert got_count == count and all(got_negative.get(key, 0) == n for key, n in signed.items())
    assert summary["revenue"]["review_candidates"] == sum(n - 1 for n in repeats.values())
    assert all(key in summary for key in ("requirements", "workload", "competency", "workflow"))
    print(f"Workbook dan database cocok untuk {sum(count.values()):,} baris, {len(count)} mata uang, "
          f"{sum(signed.values()):,} transaksi negatif, dan kandidat duplikasi.")


if __name__ == "__main__":
    main()
