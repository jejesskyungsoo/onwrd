from calendar import monthrange
from datetime import date
from decimal import Decimal
from pathlib import Path
import re

from sqlalchemy import select

from . import schema as s
from .common import new_id
from .imports import MONTHS, normalized, reference, value_source

ORC = "ORC PARENT KONS"
LKU = "LKU KONSOLIDASI"
# Published operating revenue and direct cost portfolio totals in the two sheets.
PORTFOLIO_ROWS = {
    "PIK": ("perdagangan, industri & kelautan", 39, 42, 57, 58),
    "LSI": ("layanan publik, sumber daya alam & investasi", 40, 43, 58, 59),
    "MIN": ("mineral", 44, 47, 62, 63),
    "BTBR": ("batubara", 45, 48, 63, 64),
    "KSP": ("komoditi & solusi perdagangan", 47, 51, 65, 67),
}
DATASET = "lhu"


def report_rows(book):
    if not {ORC, LKU}.issubset(book.sheetnames):
        raise ValueError("LHU harus memuat ORC PARENT KONS dan LKU KONSOLIDASI.")
    orc = {i: row for i, row in enumerate(book[ORC].values, 1)}
    lku = {i: row for i, row in enumerate(book[LKU].values, 1)}
    period = re.fullmatch(r"Current Period:\s*([A-Za-z]+)-(\d{2})", str(orc[3][0]).strip())
    if not period or period[1][:3].upper() not in MONTHS:
        raise ValueError("Periode pada ORC tidak dapat diverifikasi.")
    month = date(2000 + int(period[2]), MONTHS.index(period[1][:3].upper()) + 1, 1)
    if (
        orc[6][0].strip() != "Currency: IDR" or "Cabang Semarang" not in orc[7][0]
        or normalized(lku[5][1]) != "cabang semarang"
        or "jutaan rupiah" not in normalized(lku[6][14])
        or lku[8][7] != month.year or normalized(lku[8][9]) != period[1][:3].casefold()
        or tuple(normalized(orc[9][i]) for i in (4, 6)) != ("realisasi", "anggaran statis")
        or any(normalized(orc[10][i]) != "bulan ini" for i in (4, 6))
        or tuple(normalized(lku[7][i]) for i in (9, 16)) != ("realisasi", "anggaran rups")
        or normalized(orc[38][0]) != "pendapatan operasi"
        or "biaya operasi langsung per portofolio" not in normalized(orc[56][0])
        or normalized(lku[41][1]) != "pendapatan operasi"
        or "biaya operasi langsung" not in normalized(lku[57][1])
    ):
        raise ValueError("Cabang, periode, mata uang atau basis periode LHU tidak konsisten.")
    rows = []
    for code, (label, i, j, k, n) in PORTFOLIO_ROWS.items():
        if any(normalized(value).lstrip("- ") != label for value in (
            orc[i][0], lku[j][1], orc[k][0], lku[n][1],
        )):
            raise ValueError(f"Label portofolio LHU tidak cocok untuk {code}.")
        raw_actual, raw_target, direct_cost = (value_source(v) for v in (orc[i][4], orc[i][6], orc[k][4]))
        actual, target = -raw_actual, -raw_target
        for amount, cached in ((actual, lku[j][9]), (target, lku[j][16]), (direct_cost, lku[n][9])):
            if abs(amount - value_source(cached) * 1_000_000) > Decimal("0.01"):
                raise ValueError(f"Nilai ORC dan LKU tidak cocok untuk {code}.")
        rows.append({
            "portfolio": code, "month": month, "actual": actual, "target": target, "direct_cost": direct_cost,
            "orc_actual_raw": raw_actual, "orc_target_raw": raw_target,
            "orc_cells": {"actual": f"E{i}", "target": f"G{i}", "direct_cost": f"E{k}"},
            "lku_cells": {"actual": f"J{j}", "target": f"Q{j}", "direct_cost": f"J{n}"},
            "source_row": i,
        })
    return rows


def ingest_lhu(conn, book, filename):
    rows = report_rows(book)
    counts = {"actual_inserted": 0, "target_inserted": 0, "existing_matches": 0, "existing_conflicts": 0}
    conflicts = []
    ids = dict(conn.execute(select(s.portfolio.c.code, s.portfolio.c.id)).all())
    for row in rows:
        month = row["month"]
        pid = ids[row["portfolio"]]
        period = month.strftime("%Y-%m")
        last = month.replace(day=monthrange(month.year, month.month)[1])
        key = f"LHU-SMG:{period}:{row['portfolio']}"
        cells = row["orc_cells"]
        evidence = (
            f"{filename} | {ORC}!{cells['actual']}:{cells['target']} dan {cells['direct_cost']} | "
            "Realisasi bulanan Cabang Semarang. Biaya terkait mencakup biaya operasi langsung."
        )
        actual = s.revenue_actual.c
        current = conn.execute(select(s.revenue_actual).where(
            (actual.reference == key)
            | ((actual.portfolio_id == pid) & actual.archived.is_(False) & actual.recognized_on.between(month, last))
        )).mappings().all()
        if not current:
            new_id(conn, s.revenue_actual, {
                "portfolio_id": pid, "reference": key, "recognized_on": last, "amount": row["actual"],
                "cost_amount": row["direct_cost"], "evidence": evidence, "status": "diakui",
            })
            counts["actual_inserted"] += 1
        elif len(current) == 1 and (
            current[0]["reference"] == key and current[0]["amount"] == row["actual"]
            and current[0]["cost_amount"] == row["direct_cost"] and current[0]["status"] == "diakui"
            and not current[0]["archived"]
        ):
            counts["existing_matches"] += 1
        else:
            counts["existing_conflicts"] += 1
            conflicts.append({"portfolio": row["portfolio"], "month": period, "type": "realisasi sudah ada"})
        t = s.revenue_target.c
        target = conn.execute(select(s.revenue_target).where(t.month == month, t.portfolio_id == pid)).mappings().first()
        if target is None:
            new_id(conn, s.revenue_target, {
                "portfolio_id": pid, "month": month, "amount": row["target"],
                "source_reference": f"{filename} | {ORC}!{cells['target']} | Anggaran statis/RUPS bulan ini",
            })
            counts["target_inserted"] += 1
        elif target["amount"] == row["target"] and not target["archived"]:
            counts["existing_matches"] += 1
        else:
            counts["existing_conflicts"] += 1
            conflicts.append({"portfolio": row["portfolio"], "month": period, "type": "target berbeda atau diarsipkan"})
        reference(conn, DATASET, ORC, row["source_row"], f"LHU Semarang {period} · {row['portfolio']}", {
            **row, "filename": filename, "scope": "Cabang Semarang",
            "currency": "IDR", "basis": "bulanan", "cost_scope": "biaya operasi langsung",
        })
    return dict(counts, rows=len(rows), month=rows[0]["month"], values=rows, conflicts=conflicts)
