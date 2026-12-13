from sqlalchemy import create_engine, select, func
from sqlalchemy.orm import Session

from app.db.models import Base, AgentReport, MetricSnapshot, TrackedProduct
from app.agents.registry import AGENTS
from app.agents.engine import build_agent_report, run_enabled_agents


def test_registry_contains_exactly_twelve_unique_agents():
    assert len(AGENTS) == 12
    assert len(set(AGENTS)) == 12
    assert all(agent["name"] and agent["role"] for agent in AGENTS.values())


def test_agent_reports_insufficient_data_without_inventing_metrics():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        report = build_agent_report(session, "market_research")
        assert report["status"] == "insufficient_data"
        assert report["evidence"]["snapshots"] == []
        assert report["recommendations"] == []


def test_agents_store_snapshot_evidence_and_run_all_enabled_roles():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        product = TrackedProduct(
            product_key="triad", name="Тройчатка", marketplace="wildberries",
            sku="1899518734", product_url="https://example.test/triad",
        )
        session.add(product)
        session.flush()
        session.add(MetricSnapshot(
            product_id=product.id, source="wildberries", report_name="full",
            period_start="2026-11-01", period_end="2026-12-01",
            payload={"normalized": {"metrics": {"sales": 12, "revenue": 3500, "unmapped": 999}}},
        ))
        session.flush()
        report = build_agent_report(session, "product_performance", product_key="triad")
        assert report["status"] == "evidence_available"
        metrics = report["evidence"]["snapshots"][0]["metrics"]
        assert metrics == {"sales": 12, "revenue": 3500}
        assert "unmapped" not in metrics

        reports = run_enabled_agents(session, product_key="triad")
        session.commit()
        assert len(reports) == 12
        assert session.scalar(select(func.count()).select_from(AgentReport)) == 12
