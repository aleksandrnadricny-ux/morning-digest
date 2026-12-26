import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path

import requests

from signals import MAX_SHOWN, describe

URL = "https://ai.api.cloud.yandex.net/v1/chat/completions"
PROMPT = Path(__file__).parent / "prompts" / "advice.md"
TIMEOUT = 30
ATTEMPTS = 2
MAX_REASON = 300

ORDER = "заказать поставку"
CUT_ADS = "снизить рекламу"
ORDER_AND_CUT_ADS = "заказать поставку и снизить рекламу"
CHECK_CARD = "проверить карточку и цену"
WATCH = "наблюдать"
CHECK_SALES = "проверить цену, карточку и отзывы"
CHECK_SALES_AND_DISCOUNT = "проверить цену, карточку и отзывы, попробовать скидку"
ACTIONS = [ORDER, CUT_ADS, ORDER_AND_CUT_ADS, CHECK_CARD, WATCH, CHECK_SALES, CHECK_SALES_AND_DISCOUNT]

TEMPLATE_REASONS = {
    ORDER: "Запас подходит к концу, а поставка едет не один день.",
    CUT_ADS: "Реклама стоит дороже, чем позволяют продажи.",
    ORDER_AND_CUT_ADS: "Запаса не хватает, а реклама продолжает тратить деньги.",
    CHECK_CARD: "Заказы резко упали, хотя товар есть в наличии.",
    CHECK_SALES: "Запас лежит дольше, чем рассчитывали.",
    CHECK_SALES_AND_DISCOUNT: "Запас лежит дольше, чем рассчитывали.",
}

SCHEMA = {
    "type": "object",
    "properties": {
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "sku": {"type": "string"},
                    "action": {"type": "string", "enum": ACTIONS},
                    "reason": {"type": "string"},
                },
                "required": ["sku", "action", "reason"],
            },
        }
    },
    "required": ["items"],
}

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Advice:
    sku: str
    action: str
    reason: str
    source: str  # ai или template


def advise(findings, settings) -> list[Advice]:
    findings = findings[:MAX_SHOWN]
    if not findings:
        return []
    if not settings.get("YANDEX_API_KEY") or not settings.get("YANDEX_FOLDER_ID"):
        log.warning("Нет ключа или каталога Яндекса, советы будут по шаблону")
        return _template(findings)

    for attempt in range(1, ATTEMPTS + 1):
        try:
            return validate(_ask(findings, settings), findings)
        except requests.RequestException as error:
            log.warning("YandexGPT недоступен: %s", error)
            break
        except ValueError as error:
            log.warning("Ответ ИИ не прошёл проверку (попытка %s): %s", attempt, error)
    return _template(findings)


def allowed_actions(finding) -> list[str]:
    actions = []
    if "stock" in finding.kinds:
        if "ads" in finding.kinds:
            actions.append(ORDER_AND_CUT_ADS)
        elif finding.order_is_late and finding.ad_share != 0:
            actions += [ORDER_AND_CUT_ADS, ORDER]
        else:
            actions.append(ORDER)
    elif "ads" in finding.kinds:
        actions.append(CUT_ADS)
    if "slow" in finding.kinds:
        return actions + [CHECK_SALES_AND_DISCOUNT if finding.can_discount else CHECK_SALES]
    if "ads" in finding.kinds and "stock" not in finding.kinds:
        actions.append(CHECK_CARD)
    if "drop" in finding.kinds:
        actions += [a for a in (CHECK_CARD, WATCH) if a not in actions]
    return actions


def validate(raw, findings) -> list[Advice]:
    data = json.loads(raw)
    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
        raise ValueError("нет списка items")

    expected = sorted(f.sku for f in findings)
    received = sorted(str(item.get("sku")) for item in items)
    if received != expected:
        raise ValueError(f"ждали товары {expected}, пришли {received}")

    by_sku = {str(item["sku"]): item for item in items}
    advice = []
    for finding in findings:
        item = by_sku[finding.sku]
        action, reason = item.get("action"), str(item.get("reason") or "").strip()
        if action not in allowed_actions(finding):
            raise ValueError(f"{finding.sku}: действие «{action}» не подходит к сигналам")
        if not reason or len(reason) > MAX_REASON:
            raise ValueError(f"{finding.sku}: пояснение пустое или слишком длинное")
        if re.search(r"\d", reason):
            raise ValueError(f"{finding.sku}: в пояснении есть цифры")
        advice.append(Advice(finding.sku, action, reason, "ai"))
    return advice


def _ask(findings, settings):
    folder = settings["YANDEX_FOLDER_ID"]
    model = settings.get("YANDEX_MODEL") or "yandexgpt-5.1"
    response = requests.post(
        URL,
        headers={
            "Authorization": f"Api-Key {settings['YANDEX_API_KEY']}",
            "OpenAI-Project": folder,
            "x-data-logging-enabled": "false",
        },
        json={
            "model": f"gpt://{folder}/{model}",
            "temperature": 0.3,
            "messages": [
                {"role": "system", "content": PROMPT.read_text(encoding="utf-8")},
                {"role": "user", "content": json.dumps(_products_for_ai(findings), ensure_ascii=False)},
            ],
            "response_format": {"type": "json_schema", "json_schema": {"name": "advice", "schema": SCHEMA}},
        },
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    try:
        return response.json()["choices"][0]["message"]["content"] or ""
    except (LookupError, TypeError) as error:
        raise ValueError("в ответе нет текста") from error


def _products_for_ai(findings):
    return [
        {
            "sku": f.sku,
            "name": f.name,
            "problems": describe(f),
            "urgent": f.urgent,
            "allowed_actions": allowed_actions(f),
        }
        for f in findings
    ]


def _template(findings):
    advice = []
    for finding in findings:
        action = allowed_actions(finding)[0]
        advice.append(Advice(finding.sku, action, TEMPLATE_REASONS[action], "template"))
    return advice
