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


def test_telegram_status_and_unknown_commands():
    engine = _engine()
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
