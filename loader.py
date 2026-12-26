import csv
import math
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

DEFAULT_LEAD_DAYS = 7

SALES_COLUMNS = ("дата", "sku", "заказы", "выручка", "реклама", "остаток")
PRODUCT_COLUMNS = ("sku", "название", "себестоимость", "комиссия %", "срок поставки (дней)", "план заказов в день")


# Плохую строку не пропускаем: сводка по битым данным хуже, чем её отсутствие.
class DataError(Exception):
    pass


@dataclass(frozen=True)
class Product:
    sku: str
    name: str
    cost: float
    commission: float  # доля: 0.15 = 15%
    lead_days: int
    plan_orders: float | None = None


@dataclass(frozen=True)
class Sale:
    date: date
    sku: str
    orders: int
    revenue: float
    ads: float
    stock: int


def load(sales_path, products_path) -> tuple[list[Sale], dict[str, Product]]:
    products = {}
    for where, row in _rows(products_path, PRODUCT_COLUMNS):
        sku = _sku(row, where)
        if sku in products:
            raise DataError(f"{where}: товар {sku} уже есть в справочнике")
        lead = row["срок поставки (дней)"]
        products[sku] = Product(
            sku=sku,
            name=row["название"] or sku,
            cost=_number(row, "себестоимость", where),
            commission=_number(row, "комиссия %", where) / 100,
            lead_days=_integer(row, "срок поставки (дней)", where) if lead else DEFAULT_LEAD_DAYS,
            plan_orders=_number(row, "план заказов в день", where) if row["план заказов в день"] else None,
        )

    sales, seen = [], set()
    for where, row in _rows(sales_path, SALES_COLUMNS):
        sku, day = _sku(row, where), _date(row, where)
        if sku not in products:
            raise DataError(f"{where}: товара {sku} нет в справочнике")
        if (day, sku) in seen:
            raise DataError(f"{where}: {sku} за {day:%d.%m.%Y} встречается дважды")
        seen.add((day, sku))
        sales.append(
            Sale(
                date=day,
                sku=sku,
                orders=_integer(row, "заказы", where),
                revenue=_number(row, "выручка", where),
                ads=_number(row, "реклама", where),
                stock=_integer(row, "остаток", where),
            )
        )
    return sales, products


def _rows(path, columns):
    path = Path(path)
    try:
        raw = path.read_bytes()
    except OSError as error:
        raise DataError(f"Файл не найден или не открывается: {path}") from error

    # Excel на русской Windows сохраняет CSV в cp1251 и с «;» вместо запятой.
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1251", errors="replace")
    lines = text.splitlines()
    delimiter = ";" if lines and ";" in lines[0] else ","

    reader = csv.reader(lines, delimiter=delimiter)
    header = [cell.strip().lower() for cell in next(reader, [])]
    missing = [column for column in columns if column not in header]
    if missing:
        raise DataError(f"{path.name}: нет столбцов: {', '.join(missing)}")

    found = False
    for cells in reader:
        cells = [cell.strip() for cell in cells]
        if not any(cells):
            continue
        found = True
        where = f"{path.name}, строка {reader.line_num}"
        if any(cells[len(header):]):
            raise DataError(f"{where}: ячеек больше, чем столбцов. Возможно, дробь записана через запятую")
        cells += [""] * (len(header) - len(cells))
        yield where, dict(zip(header, cells))
    if not found:
        raise DataError(f"{path.name}: нет данных")


def _sku(row, where) -> str:
    if not row["sku"]:
        raise DataError(f"{where}: не указан sku")
    return row["sku"].upper()


def _date(row, where) -> date:
    for pattern in ("%d.%m.%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(row["дата"], pattern).date()
        except ValueError:
            pass
    raise DataError(f"{where}: дата «{row['дата']}» не похожа на 06.10.2026")


def _number(row, column, where) -> float:
    text = "".join(row[column].split()).replace(",", ".")
    try:
        value = float(text)
    except ValueError:
        value = math.nan
    if not math.isfinite(value) or value < 0:
        raise DataError(f"{where}: в столбце «{column}» нужно число от 0, а там «{row[column]}»")
    return value


def _integer(row, column, where) -> int:
    value = _number(row, column, where)
    if value != int(value):
        raise DataError(f"{where}: в столбце «{column}» нужно целое число, а там «{row[column]}»")
    return int(value)
