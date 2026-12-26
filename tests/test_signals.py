from datetime import date
from pathlib import Path

import pytest

from loader import Product, Sale, load
from signals import analyze

DATA = Path(__file__).parent.parent / "data"


@pytest.fixture
def found():
    return analyze(*load(DATA / "sales.csv", DATA / "products.csv"))


def analyze_mug(*days, lead_days=7):
    # days: (заказы, реклама, остаток), цена 100, прибыль с заказа 45
    sales = [
        Sale(date(2026, 10, 6 + i), "MUG", orders, orders * 100, ads, stock)
        for i, (orders, ads, stock) in enumerate(days)
    ]
    return analyze(sales, {"MUG": Product("MUG", "Кружка", 40, 0.15, lead_days)})


def test_project_data(found):
    assert [(f.sku, round(f.loss)) for f in found] == [
        ("KNIFE-09", 50400), ("CURTAIN-02", 27405), ("MUG-12", 20860),
        ("BOX-04", 20020), ("VASE-05", 8330), ("PAN-07", 7875), ("HOOK-10", 2800)]
    assert {f.sku for f in found if f.urgent} == {"MUG-12", "BOX-04", "VASE-05", "HOOK-10"}


def test_kinds(found):
    assert {f.sku: f.kinds for f in found} == {
        "KNIFE-09": {"stock"},
        "CURTAIN-02": {"drop"},
        "MUG-12": {"ads", "stock"},
        "BOX-04": {"stock"},
        "VASE-05": {"ads"},
        "PAN-07": {"ads"},
        "HOOK-10": {"ads"},
    }


def test_numbers_for_the_digest(found):
    by_sku = {f.sku: f for f in found}
    assert by_sku["MUG-12"].days_left == pytest.approx(40 / 18)
    assert by_sku["MUG-12"].ad_share == pytest.approx(4350 / 18360)
    assert by_sku["MUG-12"].lead_days == 10
    assert by_sku["CURTAIN-02"].drop == pytest.approx(9 / 21)


def test_out_of_stock_is_not_a_drop(found):
    box = next(f for f in found if f.sku == "BOX-04")
    assert box.out_of_stock
    assert box.days_left == 0
    assert box.drop is None


def test_no_sales_means_no_stock_forecast(found):
    hook = next(f for f in found if f.sku == "HOOK-10")
    assert hook.days_left is None
    assert hook.ad_share is None


def test_one_day_has_no_drop():
    [mug] = analyze_mug((10, 500, 1000))
    assert mug.kinds == {"ads"}
    assert mug.drop is None


def test_ads_at_exactly_15_percent_are_fine():
    assert analyze_mug((7, 105, 1000), (7, 105, 1000), (7, 105, 1000)) == []


def test_stock_that_lasts_until_delivery_is_fine():
    assert analyze_mug((10, 0, 80), (10, 0, 70)) == []


@pytest.mark.parametrize(("last_day", "is_drop"), [(14, True), (15, False)])
def test_drop_starts_at_30_percent(last_day, is_drop):
    assert bool(analyze_mug((20, 0, 1000), (last_day, 0, 900))) == is_drop


@pytest.mark.parametrize(("before", "last_day", "is_drop"), [(10, 5, True), (9, 5, False)])
def test_drop_needs_five_missing_orders(before, last_day, is_drop):
    assert bool(analyze_mug((before, 0, 1000), (last_day, 0, 900))) == is_drop


def test_product_without_fresh_row_is_skipped():
    sales, products = load(DATA / "sales.csv", DATA / "products.csv")
    fresh = [s for s in sales if s.sku != "KNIFE-09" or s.date < date(2026, 10, 8)]
    assert "KNIFE-09" not in {f.sku for f in analyze(fresh, products)}
