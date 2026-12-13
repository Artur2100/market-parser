from sqlalchemy import create_engine, select, func
from sqlalchemy.orm import sessionmaker
from app.db.models import Base, TrackedProduct, MetricSnapshot
from app.analytics.normalize import normalize_report
from app.analytics.ingestion import persist_report

def test_normalizer_preserves_unknown_fields_and_extracts_known_metrics():
    result = normalize_report({"data": [
        {"sales": 2, "revenue": 100, "mystery_metric": "keep"},
        {"sales": 3, "revenue": 150, "mystery_metric": "also keep"},
    ]})
    assert result["record_count"] == 2
    assert result["metrics"]["sales"] == 5
    assert result["metrics"]["revenue"] == 250
    assert result["records"][0]["mystery_metric"] == "keep"
    assert result["raw_payload"]["data"][1]["mystery_metric"] == "also keep"

def test_persist_report_updates_same_period_instead_of_duplicate():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    with Session() as session:
        product = TrackedProduct(product_key="nettle", name="Крапива",
            marketplace="wildberries", sku="1902946232", product_url="https://example.test")
        session.add(product)
        session.flush()
        first = persist_report(session, product_id=product.id, marketplace="wildberries",
            report_name="full", payload=[{"sales": 1}], period_start="2026-12-01", period_end="2026-12-07")
        first_id = first.id
        persist_report(session, product_id=product.id, marketplace="wildberries",
            report_name="full", payload=[{"sales": 2}], period_start="2026-12-01", period_end="2026-12-07")
        session.commit()
        assert session.scalar(select(func.count()).select_from(MetricSnapshot)) == 1
        stored = session.scalar(select(MetricSnapshot))
        assert stored.id == first_id
        assert stored.payload["normalized"]["metrics"]["sales"] == 2
