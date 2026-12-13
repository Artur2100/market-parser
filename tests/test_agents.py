from sqlalchemy import create_engine, select, func
from sqlalchemy.orm import Session

from app.db.models import Base, AgentReport, MarketDataset, MetricSnapshot, TrackedProduct
from app.agents.registry import AGENTS
from app.agents.engine import build_agent_report, run_agent, run_enabled_agents


def _session_with_snapshot():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session = Session(engine)
    product = TrackedProduct(
        product_key="triad", name="Тройчатка", marketplace="wildberries",
        sku="1899518734", product_url="https://example.test/triad",
    )
    session.add(product)
    session.flush()
    session.add(MetricSnapshot(
        product_id=product.id, source="wildberries", report_name="full",
        period_start="2026-11-01", period_end="2026-12-01",
        payload={"normalized": {"record_count": 1, "metrics": {
            "sales": 12, "revenue": 3500, "price": 490, "stock": 35,
            "rating": 4.8, "reviews": 21, "unmapped": 999,
        }}},
    ))
    session.flush()
    return engine, session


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


def test_specialists_only_analyze_fields_supported_by_snapshots():
    engine, session = _session_with_snapshot()
    with session:
        performance = build_agent_report(session, "product_performance", product_key="triad")
        assert performance["status"] == "evidence_available"
        assert performance["analysis"]["metrics_summary"]["sales"]["latest"] == 12
        assert "unmapped" not in performance["evidence"]["snapshots"][0]["metrics"]

        pricing = build_agent_report(session, "pricing", product_key="triad")
        assert pricing["analysis"]["metrics_summary"]["price_by_marketplace"]["wildberries"]["latest"] == 490

        inventory = build_agent_report(session, "inventory", product_key="triad")
        assert any("остаток" in item for item in inventory["analysis"]["observations"])

        reviews = build_agent_report(session, "reviews", product_key="triad")
        assert any("Тексты отзывов не загружены" in item for item in reviews["analysis"]["observations"])

        seo = build_agent_report(session, "seo_keywords", product_key="triad")
        assert seo["status"] == "insufficient_data"
        assert seo["recommendations"] == []


def test_chief_analyst_summarizes_specialist_reports_after_orchestration():
    engine, session = _session_with_snapshot()
    with session:
        reports = run_enabled_agents(session, product_key="triad")
        chief = reports[-1]
        assert chief.agent_id == "chief_analyst"
        assert chief.evidence["status"] == "evidence_available"
        assert chief.evidence["analysis"]["metrics_summary"]["specialist_report_count"] == 11
        assert "Собрано отчётов специалистов: 11." in chief.body


def test_agents_store_analysis_and_run_all_enabled_roles():
    engine, session = _session_with_snapshot()
    with session:
        reports = run_enabled_agents(session, product_key="triad")
        session.commit()
        assert len(reports) == 12
        assert session.scalar(select(func.count()).select_from(AgentReport)) == 12
        saved = session.scalar(select(AgentReport).where(AgentReport.agent_id == "pricing"))
        assert saved.evidence["analysis"]["status"] == "evidence_available"


def test_market_specialists_use_saved_competitor_and_discovery_datasets():
    engine, session = _session_with_snapshot()
    with session:
        session.add(MarketDataset(
            marketplace="wildberries", dataset_type="competitors",
            category_ref="1508",
            payload={"summary": {"products_analyzed": 100, "competitor_count": 24, "market_revenue": 500000}},
        ))
        session.add(MarketDataset(
            marketplace="wildberries", dataset_type="product_discovery",
            category_ref="1508",
            payload={"opportunities": [
                {"sku": "9001", "name": "Новый товар", "sales": 50,
                 "revenue": 25000, "opportunity_score": 88, "margin_status": "not_calculated"}
            ]},
        ))
        session.flush()
        competitors = build_agent_report(session, "competitor_intelligence")
        assert competitors["status"] == "evidence_available"
        assert any("конкурентов 24" in item for item in competitors["analysis"]["observations"])
        discovery = build_agent_report(session, "product_discovery")
        assert discovery["status"] == "evidence_available"
        assert discovery["analysis"]["metrics_summary"]["wildberries"]["candidate_count"] == 1



def test_market_research_seo_promotion_and_pricing_agents_use_category_evidence():
    engine, session = _session_with_snapshot()
    with session:
        session.add(MarketDataset(
            marketplace="wildberries", dataset_type="competitors",
            category_ref="1508",
            payload={
                "summary": {"products_analyzed": 2, "competitor_count": 2, "market_revenue": 15000, "market_sales": 30},
                "rows": [
                    {"name": "Трава горная", "sales": 20, "revenue": 10000, "final_price": 500,
                     "search_words_count": 30, "search_visibility": 70, "search_position_avg": 15,
                     "search_organic_position_avg": 12, "search_words_in_ad": 10, "search_ad_position_avg": 8,
                     "ext_advertising": 1},
                    {"name": "Кора осины", "sales": 10, "revenue": 5000, "final_price": 1000,
                     "search_words_count": 20, "search_visibility": 40, "search_position_avg": 30,
                     "search_organic_position_avg": 25, "search_words_in_ad": 0, "search_ad_position_avg": 0,
                     "ext_advertising": 0},
                ],
            },
        ))
        session.flush()
        research = build_agent_report(session, "market_research")
        assert research["status"] == "evidence_available"
        assert research["analysis"]["metrics_summary"]["wildberries"]["average_price"] == 750
        seo = build_agent_report(session, "seo_keywords")
        assert seo["analysis"]["metrics_summary"]["wildberries"]["search_words_count"]["average"] == 25
        promotion = build_agent_report(session, "promotion")
        assert promotion["analysis"]["metrics_summary"]["wildberries"]["cards_with_external_ad_signal"] == 1
        assert "ROAS" in " ".join(promotion["analysis"]["observations"])
        pricing = build_agent_report(session, "pricing")
        assert pricing["analysis"]["metrics_summary"]["wildberries"]["competitor_median_price"] == 750


def test_chief_analyst_recognizes_market_dataset_evidence():
    engine, session = _session_with_snapshot()
    with session:
        session.add(MarketDataset(
            marketplace="wildberries", dataset_type="competitors",
            category_ref="1508",
            payload={"summary": {"products_analyzed": 100, "competitor_count": 20, "market_revenue": 50000}, "rows": []},
        ))
        session.flush()
        run_agent(session, "competitor_intelligence")
        chief = build_agent_report(session, "chief_analyst")
        assert chief["status"] == "evidence_available"
        assert chief["analysis"]["metrics_summary"]["market_dataset_count"] == 1
        assert any("рыночных наборов: 1" in item for item in chief["analysis"]["observations"])


def test_product_performance_compares_only_api_reported_previous_period():
    engine, session = _session_with_snapshot()
    with session:
        product = session.scalar(select(TrackedProduct).where(TrackedProduct.product_key == "triad"))
        snapshot = session.scalar(select(MetricSnapshot))
        snapshot.payload = {"normalized": {"metrics": {
            "sales": 186, "sales_prev": 23, "revenue": 100992, "revenue_prev": 14267,
        }}}
        session.flush()
        report = build_agent_report(session, "product_performance", product_key="triad")
        assert any("Продажи: +708.7%" in item for item in report["analysis"]["observations"])
        assert any("Выручка: +607.9%" in item for item in report["analysis"]["observations"])


def test_inventory_agent_estimates_stock_coverage_from_report_daily_sales():
    engine, session = _session_with_snapshot()
    with session:
        product = session.scalar(select(TrackedProduct).where(TrackedProduct.product_key == "triad"))
        snapshot = session.scalar(select(MetricSnapshot))
        snapshot.payload = {"normalized": {"metrics": {
            "sales": 186, "stock": 89, "sales_avg_per_day": 6,
        }}}
        session.flush()
        report = build_agent_report(session, "inventory", product_key="triad")
        assert any("14.8 дней" in item for item in report["analysis"]["observations"])
