import requests

from signals import MAX_SHOWN

TIMEOUT = 30
MAX_REST = 10


class SendError(Exception):
    pass


def render(date, findings, advice, streaks) -> str:
    title = f"Сводка за {date:%d.%m.%Y}"
    if not findings:
        return f"{title}\n\nВсё в порядке: проблемных товаров нет."

    by_sku = {a.sku: a for a in advice}
    blocks = [title]
    for number, finding in enumerate(findings[:MAX_SHOWN], 1):
        blocks.append(f"{number}. {_block(finding, by_sku[finding.sku], streaks.get(finding.sku, 1))}")

    rest = [f.sku for f in findings[MAX_SHOWN:]]
    if rest:
        tail = " и другие" if len(rest) > MAX_REST else ""
        blocks.append(f"Ещё {len(rest)}: {', '.join(rest[:MAX_REST])}{tail}")
    if any(a.source == "template" for a in advice):
        blocks.append("Советы по шаблону, без ИИ.")
    return "\n\n".join(blocks)


def send(text, token, chat_id):
    try:
        response = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": text},
            timeout=TIMEOUT,
        )
    except requests.RequestException as error:
        # В тексте ошибки requests есть адрес с токеном, поэтому показываем только её тип.
        raise SendError(f"Telegram недоступен: {type(error).__name__}") from None
    if not response.ok:
        try:
            reason = response.json()["description"]
        except (ValueError, LookupError, TypeError):
            reason = "без пояснения"
        raise SendError(f"Telegram не принял сообщение: {response.status_code}, {reason}")


def _block(finding, advice, streak):
    marks = []
    if finding.urgent:
        marks.append("срочно")
    if streak > 1:
        marks.append(f"{streak}-й день подряд")
    lines = [f"{finding.sku} {finding.name}" + (f": {', '.join(marks)}" if marks else "")]
    lines.append(" ".join(_facts(finding)))
    if finding.loss:
        lines.append(f"Риск: около {_money(finding.loss)} прибыли")
    lines.append(f"→ {advice.action.capitalize()}. {advice.reason}")
    return "\n".join(lines)


def _facts(finding):
    facts = []
    if "stock" in finding.kinds:
        if finding.out_of_stock:
            stock = "Товар закончился"
        elif finding.days_left < 1:
            stock = "Остатка меньше чем на день"
        else:
            stock = f"Остатка на {int(finding.days_left)} дн."
        facts.append(f"{stock}, поставка идёт {finding.lead_days} дн.")
    if "ads" in finding.kinds:
        if finding.ad_share is None:
            facts.append("Реклама идёт, продаж нет.")
        else:
            facts.append(f"Реклама {finding.ad_share:.0%} выручки.")
    if "drop" in finding.kinds:
        facts.append(f"Заказов на {finding.drop:.0%} меньше обычного.")
    return facts


def _money(value):
    # Оценка грубая, поэтому оставляем две значащие цифры: 20 860 → 21 000.
    rounded = int(float(f"{value:.2g}"))
    return f"{rounded:,} ₽".replace(",", " ")
