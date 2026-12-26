from datetime import date
from pathlib import Path

import pytest

from loader import DataError, load

DATA = Path(__file__).parent.parent / "data"
SALES = "дата,sku,заказы,выручка,реклама,остаток\n"
PRODUCTS = "sku,название,себестоимость,комиссия %,срок поставки (дней),план заказов в день\nKRUZHKA-350,Кружка,140,15,10,20\n"


def load_text(tmp_path, sales, products=PRODUCTS, encoding="utf-8"):
    (tmp_path / "s.csv").write_bytes(sales.encode(encoding))
    (tmp_path / "p.csv").write_bytes(products.encode(encoding))
    return load(tmp_path / "s.csv", tmp_path / "p.csv")


def test_loads_project_data():
    sales, products = load(DATA / "sales.csv", DATA / "products.csv")
    assert len(sales) == 36
    assert len(products) == 12
    mug = [s for s in sales if s.sku == "KRUZHKA-350"]
    assert [s.stock for s in mug] == [288, 267, 250]
    assert mug[0].date == date(2026, 10, 6)
    assert mug[0].revenue == 5780
    assert products["KRUZHKA-350"].commission == 0.15


def test_reads_excel_export(tmp_path):
    sales, products = load_text(
        tmp_path,
        "дата;sku;заказы;выручка;реклама;остаток\n06.10.2026;KRUZHKA-350;18;6 120;1450,50;40\n",
        PRODUCTS.replace(",", ";"),
        encoding="cp1251",
    )
    assert (sales[0].revenue, sales[0].ads) == (6120, 1450.5)
    assert products["KRUZHKA-350"].name == "Кружка"


def test_reads_bom_and_skips_blank_rows(tmp_path):
    sales, _ = load_text(
        tmp_path, SALES + "06.10.2026,KRUZHKA-350,18,6120,1450,40,,\n,,,,,\n", encoding="utf-8-sig"
    )
    assert len(sales) == 1


@pytest.mark.parametrize(
    "bad_row",
    [
        "07.10.2026,KRUZHKA-350,много,6120,1450,40",
        "07.10.2026,KRUZHKA-350,18,-5,1450,40",
        "07.10.2026,KRUZHKA-350,18,nan,1450,40",
        "07.10.2026,KRUZHKA-350,1.5,6120,1450,40",
        "07.10.2026,KRUZHKA-350,18,6120,1450",
        "07.10.2026,KRUZHKA-350,18,6120,1450,50,40",  # запятая в расходе 1450,50
        "31.02.2026,KRUZHKA-350,18,6120,1450,40",
        "06.10.2026,KRUZHKA-350,18,6120,1450,40",  # дубль первой строки
    ],
)
def test_bad_row_names_its_line(tmp_path, bad_row):
    with pytest.raises(DataError, match="строка 3"):
        load_text(tmp_path, SALES + "06.10.2026,KRUZHKA-350,18,6120,1450,40\n" + bad_row + "\n")


def test_unknown_sku_is_named(tmp_path):
    with pytest.raises(DataError, match="CUP-99"):
        load_text(tmp_path, SALES + "06.10.2026,CUP-99,18,6120,1450,40\n")


def test_empty_lead_time_becomes_seven_days(tmp_path):
    _, products = load_text(
        tmp_path,
        SALES + "06.10.2026,KRUZHKA-350,18,6120,1450,40\n",
        PRODUCTS.replace("15,10", "15,"),
    )
    assert products["KRUZHKA-350"].lead_days == 7


def test_empty_plan_means_no_plan(tmp_path):
    row = SALES + "06.10.2026,KRUZHKA-350,18,6120,1450,40\n"
    _, with_plan = load_text(tmp_path, row)
    _, without_plan = load_text(tmp_path, row, PRODUCTS.replace("10,20", "10,"))
    assert with_plan["KRUZHKA-350"].plan_orders == 20
    assert without_plan["KRUZHKA-350"].plan_orders is None


def test_missing_column_is_named(tmp_path):
    with pytest.raises(DataError, match="остаток"):
        load_text(tmp_path, "дата,sku,заказы,выручка,реклама\n06.10.2026,KRUZHKA-350,18,6120,1450\n")


def test_table_without_rows_and_missing_file(tmp_path):
    with pytest.raises(DataError, match="нет данных"):
        load_text(tmp_path, SALES)
    with pytest.raises(DataError, match="не найден"):
        load(tmp_path / "nope.csv", tmp_path / "p.csv")
