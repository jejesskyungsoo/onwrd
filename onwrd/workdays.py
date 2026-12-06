from datetime import date, timedelta

from sqlalchemy import select

from . import schema as s

# SKB tiga menteri tentang hari libur nasional dan cuti bersama 2026 dan 2027.
# https://kemenkopmk.go.id/node/5862
# https://data-jdih.menpan.go.id/dokumen/2026skb002.pdf#page=4
HOLIDAYS = {
    2026: frozenset("""
        01-01 01-16 02-16 02-17 03-18 03-19 03-20 03-21 03-22 03-23 03-24
        04-03 04-05 05-01 05-14 05-15 05-27 05-28 05-31 06-01 06-16 08-17 08-25
        12-24 12-25
    """.split()),
    2027: frozenset("""
        01-01 01-05 02-05 02-06 03-08 03-09 03-10 03-11 03-12 03-15 03-25 03-26 03-28
        05-01 05-06 05-17 05-18 05-19 05-20 06-01 06-06 08-15 08-17 12-25 12-26
    """.split()),
}


def calendar_overrides(conn, start, end):
    c = s.calendar.c
    return dict(conn.execute(select(c.day, c.is_workday).where(
        c.archived.is_(False), c.day.between(start, end),
    )).all())


def is_workday(day, overrides):
    if day.weekday() >= 5 or day.strftime("%m-%d") in HOLIDAYS.get(day.year, ()):
        return False
    if day in overrides:
        return bool(overrides[day])
    return True if day.year in HOLIDAYS else None


def count_workdays(conn, start, end):
    overrides = calendar_overrides(conn, start, end)
    flags = [is_workday(start + timedelta(days=offset), overrides) for offset in range((end - start).days + 1)]
    return None if any(flag is None for flag in flags) else sum(flags)


def workday_deadline(conn, start, amount=5):
    if start is None or amount == 0:
        return start
    end = start + timedelta(days=90)
    overrides = calendar_overrides(conn, start, end)
    day = start
    while day < end:
        day += timedelta(days=1)
        working = is_workday(day, overrides)
        if working is None:
            return None
        if working:
            amount -= 1
        if amount == 0:
            return day
    return None
