from collections import defaultdict
from dataclasses import dataclass

AD_SHARE_LIMIT = 0.15
URGENT_DAYS_LEFT = 3
DROP_LIMIT = 0.30
DROP_MIN_ORDERS = 5
LOSS_DAYS = 7
MAX_SHOWN = 5


@dataclass(frozen=True)
class Finding:
    sku: str
    name: str
    kinds: set[str]  # ads, stock, drop
    urgent: bool
    loss: float
    ad_share: float | None
    days_left: float | None
    lead_days: int
    drop: float | None
    out_of_stock: bool


def analyze(sales, products) -> list[Finding]:
    by_sku = defaultdict(list)
    for sale in sorted(sales, key=lambda s: s.date):
        by_sku[sale.sku].append(sale)

    findings = [_check(products[sku], days) for sku, days in by_sku.items()]
    return sorted((f for f in findings if f.kinds), key=lambda f: -f.loss)


def _check(product, days):
    revenue = sum(d.revenue for d in days)
    ads = sum(d.ads for d in days)
    orders = sum(d.orders for d in days)
    price = revenue / orders if orders else 0
    unit_profit = price * (1 - product.commission) - product.cost
    last = days[-1]
    kinds, losses, urgent = set(), [], False

    # Копейки округляем, иначе ровно 15% может оказаться «больше» из-за float.
    extra_ads = round(ads - revenue * AD_SHARE_LIMIT, 2)
    if extra_ads > 0:
        kinds.add("ads")
        losses.append(extra_ads / len(days) * LOSS_DAYS)
        urgent = orders * unit_profit < ads

    daily_orders = _average_orders(days)
    days_left = last.stock / daily_orders if daily_orders else None
    if days_left is not None and days_left < product.lead_days:
        kinds.add("stock")
        losses.append((product.lead_days - days_left) * daily_orders * unit_profit)
        urgent = urgent or days_left < URGENT_DAYS_LEFT

    drop = None
    usual_orders = _average_orders(days[:-1])
    if usual_orders and last.stock > 0:
        missing = usual_orders - last.orders
        if missing >= DROP_MIN_ORDERS and round(missing / usual_orders, 4) >= DROP_LIMIT:
            kinds.add("drop")
            drop = missing / usual_orders
            losses.append(missing * unit_profit * LOSS_DAYS)

    return Finding(
        sku=product.sku,
        name=product.name,
        kinds=kinds,
        urgent=urgent,
        loss=max(losses + [0]),
        ad_share=ads / revenue if revenue else None,
        days_left=days_left,
        lead_days=product.lead_days,
        drop=drop,
        out_of_stock=last.stock == 0,
    )


def _average_orders(days):
    # В день, когда товар кончился, заказов меньше, чем спроса.
    in_stock = [d for d in days if d.stock > 0] or days
    return sum(d.orders for d in in_stock) / len(in_stock) if in_stock else 0
