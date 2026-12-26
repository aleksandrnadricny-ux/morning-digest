import sqlite3

import pytest
import requests

import main

TOKEN = "123456:SECRET"


@pytest.fixture
def app(tmp_path, monkeypatch):
    for name in ("YANDEX_API_KEY", "YANDEX_FOLDER_ID", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(main, "ENV_FILE", tmp_path / ".env")
    monkeypatch.setattr(main, "DB_FILE", tmp_path / "history.db")
    monkeypatch.setattr(requests, "post", lambda *args, **kwargs: pytest.fail("лишний запрос в сеть"))
    return tmp_path


def saved(app):
    conn = sqlite3.connect(app / "history.db")
    [count] = conn.execute("SELECT count(*) FROM findings").fetchone()
    conn.close()
    return count


def test_dry_run_without_keys(app, capsys):
    assert main.main(["--dry-run"]) == 0
    assert "KNIFE-09" in capsys.readouterr().out
    assert saved(app) == 7


def test_no_telegram_settings(app, capsys):
    assert main.main([]) == 1
    assert "TELEGRAM_BOT_TOKEN" in capsys.readouterr().err


def test_bad_table(app, capsys, monkeypatch):
    (app / "sales.csv").write_text("дата,sku\n", encoding="utf-8")
    monkeypatch.setattr(main, "SALES", app / "sales.csv")
    assert main.main(["--dry-run"]) == 1
    assert "нет столбцов" in capsys.readouterr().err


def unauthorized(url, **kwargs):
    response = requests.Response()
    response.status_code = 401
    response.url = url
    response._content = b'{"ok": false, "description": "Unauthorized"}'
    return response


def no_network(url, **kwargs):
    raise requests.ConnectionError(f"Max retries exceeded with url: {url}")


@pytest.mark.parametrize("post", [unauthorized, no_network])
def test_send_failure_keeps_history_and_hides_token(app, capsys, monkeypatch, post):
    (app / ".env").write_text(f"TELEGRAM_BOT_TOKEN={TOKEN}\nTELEGRAM_CHAT_ID=42\n", encoding="utf-8")
    monkeypatch.setattr(requests, "post", post)
    assert main.main([]) == 1
    output = capsys.readouterr()
    assert "Telegram" in output.err
    assert "SECRET" not in output.out + output.err
    assert saved(app) == 7


def test_missing_product_gets_into_digest(app, capsys, monkeypatch):
    rows = main.SALES.read_text(encoding="utf-8").splitlines(keepends=True)
    (app / "sales.csv").write_text(
        "".join(r for r in rows if not r.startswith("08.10.2026,KNIFE-09")), encoding="utf-8"
    )
    monkeypatch.setattr(main, "SALES", app / "sales.csv")
    assert main.main(["--dry-run"]) == 0
    assert "Нет данных за этот день: KNIFE-09" in capsys.readouterr().out
