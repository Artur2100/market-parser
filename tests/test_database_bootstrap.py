from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.db.bootstrap import bootstrap_database
from app.db.models import TrackedProduct


def test_bootstrap_migrates_and_syncs_catalog_idempotently(tmp_path):
    db_path = tmp_path / "bootstrap.db"
    database_url = f"sqlite:///{db_path}"

    assert bootstrap_database(database_url=database_url) == 10
    assert bootstrap_database(database_url=database_url) == 10

    engine = create_engine(database_url)
    try:
        with Session(engine) as session:
            assert session.scalar(select(func.count()).select_from(TrackedProduct)) == 10
            products = session.scalars(select(TrackedProduct)).all()
            assert {p.name for p in products} == {
                "Крапива", "Тройчатка", "Кора осины молотая", "Пижма", "Чага берёзовая"
            }
    finally:
        engine.dispose()


def test_bootstrap_explicit_url_wins_over_database_url_environment(tmp_path, monkeypatch):
    target = tmp_path / "target.db"
    other = tmp_path / "other.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{other}")
    assert bootstrap_database(database_url=f"sqlite:///{target}") == 10
    assert target.exists()
    assert not other.exists()
