import requests

from signals import MAX_SHOWN, describe

TIMEOUT = 30
MAX_REST = 10


class SendError(Exception):
    pass


def render(date, findings, advice, streaks, no_data=()) -> str:
    title = f"Сводка за {date:%d.%m.%Y}"
    by_sku = {a.sku: a for a in advice}
    blocks = [title]
    if not findings:
        blocks.append("Всё в порядке: проблемных товаров нет.")
    for number, finding in enumerate(findings[:MAX_SHOWN], 1):
        blocks.append(f"{number}. {_product_text(finding, by_sku[finding.sku], streaks.get(finding.sku, 1))}")

    rest = [f.sku for f in findings[MAX_SHOWN:]]
    if rest:
        blocks.append(f"Ещё {len(rest)}: {_sku_list(rest)}")
    if no_data:
        blocks.append(f"Нет данных за этот день: {_sku_list(no_data)}")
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


def _sku_list(skus):
    return ", ".join(skus[:MAX_REST]) + (" и другие" if len(skus) > MAX_REST else "")


def _product_text(finding, advice, streak):
    marks = []
    if finding.urgent:
        marks.append("срочно")
    if streak > 1:
        marks.append(f"{streak}-й день подряд")
    lines = [f"{finding.sku} {finding.name}" + (f": {', '.join(marks)}" if marks else "")]
    lines.append(" ".join(describe(finding)))
    if finding.loss:
        lines.append(f"Риск за неделю: около {_money(finding.loss)} прибыли")
    lines.append(f"→ {advice.action.capitalize()}. {advice.reason}")
    return "\n".join(lines)


def _money(value):
    # Оценка грубая, поэтому оставляем две значащие цифры: 21 576 → 22 000.
    rounded = int(float(f"{value:.2g}"))
    return f"{rounded:,} ₽".replace(",", " ")
