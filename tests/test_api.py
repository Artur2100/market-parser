import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api import app, get_session


@pytest.fixture(autouse=True)
def clear_overrides():
    app.dependency_overrides.clear()
    yield
    app.dependency_overrides.clear()


def _client_with_database():
    from app.db.models import Base, AgentReport, MarketDataset, MetricSnapshot, TrackedProduct

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)

    def override_session():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_session] = override_session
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
            payload={"normalized": {"metrics": {"sales": 10}}},
        ))
        session.add(AgentReport(
            agent_id="product_performance", title="Тройчатка",
            body="Продажи: 10.", evidence={"status": "evidence_available"},
        ))
        session.add(MarketDataset(
            marketplace="wildberries", dataset_type="competitors",
            category_ref="1508", payload={"summary": {"competitor_count": 3}},
        ))
        session.add(MarketDataset(
            marketplace="wildberries", dataset_type="product_discovery",
            category_ref="1508", payload={"opportunities": [{"sku": "999"}]},
        ))
        session.commit()
    return TestClient(app), engine


def test_health_is_public_but_api_requires_token(monkeypatch):
    monkeypatch.setenv("API_ACCESS_TOKEN", "test-secret")
    client = TestClient(app)
    assert client.get("/health").json()["status"] == "ok"
    assert client.get("/api/v1/agents").status_code == 401
    assert client.get("/api/v1/agents", headers={"Authorization": "Bearer wrong"}).status_code == 401
    response = client.get("/api/v1/agents", headers={"Authorization": "Bearer test-secret"})
    assert response.status_code == 200
    assert len(response.json()) == 12


def test_api_fails_closed_when_token_is_not_configured(monkeypatch):
    monkeypatch.delenv("API_ACCESS_TOKEN", raising=False)
    client = TestClient(app)
    assert client.get("/health").status_code == 200
    response = client.get("/api/v1/agents")
    assert response.status_code == 503
    assert response.json()["detail"] == "API access token is not configured"


def test_read_only_api_returns_products_status_and_saved_reports(monkeypatch):
    monkeypatch.setenv("API_ACCESS_TOKEN", "test-secret")
    client, engine = _client_with_database()
    headers = {"Authorization": "Bearer test-secret"}

    status = client.get("/api/v1/status", headers=headers).json()
    assert status["snapshots"] == 1
    assert status["market_datasets"] == 2
    assert status["last_market_scan_at"] is not None
    metrics = client.get("/api/v1/metrics?product_key=triad", headers=headers).json()
    assert len(metrics) == 1 and metrics[0]["metrics"]["sales"] == 10
    products = client.get("/api/v1/products", headers=headers).json()
    assert len(products) == 1 and products[0]["sku"] == "1899518734"
    reports = client.get("/api/v1/reports?agent_id=product_performance", headers=headers).json()
    assert len(reports) == 1 and reports[0]["evidence"]["status"] == "evidence_available"
    competitors = client.get("/api/v1/competitors", headers=headers).json()
    assert len(competitors) == 1 and competitors[0]["data"]["summary"]["competitor_count"] == 3
    opportunities = client.get("/api/v1/opportunities", headers=headers).json()
    assert opportunities[0]["data"]["opportunities"][0]["sku"] == "999"
    assert client.get("/api/v1/reports?limit=101", headers=headers).status_code == 422
    engine.dispose()


def test_dashboard_shell_is_public_but_contains_no_market_data():
    client = TestClient(app)
    response = client.get("/dashboard")
    assert response.status_code == 200
    assert "АЛТАЙСКИЙ" in response.text
    assert "API access token" in response.text
    assert "/api/v1/" in response.text
