import json

import pytest
import requests

import advisor
from advisor import advise, allowed_actions, validate
from signals import Finding

SETTINGS = {"YANDEX_API_KEY": "test-key", "YANDEX_FOLDER_ID": "test-folder", "YANDEX_MODEL": "yandexgpt-5.1"}


def finding(sku, *kinds, out_of_stock=False, ad_share=0.1, days_left=10, can_discount=False):
    return Finding(
        sku=sku, name="Кружка", kinds=set(kinds), urgent=False, loss=1000, ad_share=ad_share,
        days_left=0 if out_of_stock else days_left, lead_days=7, drop=None, out_of_stock=out_of_stock,
        can_discount=can_discount,
    )


MUG = finding("MUG", "ads", "stock")
PAN = finding("PAN", "ads")
FOUND = [MUG, PAN]

MUG_ITEM = {"sku": "MUG", "action": "заказать поставку и снизить рекламу", "reason": "Товар скоро закончится."}
PAN_ITEM = {"sku": "PAN", "action": "снизить рекламу", "reason": "Реклама съедает прибыль."}


def answer(*items):
    return json.dumps({"items": items}, ensure_ascii=False)


GOOD = answer(MUG_ITEM, PAN_ITEM)


@pytest.fixture
def yandex(monkeypatch):
    class FakeYandex:
        def __init__(self):
            self.replies, self.requests = [], []

        def post(self, url, **kwargs):
            self.requests.append({"url": url, **kwargs})
            reply = self.replies.pop(0)
            if isinstance(reply, Exception):
                raise reply
            status, content = reply if isinstance(reply, tuple) else (200, reply)
            response = requests.Response()
            response.status_code = status
            body = {"choices": [{"message": {"content": content}}]}
            response._content = json.dumps(body).encode()
            return response

    fake = FakeYandex()
    monkeypatch.setattr(advisor.requests, "post", fake.post)
    return fake


def test_good_answer_keeps_findings_order():
    advice = validate(answer(PAN_ITEM, MUG_ITEM), FOUND)
    assert [(a.sku, a.action, a.source) for a in advice] == [
        ("MUG", "заказать поставку и снизить рекламу", "ai"),
        ("PAN", "снизить рекламу", "ai"),
    ]


@pytest.mark.parametrize(
    "raw",
    [
        answer(MUG_ITEM, PAN_ITEM, {**PAN_ITEM, "sku": "CUP"}),
        answer(MUG_ITEM),
        answer(MUG_ITEM, PAN_ITEM, PAN_ITEM),
        answer(MUG_ITEM, {**PAN_ITEM, "reason": "Реклама забирает 24% выручки."}),
        answer(MUG_ITEM, {**PAN_ITEM, "reason": "  "}),
        answer(MUG_ITEM, {**PAN_ITEM, "reason": "Дорого. " * 50}),
        answer(MUG_ITEM, {**PAN_ITEM, "action": "заказать поставку"}),
        answer(MUG_ITEM, {"sku": "PAN", "action": "снизить рекламу"}),
        answer({**MUG_ITEM, "action": "заказать поставку"}, PAN_ITEM),
        answer(MUG_ITEM, "PAN"),
        "[]",
        "null",
        '{"items": [',
        "",
    ],
)
def test_bad_answer_is_rejected(raw):
    with pytest.raises(ValueError):
        validate(raw, FOUND)


def test_numeric_sku_from_ai():
    [advice] = validate(answer({**PAN_ITEM, "sku": 1024}), [finding("1024", "ads")])
    assert advice.sku == "1024"


@pytest.mark.parametrize(
    ("found", "actions"),
    [
        (MUG, ["заказать поставку и снизить рекламу"]),
        (finding("BOX", "stock", out_of_stock=True), ["заказать поставку и снизить рекламу", "заказать поставку"]),
        (finding("BOX", "stock", out_of_stock=True, ad_share=0), ["заказать поставку"]),
        (finding("KNIFE", "stock"), ["заказать поставку"]),
        (finding("KNIFE", "stock", days_left=4), ["заказать поставку и снизить рекламу", "заказать поставку"]),
        (PAN, ["снизить рекламу", "проверить карточку и цену"]),
        (finding("CURTAIN", "drop"), ["проверить карточку и цену", "наблюдать"]),
        (finding("CLOCK", "slow"), ["проверить цену, карточку и отзывы"]),
        (finding("CLOCK", "slow", can_discount=True), ["проверить цену, карточку и отзывы, попробовать скидку"]),
        (finding("CLOCK", "slow", "drop"), ["проверить цену, карточку и отзывы"]),
        (finding("HOOK", "ads", "slow"), ["снизить рекламу", "проверить цену, карточку и отзывы"]),
        (finding("VASE", "ads", "drop"), ["снизить рекламу", "проверить карточку и цену", "наблюдать"]),
    ],
)
def test_actions_fit_signals(found, actions):
    assert allowed_actions(found) == actions


def test_request(yandex):
    yandex.replies = [GOOD]
    assert {a.source for a in advise(FOUND, SETTINGS)} == {"ai"}
    [sent] = yandex.requests
    assert sent["url"] == "https://ai.api.cloud.yandex.net/v1/chat/completions"
    assert sent["headers"]["Authorization"] == "Api-Key test-key"
    assert sent["headers"]["x-data-logging-enabled"] == "false"
    assert sent["json"]["model"] == "gpt://test-folder/yandexgpt-5.1"
    assert sent["timeout"] == 30


def test_second_try_after_bad_answer(yandex):
    yandex.replies = ["не json", GOOD]
    assert {a.source for a in advise(FOUND, SETTINGS)} == {"ai"}
    assert len(yandex.requests) == 2


def test_template_after_two_bad_answers(yandex):
    yandex.replies = ["не json", None]
    advice = advise(FOUND, SETTINGS)
    assert [(a.sku, a.action, a.source) for a in advice] == [
        ("MUG", "заказать поставку и снизить рекламу", "template"),
        ("PAN", "снизить рекламу", "template"),
    ]


@pytest.mark.parametrize("failure", [requests.Timeout(), requests.ConnectionError(), (401, "")])
def test_template_when_yandex_is_unavailable(yandex, failure):
    yandex.replies = [failure]
    assert {a.source for a in advise(FOUND, SETTINGS)} == {"template"}
    assert len(yandex.requests) == 1


@pytest.mark.parametrize("settings", [{}, {**SETTINGS, "YANDEX_API_KEY": ""}, {**SETTINGS, "YANDEX_FOLDER_ID": ""}])
def test_no_key_means_no_request(yandex, settings):
    assert {a.source for a in advise(FOUND, settings)} == {"template"}
    assert yandex.requests == []


def test_nothing_found_means_no_request(yandex):
    assert advise([], SETTINGS) == []
    assert yandex.requests == []


def test_only_five_products_are_sent(yandex):
    yandex.replies = [requests.Timeout()]
    advice = advise([finding(f"SKU-{i}", "ads") for i in range(7)], SETTINGS)
    assert len(advice) == 5
    assert "SKU-5" not in json.dumps(yandex.requests[0]["json"])
