from sqlalchemy import create_engine, select, func
from sqlalchemy.orm import sessionmaker
from app.db.models import Base, TrackedProduct
from app.db.catalog import load_catalog, sync_catalog

def test_real_catalog_has_ten_marketplace_listings():
    rows = load_catalog()
    assert len(rows) == 10
    assert {row["marketplace"] for row in rows} == {"wildberries", "ozon"}
    assert len({(row["marketplace"], row["sku"]) for row in rows}) == 10

def test_catalog_sync_is_idempotent():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    with Session() as session:
        assert sync_catalog(session) == 10
        session.commit()
        assert sync_catalog(session) == 10
        session.commit()
        assert session.scalar(select(func.count()).select_from(TrackedProduct)) == 10
