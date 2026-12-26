import sqlite3
from datetime import date

import pytest

from advisor import Advice
from signals import Finding
from storage import save, streaks

MUG = Finding("MUG", "Кружка", {"ads", "stock"}, True, 1000, 0.2, 2, 7, None, False)
PAN = Finding("PAN", "Сковорода", {"ads"}, False, 500, 0.2, 20, 7, None, False)
ADVICE = [Advice("MUG", "заказать поставку", "Скоро закончится.", "ai")]


@pytest.fixture
def db(tmp_path):
    return tmp_path / "history.db"


def rows(db):
    conn = sqlite3.connect(db)
    result = conn.execute("SELECT date, sku, kinds, action, source FROM findings ORDER BY date, sku").fetchall()
    conn.close()
    return result


def test_saves_findings_with_and_without_advice(db):
    save(db, date(2026, 10, 8), [MUG, PAN], ADVICE)
    assert rows(db) == [
        ("2026-10-08", "MUG", "ads,stock", "заказать поставку", "ai"),
        ("2026-10-08", "PAN", "ads", None, None),
    ]


def test_rerun_replaces_the_day(db):
    save(db, date(2026, 10, 8), [MUG, PAN], ADVICE)
    save(db, date(2026, 10, 8), [MUG], ADVICE)
    assert [row[1] for row in rows(db)] == ["MUG"]
    assert streaks(db, date(2026, 10, 8)) == {"MUG": 1}


def test_three_days_in_a_row(db):
    save(db, date(2026, 9, 30), [MUG], ADVICE)
    save(db, date(2026, 10, 1), [MUG, PAN], ADVICE)
    save(db, date(2026, 10, 2), [MUG], ADVICE)
    assert streaks(db, date(2026, 10, 2)) == {"MUG": 3}
    assert streaks(db, date(2026, 10, 1)) == {"MUG": 2, "PAN": 1}


def test_gap_resets_streak(db):
    save(db, date(2026, 10, 5), [MUG], ADVICE)
    save(db, date(2026, 10, 7), [MUG], ADVICE)
    save(db, date(2026, 10, 8), [MUG], ADVICE)
    assert streaks(db, date(2026, 10, 8)) == {"MUG": 2}
