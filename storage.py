import sqlite3
from contextlib import closing
from datetime import date, timedelta

TABLE = """
CREATE TABLE IF NOT EXISTS findings (
    date TEXT, sku TEXT, kinds TEXT, loss REAL,
    action TEXT, reason TEXT, source TEXT,
    PRIMARY KEY (date, sku)
)"""


def save(db, day, findings, advice):
    by_sku = {a.sku: a for a in advice}
    rows = []
    for f in findings:
        a = by_sku.get(f.sku)
        advice_columns = (a.action, a.reason, a.source) if a else (None, None, None)
        rows.append((day.isoformat(), f.sku, ",".join(sorted(f.kinds)), f.loss, *advice_columns))

    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute(TABLE)
        conn.execute("DELETE FROM findings WHERE date = ?", (day.isoformat(),))
        conn.executemany("INSERT INTO findings VALUES (?, ?, ?, ?, ?, ?, ?)", rows)


def streaks(db, day) -> dict[str, int]:
    with closing(sqlite3.connect(db)) as conn:
        rows = conn.execute(
            "SELECT sku, date FROM findings WHERE date <= ? ORDER BY date DESC", (day.isoformat(),)
        ).fetchall()

    result = {}
    for sku, found_on in rows:
        # Строка продолжает серию, если стоит ровно на день раньше предыдущей.
        length = result.get(sku, 0)
        if date.fromisoformat(found_on) == day - timedelta(days=length):
            result[sku] = length + 1
    return result
