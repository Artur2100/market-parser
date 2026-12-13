from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.models import Base, TrackedProduct
from app.telegram import authorized_chat, handle_command


def _engine():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(TrackedProduct(
            product_key="triad", name="Тройчатка", marketplace="wildberries",
            sku="1899518734", product_url="https://example.test",
        ))
        session.commit()
    return engine


def test_telegram_authorizes_only_exact_owner_chat():
    assert authorized_chat(12345, "12345")
    assert not authorized_chat(12346, "12345")
    assert not authorized_chat(12345, "")


def test_telegram_ignores_unauthorized_chat_without_opening_database():
    def forbidden_engine():
        raise AssertionError("unauthorized chat must not access the database")
    update = {"message": {"chat": {"id": 999}, "text": "/status"}}
    assert handle_command(update, "123", engine_factory=forbidden_engine) is None


def test_telegram_products_command_is_read_only():
    engine = _engine()
    try:
        update = {"message": {"chat": {"id": 123}, "text": "/products"}}
        result = handle_command(update, "123", engine_factory=lambda: engine)
        assert result[0] == 123
        assert "Тройчатка" in result[1]
        assert "1899518734" in result[1]
    finally:
        engine.dispose()


def test_telegram_status_and_unknown_commands(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'telegram-status.db'}")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(TrackedProduct(
            product_key="triad", name="Тройчатка", marketplace="wildberries",
            sku="1899518734", product_url="https://example.test",
        ))
        session.commit()
    try:
        status = handle_command(
            {"message": {"chat": {"id": 123}, "text": "/status"}},
            "123", engine_factory=lambda: engine,
        )
        assert "Карточек: 1" in status[1]
        unknown = handle_command(
            {"message": {"chat": {"id": 123}, "text": "/whatever"}},
            "123", engine_factory=lambda: engine,
        )
        assert "/help" in unknown[1]
    finally:
        engine.dispose()


def test_telegram_scan_commands_require_owner_and_trigger_one_bounded_scan(monkeypatch):
    from app.intelligence import scan
    calls = []
    def fake_scan(**kwargs):
        calls.append(kwargs)
        return {"rows_received": 100, "competitor_count": 12, "opportunity_count": 40}
    monkeypatch.setattr(scan, "run_category_scan", fake_scan)
    update = {"message": {"chat": {"id": 123}, "text": "/scan_wb"}}
    result = handle_command(update, "123")
    assert result[0] == 123
    assert "Карточек: 100" in result[1]
    assert calls == [{"marketplace": "wildberries", "execute": True, "limit": 100}]


def test_telegram_ozon_scan_command_uses_ozon_marketplace(monkeypatch):
    from app.intelligence import scan
    calls = []
    monkeypatch.setattr(scan, "run_category_scan", lambda **kwargs: calls.append(kwargs) or {
        "rows_received": 100, "competitor_count": 20, "opportunity_count": 30
    })
    update = {"message": {"chat": {"id": 123}, "text": "/scan_ozon"}}
    handle_command(update, "123")
    assert calls == [{"marketplace": "ozon", "execute": True, "limit": 100}]


def test_telegram_run_agents_command_generates_reports_for_owner(tmp_path):
    from app.db.models import AgentReport
    engine = create_engine(f"sqlite:///{tmp_path / 'telegram-agents.db'}")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(TrackedProduct(
            product_key="triad", name="Тройчатка", marketplace="wildberries",
            sku="1899518734", product_url="https://example.test",
        ))
        session.commit()
    try:
        update = {"message": {"chat": {"id": 123}, "text": "/run_agents"}}
        result = handle_command(update, "123", engine_factory=lambda: engine)
        assert "12 отчётов" in result[1]
        with Session(engine) as session:
            assert session.query(AgentReport).count() == 12
    finally:
        engine.dispose()


def test_telegram_ingestion_command_requests_exactly_one_sku(monkeypatch):
    from app.mpstats import ingest
    calls = []
    def fake_ingestion(**kwargs):
        calls.append(kwargs)
        return {"product_name": "Тройчатка", "metrics": {"sales": 10, "revenue": 5000}}
    monkeypatch.setattr(ingest, "run_ingestion", fake_ingestion)
    update = {"message": {"chat": {"id": 123}, "text": "/ingest_ozon triad"}}
    result = handle_command(update, "123")
    assert "Отчёт OZON сохранён" in result[1]
    assert calls == [{"product_key": "triad", "marketplace": "ozon", "execute": True}]


def test_telegram_ingestion_command_requires_product_key():
    update = {"message": {"chat": {"id": 123}, "text": "/ingest_wb"}}
    result = handle_command(update, "123")
    assert "Укажи product_key" in result[1]
