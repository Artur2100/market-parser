from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from app.db.models import Base, TrackedProduct, MetricSnapshot, IngestionRun, Recommendation

def test_database_models_persist_catalog_and_snapshots():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    with Session() as session:
        product = TrackedProduct(product_key="nettle", name="Крапива", marketplace="wildberries",
                                 sku="1902946232", product_url="https://example.test/item", weight_g=50)
        session.add(product)
        session.flush()
        session.add(MetricSnapshot(product_id=product.id, source="mpstats", report_name="full",
                                   period_start="2026-12-01", period_end="2026-12-07",
                                   payload={"sales": 12, "revenue": 1200}))
        session.add(IngestionRun(source="mpstats", status="success", records_received=1))
        session.add(Recommendation(product_key="nettle", action="Проверить цену", rationale="Тест"))
        session.commit()
        assert session.scalar(select(TrackedProduct).where(TrackedProduct.sku == "1902946232")).name == "Крапива"
        assert session.scalar(select(MetricSnapshot)).payload["sales"] == 12
        assert session.scalar(select(IngestionRun)).records_received == 1
        assert session.scalar(select(Recommendation)).status == "proposed"
