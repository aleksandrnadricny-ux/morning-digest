import math
from collections import defaultdict
from dataclasses import dataclass

AD_SHARE_LIMIT = 0.15
ORDER_AHEAD_DAYS = 5
DROP_LIMIT = 0.30
MIN_MISSING_ORDERS = 5
SLOW_FACTOR = 1.5
LOSS_DAYS = 7
MAX_SHOWN = 5


@dataclass(frozen=True)
class Finding:
    sku: str
    name: str
    kinds: set[str]  # ads, stock, drop, slow
    urgent: bool
    loss: float
    ad_share: float | None
    days_left: float | None
    lead_days: int
    drop: float | None
    out_of_stock: bool
    plan_days: float | None = None
    can_discount: bool = False

    @property
    def order_is_late(self) -> bool:
        return "stock" in self.kinds and self.days_left < self.lead_days


def analyze(sales, products) -> list[Finding]:
    by_sku = defaultdict(list)
    for sale in sorted(sales, key=lambda s: s.date):
        by_sku[sale.sku].append(sale)

    # Товар без строки за последний день не считаем: совет вышел бы по старым цифрам.
    last_day = max(sale.date for sale in sales)
    findings = [
        _check_product(products[sku], days) for sku, days in by_sku.items() if days[-1].date == last_day
    ]
    return sorted((f for f in findings if f.kinds), key=lambda f: -f.loss)


def describe(finding) -> list[str]:
    facts = []
    if "stock" in finding.kinds:
        if finding.out_of_stock:
            stock = "Товар закончился"
        elif finding.days_left < 1:
            stock = "Остатка меньше чем на день"
        else:
            stock = f"Остатка на {int(finding.days_left)} дн."
        facts.append(f"{stock}, поставка идёт {finding.lead_days} дн.")
        if not finding.order_is_late:
            facts[-1] += " Пора заказывать."
        elif not finding.out_of_stock:
            facts[-1] += f" Около {math.ceil(finding.lead_days - finding.days_left)} дн. будем без товара."
    if "ads" in finding.kinds:
        if finding.ad_share is None:
            facts.append("Реклама идёт, продаж нет.")
        else:
            facts.append(f"Реклама {finding.ad_share:.0%} выручки.")
    elif finding.order_is_late and finding.ad_share != 0:
        facts.append("Реклама не выключена.")
    if "drop" in finding.kinds:
        facts.append(f"Заказов на {finding.drop:.0%} меньше обычного.")
    if "slow" in finding.kinds:
        planned = f"запас ушёл бы за {int(finding.plan_days)} дн."
        if "ads" in finding.kinds and finding.ad_share is None:
            facts.append(f"По плану {planned}")
        elif finding.days_left is None:
            facts.append(f"Продаж нет, а по плану {planned}")
        else:
            facts.append(f"Продаётся хуже плана: {planned}, а хватит на {int(finding.days_left)} дн.")
        if "ads" not in finding.kinds:
            facts.append("Реклама идёт." if finding.ad_share else "Рекламы нет.")
    return facts


def _check_product(product, days):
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
    days_left = round(last.stock / daily_orders, 9) if daily_orders else None
    if days_left is not None and days_left <= product.lead_days + ORDER_AHEAD_DAYS:
        kinds.add("stock")
        # Сколько дней продаж добавит к простою ещё одна неделя без заказа.
        lost_days = min(LOSS_DAYS, product.lead_days + LOSS_DAYS - days_left)
        losses.append(lost_days * daily_orders * unit_profit)
        urgent = urgent or days_left < product.lead_days

    drop = None
    usual_orders = _average_orders(days[:-1])
    if usual_orders and last.stock > 0:
        missing = usual_orders - last.orders
        if missing >= MIN_MISSING_ORDERS and round(missing / usual_orders, 4) >= DROP_LIMIT:
            kinds.add("drop")
            drop = missing / usual_orders
            losses.append(missing * unit_profit * LOSS_DAYS)

    plan = product.plan_orders
    if plan and last.stock > 0 and "stock" not in kinds:
        days_in_stock = sum(d.stock > 0 for d in days)
        missing = (plan - daily_orders) * days_in_stock
        if plan >= round(daily_orders * SLOW_FACTOR, 9) and missing >= MIN_MISSING_ORDERS:
            kinds.add("slow")
            losses.append((plan - daily_orders) * unit_profit * LOSS_DAYS)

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
        plan_days=last.stock / plan if plan else None,
        can_discount=unit_profit > 0,
    )


def _average_orders(days):
    # В день, когда товар кончился, заказов меньше, чем спроса.
    in_stock = [d for d in days if d.stock > 0] or days
    return sum(d.orders for d in in_stock) / len(in_stock) if in_stock else 0
