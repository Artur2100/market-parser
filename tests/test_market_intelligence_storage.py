from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.db.models import Base, MarketDataset
from app.intelligence.storage import latest_market_datasets, save_market_dataset


def test_market_dataset_persists_and_filters():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    try:
        with Session(engine) as session:
            save_market_dataset(
                session, marketplace="wildberries", dataset_type="competitors",
                category_ref="1508", payload={"products": [{"id": 2}]},
            )
            save_market_dataset(
                session, marketplace="ozon", dataset_type="product_discovery",
                category_ref="33244", payload={"products": [{"id": 3}]},
            )
            session.commit()
            rows = latest_market_datasets(session, marketplace="wildberries")
            assert len(rows) == 1
            assert rows[0].category_ref == "1508"
            assert rows[0].payload["products"][0]["id"] == 2
            assert session.scalar(select(MarketDataset).where(
                MarketDataset.dataset_type == "product_discovery"
            )).marketplace == "ozon"
    finally:
        engine.dispose()


def test_market_dataset_rejects_unknown_market_and_type():
    import pytest
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    try:
        with Session(engine) as session:
            with pytest.raises(ValueError):
                save_market_dataset(session, marketplace="unknown", dataset_type="category",
                                    category_ref="x", payload={})
            with pytest.raises(ValueError):
                save_market_dataset(session, marketplace="ozon", dataset_type="bad",
                                    category_ref="x", payload={})
    finally:
        engine.dispose()
