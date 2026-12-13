"""Owner-only Telegram notifications and read-only command interface."""
import logging
import os
import time
from typing import Any

import requests

from app.models import Product

log = logging.getLogger("market-parser")

COMMANDS = {
    "/start": "MPSTATS AI Intelligence — личная панель. Отправь /help для списка команд.",
    "/help": (
        "Команды: /status — состояние базы; /products — отслеживаемые SKU; "
        "/agents — роли; /reports — последние отчёты; /competitors — конкуренты; "
        "/opportunities — Product Hunter; /run_agents — сформировать отчёты агентов; "
        "/scan_wb и /scan_ozon — ручной скан одной категории; "
        "/ingest_wb <product_key> и /ingest_ozon <product_key> — загрузка одного SKU-отчёта с проверкой квоты."
    ),
}


def send_product_alerts(products: list[Product], min_score: float = 25, limit: int = 10) -> int:
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        log.info("Telegram не настроен: проверьте TELEGRAM_BOT_TOKEN и TELEGRAM_CHAT_ID.")
        return 0
    candidates = [p for p in products if p.score >= min_score and p.url][:limit]
    sent = 0
    endpoint = f"https://api.telegram.org/bot{token}/sendMessage"
    for product in candidates:
        try:
            response = requests.post(
                endpoint,
                json={"chat_id": chat_id, "text": f"{product.title}\n{product.url}",
                      "disable_web_page_preview": True},
                timeout=20,
            )
            response.raise_for_status()
            if not response.json().get("ok"):
                raise RuntimeError("Telegram API вернул ok=false")
            sent += 1
        except Exception:
            log.error("Не удалось отправить Telegram-сообщение; детали скрыты")
    log.info("Telegram: отправлено сообщений: %s", sent)
    return sent


def authorized_chat(chat_id: int | str, owner_chat_id: int | str) -> bool:
    return str(chat_id).strip() == str(owner_chat_id).strip() and bool(str(owner_chat_id).strip())


def _command_text(command: str, session) -> str:
    from sqlalchemy import func, select
    from app.agents.registry import AGENTS
    from app.db.models import AgentReport, MarketDataset, MetricSnapshot, TrackedProduct

    if command in COMMANDS:
        return COMMANDS[command]
    if command == "/status":
        values = [
            ("Карточек", TrackedProduct), ("Снимков", MetricSnapshot),
            ("Отчётов агентов", AgentReport), ("Рыночных наборов", MarketDataset),
        ]
        lines = ["MPSTATS AI Intelligence"]
        for label, model in values:
            count = session.scalar(select(func.count()).select_from(model)) or 0
            lines.append(f"{label}: {count}")
        return "\n".join(lines)
    if command == "/products":
        rows = session.scalars(select(TrackedProduct).order_by(
            TrackedProduct.name, TrackedProduct.marketplace
        )).all()
        return "Отслеживаемые SKU:\n" + "\n".join(
            f"• {row.name} — {row.marketplace.upper()}: {row.sku}" for row in rows
        ) if rows else "Каталог пока пуст."
    if command == "/agents":
        return "Агенты (12):\n" + "\n".join(f"• {agent['name']}" for agent in AGENTS.values())
    if command == "/reports":
        rows = session.scalars(select(AgentReport).order_by(
            AgentReport.created_at.desc(), AgentReport.id.desc()
        ).limit(5)).all()
        return "Последние отчёты:\n" + "\n".join(
            f"• {row.title}\n{row.body[:300]}" for row in rows
        ) if rows else "Сохранённых отчётов пока нет."
    if command in {"/competitors", "/opportunities"}:
        kind = "competitors" if command == "/competitors" else "product_discovery"
        rows = session.scalars(select(MarketDataset).where(
            MarketDataset.dataset_type == kind
        ).order_by(MarketDataset.fetched_at.desc(), MarketDataset.id.desc()).limit(4)).all()
        if not rows:
            return "Сохранённых рыночных сканов пока нет."
        lines = ["Конкуренты:" if kind == "competitors" else "Product Hunter:"]
        for row in rows:
            payload = row.payload or {}
            if kind == "competitors":
                summary = payload.get("summary", {})
                lines.append(
                    f"• {row.marketplace.upper()}: карточек {summary.get('products_analyzed', 0)}, "
                    f"продавцов {summary.get('competitor_count', 0)}"
                )
            else:
                items = payload.get("opportunities", [])
                lines.append(f"• {row.marketplace.upper()}: кандидатов {len(items)}")
                for item in items[:3]:
                    lines.append(f"  — {item.get('name', 'Без названия')}: {item.get('opportunity_score', 'н/д')}/100")
        return "\n".join(lines)
    return "Неизвестная команда. Отправь /help."


def handle_command(update: dict[str, Any], owner_chat_id: int | str, *, engine_factory=None) -> tuple[int, str] | None:
    message = update.get("message") or update.get("edited_message")
    if not isinstance(message, dict):
        return None
    chat_id = (message.get("chat") or {}).get("id")
    if not authorized_chat(chat_id, owner_chat_id):
        return None
    parts = str(message.get("text") or "").strip().split()
    if not parts:
        return None
    command = parts[0].split("@", 1)[0].lower()
    if engine_factory is None:
        from app.db.database import make_engine
        engine_factory = make_engine
    from sqlalchemy.orm import Session
    if command in {"/ingest_wb", "/ingest_ozon"}:
        if len(parts) < 2:
            return int(chat_id), "Укажи product_key. Список: nettle, triad, aspen_bark, tansy, birch_chaga."
        from app.mpstats.ingest import run_ingestion
        marketplace = "wildberries" if command == "/ingest_wb" else "ozon"
        try:
            result = run_ingestion(
                product_key=parts[1].strip().lower(),
                marketplace=marketplace,
                execute=True,
            )
            return int(chat_id), (
                f"Отчёт {marketplace.upper()} сохранён: {result['product_name']}. "
                f"Метрики: {', '.join(sorted(result['metrics']))}."
            )
        except Exception as exc:
            log.error("SKU ingestion завершился ошибкой типа %s", type(exc).__name__)
            return int(chat_id), "Отчёт не загружен. Проверь SKU, доступ тарифа и остаток квоты в журнале сервиса."
    if command == "/run_agents":
        from app.agents.engine import run_enabled_agents
        engine = engine_factory()
        try:
            from sqlalchemy.orm import Session
            with Session(engine) as session:
                reports = run_enabled_agents(session)
                session.commit()
                ready = sum(1 for report in reports if (report.evidence or {}).get("analysis", {}).get("status") == "evidence_available")
                return int(chat_id), f"Агенты завершили работу: {len(reports)} отчётов; с доступными данными: {ready}."
        except Exception as exc:
            log.error("Запуск агентов завершился ошибкой типа %s", type(exc).__name__)
            return int(chat_id), "Не удалось сформировать отчёты агентов. Проверь журнал сервиса."
        finally:
            engine.dispose()
    if command in {"/scan_wb", "/scan_ozon"}:
        from app.intelligence.scan import run_category_scan
        marketplace = "wildberries" if command == "/scan_wb" else "ozon"
        try:
            result = run_category_scan(marketplace=marketplace, execute=True, limit=100)
            return int(chat_id), (
                f"Скан {marketplace.upper()} завершён. Карточек: {result['rows_received']}; "
                f"конкурентов: {result['competitor_count']}; "
                f"товарных кандидатов: {result['opportunity_count']}."
            )
        except Exception as exc:
            # Do not expose server responses, tokens, or request details to chat.
            log.error("Ручной скан %s завершился ошибкой типа %s", marketplace, type(exc).__name__)
            return int(chat_id), f"Скан {marketplace.upper()} не выполнен. Проверь квоту и журнал сервиса."
    engine = engine_factory()
    try:
        with Session(engine) as session:
            return int(chat_id), _command_text(command, session)
    finally:
        engine.dispose()


def run_command_bot(token: str | None = None, owner_chat_id: str | None = None) -> None:
    token = token or os.getenv("TELEGRAM_BOT_TOKEN")
    owner_chat_id = owner_chat_id or os.getenv("TELEGRAM_CHAT_ID")
    if not token or not owner_chat_id:
        raise RuntimeError("TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID are required")
    base = f"https://api.telegram.org/bot{token}"
    offset = None
    while True:
        try:
            response = requests.get(
                f"{base}/getUpdates", params={"timeout": 25, "offset": offset}, timeout=35
            )
            response.raise_for_status()
            for update in response.json().get("result", []):
                offset = update["update_id"] + 1
                try:
                    reply = handle_command(update, owner_chat_id)
                    if reply:
                        chat_id, text = reply
                        sent = requests.post(
                            f"{base}/sendMessage",
                            json={"chat_id": chat_id, "text": text[:3900]},
                            timeout=15,
                        )
                        sent.raise_for_status()
                except Exception:
                    log.error("Ошибка обработки Telegram-команды; детали скрыты")
        except requests.RequestException:
            log.error("Ошибка связи с Telegram; повтор через 5 секунд")
            time.sleep(5)


def main() -> None:
    run_command_bot()


if __name__ == "__main__":
    main()
