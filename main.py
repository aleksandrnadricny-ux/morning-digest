import argparse
import os
import sys
from pathlib import Path

from dotenv import dotenv_values

from advisor import advise
from loader import DataError, load
from message import SendError, render, send
from signals import analyze
from storage import save, streaks

ROOT = Path(__file__).parent
SALES = ROOT / "data" / "sales.csv"
PRODUCTS = ROOT / "data" / "products.csv"
ENV_FILE = ROOT / ".env"
DB_FILE = ROOT / "history.db"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Утренняя сводка по магазину")
    parser.add_argument("--dry-run", action="store_true", help="показать сводку, не отправляя в Telegram")
    args = parser.parse_args(argv)
    # Старая консоль Windows не знает «₽» и «→», без этого print упадёт.
    sys.stdout.reconfigure(errors="replace")

    settings = {**dotenv_values(ENV_FILE), **os.environ}
    token, chat_id = settings.get("TELEGRAM_BOT_TOKEN"), settings.get("TELEGRAM_CHAT_ID")
    if not args.dry_run and not (token and chat_id):
        print("Заполните TELEGRAM_BOT_TOKEN и TELEGRAM_CHAT_ID в .env или запустите с --dry-run", file=sys.stderr)
        return 1

    try:
        sales, products = load(SALES, PRODUCTS)
        day = max(sale.date for sale in sales)
        findings = analyze(sales, products)
        advice = advise(findings, settings)
        save(DB_FILE, day, findings, advice)
        no_data = sorted(products.keys() - {sale.sku for sale in sales if sale.date == day})
        text = render(day, findings, advice, streaks(DB_FILE, day), no_data)
        print(text)
        if not args.dry_run:
            send(text, token, chat_id)
            print("\nОтправлено в Telegram")
    except (DataError, SendError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
