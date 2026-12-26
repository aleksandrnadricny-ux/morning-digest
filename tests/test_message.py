from datetime import date
from pathlib import Path

import pytest
import requests

import message
from advisor import Advice, advise
from loader import load
from message import SendError, render, send
from signals import analyze

DATA = Path(__file__).parent.parent / "data"
DAY = date(2026, 10, 8)
TOKEN = "123456:SECRET"


@pytest.fixture
def found():
    return analyze(*load(DATA / "sales.csv", DATA / "products.csv"))


def test_digest(found):
    text = render(DAY, found, advise(found, {}), {"KRUZHKA-350": 3, "LAMPA-SB12": 1})
    assert "Сводка за 08.10.2026" in text
    assert "Ещё 5: KOVRIK-6090, POL-5090-GR, VAZA-ST20, SKOV-26, KRYUCHKI-6" in text
    assert """4. KRUZHKA-350 Кружка керамическая 350 мл: срочно, 3-й день подряд
Остатка на 2 дн., поставка идёт 10 дн. Около 8 дн. будем без товара. Реклама 23% выручки.
Риск за неделю: около 19 000 ₽ прибыли
→ Заказать поставку и снизить рекламу.""" in text
    assert "1. LAMPA-SB12 Лампа настольная\n" in text
    assert "Товар закончился, поставка идёт 7 дн." in text
    assert "Заказов на 43% меньше обычного." in text


def test_ads_without_sales(found):
    hook = [f for f in found if f.sku == "KRYUCHKI-6"]
    assert "Реклама идёт, продаж нет." in render(DAY, hook, advise(hook, {}), {})


def test_nothing_to_report():
    assert "Всё в порядке" in render(DAY, [], [], {})


def test_template_is_marked(found):
    by_ai = [Advice(a.sku, a.action, a.reason, "ai") for a in advise(found, {})]
    assert "по шаблону" in render(DAY, found, advise(found, {}), {})
    assert "по шаблону" not in render(DAY, found, by_ai, {})


def test_fits_telegram_limit(found):
    many = found[:5] * 200
    advice = [Advice(f.sku, "наблюдать", "а" * 300, "ai") for f in found[:5]]
    text = render(DAY, many, advice, {})
    assert "Ещё 995:" in text
    assert len(text) < 4096


def reply(status, body):
    response = requests.Response()
    response.status_code = status
    response._content = body
    return response


def test_send(monkeypatch):
    sent = {}
    monkeypatch.setattr(
        message.requests, "post", lambda url, **kwargs: sent.update(url=url, **kwargs) or reply(200, b'{"ok": true}')
    )
    send("Привет", TOKEN, "42")
    assert sent["url"] == f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    assert sent["json"] == {"chat_id": "42", "text": "Привет"}


def test_telegram_refusal_explains_why(monkeypatch):
    body = b'{"ok": false, "description": "Bad Request: chat not found"}'
    monkeypatch.setattr(message.requests, "post", lambda url, **kwargs: reply(400, body))
    with pytest.raises(SendError, match="chat not found"):
        send("Привет", TOKEN, "42")


def test_refusal_without_json(monkeypatch):
    monkeypatch.setattr(message.requests, "post", lambda url, **kwargs: reply(502, b"<html>"))
    with pytest.raises(SendError, match="502"):
        send("Привет", TOKEN, "42")


def test_products_without_fresh_data_are_named(found):
    text = render(DAY, found, advise(found, {}), {}, ["LAMPA-SB12", "KOVRIK-6090"])
    assert "Нет данных за этот день: LAMPA-SB12, KOVRIK-6090" in text
    assert "Нет данных за этот день: LAMPA-SB12" in render(DAY, [], [], {}, ["LAMPA-SB12"])


def test_sold_out_product_with_ads(found):
    assert "Товар закончился, поставка идёт 7 дн. Реклама не выключена." in render(DAY, found, advise(found, {}), {})
