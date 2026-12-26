from datetime import date
from pathlib import Path

import pytest

from loader import Product, Sale, load
from signals import analyze, describe

DATA = Path(__file__).parent.parent / "data"


@pytest.fixture
def found():
    return analyze(*load(DATA / "sales.csv", DATA / "products.csv"))


def analyze_mug(*days, lead_days=7, plan=None, cost=40):
    # days: (заказы, реклама, остаток), цена 100, прибыль с заказа 45
    sales = [
        Sale(date(2026, 10, 6 + i), "MUG", orders, orders * 100, ads, stock)
        for i, (orders, ads, stock) in enumerate(days)
    ]
    return analyze(sales, {"MUG": Product("MUG", "Кружка", cost, 0.15, lead_days, plan)})


def test_project_data(found):
    assert [(f.sku, round(f.loss)) for f in found] == [
        ("NOJ-5PR", 40893), ("SHTORY-150", 26557), ("BOX-30L", 19058), ("CHASY-30BK", 11925),
        ("KRUZHKA-350", 9973), ("VAZA-ST20", 8553), ("SKOV-26", 8021), ("KRYUCHKI-6", 2753)]
    assert {f.sku for f in found if f.urgent} == {"NOJ-5PR", "BOX-30L", "VAZA-ST20", "KRYUCHKI-6"}


def test_kinds(found):
    assert {f.sku: f.kinds for f in found} == {
        "NOJ-5PR": {"stock"},
        "SHTORY-150": {"drop"},
        "KRUZHKA-350": {"ads", "stock"},
        "BOX-30L": {"stock"},
        "VAZA-ST20": {"ads"},
        "SKOV-26": {"ads"},
        "KRYUCHKI-6": {"ads", "slow"},
        "CHASY-30BK": {"slow"},
    }


def test_numbers_for_the_digest(found):
    by_sku = {f.sku: f for f in found}
    assert by_sku["KRUZHKA-350"].days_left == pytest.approx(250 / (56 / 3))
    assert by_sku["KRUZHKA-350"].ad_share == pytest.approx(4365 / 18850)
    assert by_sku["KRUZHKA-350"].lead_days == 10
    assert by_sku["SHTORY-150"].drop == pytest.approx(9 / 21)


def test_out_of_stock_is_not_a_drop(found):
    box = next(f for f in found if f.sku == "BOX-30L")
    assert box.out_of_stock
    assert box.days_left == 0
    assert box.drop is None


def test_no_sales_means_no_stock_forecast(found):
    hook = next(f for f in found if f.sku == "KRYUCHKI-6")
    assert hook.days_left is None
    assert hook.ad_share is None


def test_one_day_has_no_drop():
    [mug] = analyze_mug((10, 500, 1000))
    assert mug.kinds == {"ads"}
    assert mug.drop is None


def test_ads_at_exactly_15_percent_are_fine():
    assert analyze_mug((7, 105, 1000), (7, 105, 1000), (7, 105, 1000)) == []


def test_reminds_to_order_five_days_ahead():
    [mug] = analyze_mug((10, 0, 160), (10, 0, 150), lead_days=10)
    assert mug.kinds == {"stock"}
    assert not mug.urgent
    # заказ через неделю приедет на 17-й день: 2 дня без товара по 10 заказов
    assert mug.loss == pytest.approx(2 * 10 * 45)
    assert describe(mug) == ["Остатка на 15 дн., поставка идёт 10 дн. Пора заказывать."]


def test_too_early_to_order():
    assert analyze_mug((10, 0, 170), (10, 0, 160), lead_days=10) == []


def test_late_order_is_urgent():
    [mug] = analyze_mug((10, 0, 30), (10, 0, 20), lead_days=10)
    assert mug.urgent
    assert mug.loss == pytest.approx(7 * 10 * 45)
    assert describe(mug) == ["Остатка на 2 дн., поставка идёт 10 дн. Около 8 дн. будем без товара."]


def test_stock_for_exactly_the_delivery_time_is_not_late():
    [mug] = analyze_mug((10, 0, 110), (10, 0, 100), lead_days=10)
    assert not mug.urgent


@pytest.mark.parametrize(("last_day", "is_drop"), [(14, True), (15, False)])
def test_drop_starts_at_30_percent(last_day, is_drop):
    assert bool(analyze_mug((20, 0, 1000), (last_day, 0, 900))) == is_drop


@pytest.mark.parametrize(("before", "last_day", "is_drop"), [(10, 5, True), (9, 5, False)])
def test_drop_needs_five_missing_orders(before, last_day, is_drop):
    assert bool(analyze_mug((before, 0, 1000), (last_day, 0, 900))) == is_drop


def test_product_without_fresh_row_is_skipped():
    sales, products = load(DATA / "sales.csv", DATA / "products.csv")
    fresh = [s for s in sales if s.sku != "NOJ-5PR" or s.date < date(2026, 10, 8)]
    assert "NOJ-5PR" not in {f.sku for f in analyze(fresh, products)}


def test_uneven_orders_do_not_lose_a_day():
    [mug] = analyze_mug((17, 0, 319), (21, 0, 298), (18, 0, 280), lead_days=10)
    assert describe(mug) == ["Остатка на 15 дн., поставка идёт 10 дн. Пора заказывать."]


def test_sells_worse_than_plan():
    [mug] = analyze_mug((10, 0, 320), (10, 0, 310), (10, 0, 300), plan=15)
    assert mug.kinds == {"slow"}
    assert not mug.urgent
    assert mug.can_discount
    assert mug.loss == pytest.approx(5 * 45 * 7)
    assert describe(mug) == [
        "Продаётся хуже плана: запас ушёл бы за 20 дн., а хватит на 30 дн.", "Рекламы нет."]


@pytest.mark.parametrize(
    ("days", "plan"),
    [
        ([(10, 0, 320), (10, 0, 310), (10, 0, 300)], None),
        ([(10, 0, 320), (10, 0, 310), (10, 0, 300)], 14),
        ([(0, 0, 30), (1, 0, 29), (0, 0, 29)], 1),
        ([(10, 0, 110), (0, 0, 0), (9, 0, 190)], 10),
    ],
    ids=["нет плана", "чуть хуже плана", "редкий товар", "день без товара"],
)
def test_not_worse_than_plan(days, plan):
    assert analyze_mug(*days, plan=plan) == []


def test_running_out_matters_more_than_plan():
    [mug] = analyze_mug((1, 0, 5), (1, 0, 4), (1, 0, 3), plan=5)
    assert mug.kinds == {"stock"}


def test_drop_and_plan_are_one_finding():
    [mug] = analyze_mug((10, 0, 300), (10, 0, 290), (4, 0, 286), plan=20)
    assert mug.kinds == {"drop", "slow"}
    assert mug.loss == pytest.approx(12 * 45 * 7)


def test_no_discount_for_a_product_sold_at_a_loss():
    [mug] = analyze_mug((3, 0, 90), (3, 0, 87), (3, 0, 84), plan=10, cost=95)
    assert not mug.can_discount
    assert mug.loss == 0


def test_no_sales_are_mentioned_once(found):
    hook = next(f for f in found if f.sku == "KRYUCHKI-6")
    assert describe(hook) == ["Реклама идёт, продаж нет.", "По плану запас ушёл бы за 26 дн."]
