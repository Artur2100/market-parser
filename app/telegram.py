import logging
import os
import requests
from app.models import Product

log = logging.getLogger("market-parser")


def send_product_alerts(products: list[Product], min_score: float = 25, limit: int = 10) -> int:
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        log.info("Telegram не настроен: добавьте TELEGRAM_BOT_TOKEN и TELEGRAM_CHAT_ID в GitHub Actions secrets.")
        return 0

    # Отправляем только товары с подтверждённой положительной оценочной маржой.
    candidates = [
        p for p in products
        if p.score >= min_score
        and p.estimated_margin_rub is not None
        and p.estimated_margin_rub > 0
        and p.url
    ][:limit]

    sent = 0
    endpoint = f"https://api.telegram.org/bot{token}/sendMessage"
    for product in candidates:
        text = f"{product.title}\n{product.url}"
        try:
            response = requests.post(
                endpoint,
                json={"chat_id": chat_id, "text": text, "disable_web_page_preview": True},
                timeout=20,
            )
            response.raise_for_status()
            if not response.json().get("ok"):
                raise RuntimeError("Telegram API вернул ok=false")
            sent += 1
        except Exception as exc:
            log.error("Не удалось отправить Telegram-сообщение: %s", exc)
    log.info("Telegram: отправлено сообщений: %s", sent)
    return sent
