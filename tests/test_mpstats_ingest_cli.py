from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.db.models import Base, IngestionRun, MetricSnapshot, TrackedProduct
from app.mpstats import ingest


def _prepared_db(tmp_path, monkeypatch):
    db_path = tmp_path / "ingest.db"
    url = f"sqlite:///{db_path}"
    engine = create_engine(url)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(TrackedProduct(
            product_key="triad", name="Тройчатка", marketplace="wildberries",
            sku="1899518734", product_url="https://example.test/wb",
        ))
        session.commit()
    engine.dispose()
    monkeypatch.setattr(ingest, "make_engine", lambda: create_engine(url))
    return url


def test_ingest_defaults_to_dry_run_without_constructing_api_client(tmp_path, monkeypatch):
    _prepared_db(tmp_path, monkeypatch)

    class ForbiddenClient:
        def __init__(self):
            raise AssertionError("dry-run must not initialize MPSTATS client")

    monkeypatch.setattr(ingest, "MPStatsClient", ForbiddenClient)
    result = ingest.run_ingestion(product_key="triad", marketplace="wildberries")

    assert result["status"] == "dry_run"
    assert result["sku"] == "1899518734"
    assert result["live_request"] is False


def test_execute_ingests_exactly_one_sku_and_persists_report(tmp_path, monkeypatch):
    url = _prepared_db(tmp_path, monkeypatch)
    calls = []

    class FakeClient:
        def __init__(self):
            pass

        def account_limits(self):
            return {"available_wb_external": 75, "use_wb_external": 0,
                    "available_ozon_external": 75, "use_ozon_external": 0}

        def sku_report(self, marketplace, sku, report, **kwargs):
            calls.append((marketplace, sku, report, kwargs))
            return [{"sales": 4, "revenue": 1200, "source_extra": "preserved"}]

    monkeypatch.setattr(ingest, "MPStatsClient", FakeClient)
    result = ingest.run_ingestion(
        product_key="triad", marketplace="wildberries", execute=True
    )

    assert result["status"] == "success"
    assert result["records_received"] == 1
    assert len(calls) == 1
    assert calls[0] == ("wildberries", "1899518734", "full", {})

    engine = create_engine(url)
    try:
        with Session(engine) as session:
            assert session.scalar(select(func.count()).select_from(MetricSnapshot)) == 1
            snapshot = session.scalar(select(MetricSnapshot))
            assert snapshot.period_start is None
            assert snapshot.period_end is None
            assert snapshot.payload["normalized"]["metrics"]["sales"] == 4
            assert snapshot.payload["normalized"]["raw_payload"][0]["source_extra"] == "preserved"
            run = session.scalar(select(IngestionRun))
            assert run.status == "success"
            assert run.records_received == 1
    finally:
        engine.dispose()


def test_ingest_rejects_untracked_product_without_api_call(tmp_path, monkeypatch):
    _prepared_db(tmp_path, monkeypatch)

    class ForbiddenClient:
        def __init__(self):
            raise AssertionError("must validate product before API client")

    monkeypatch.setattr(ingest, "MPStatsClient", ForbiddenClient)
    try:
        ingest.run_ingestion(product_key="unknown", marketplace="wildberries", execute=True)
    except ValueError as exc:
        assert "No tracked listing" in str(exc)
    else:
        raise AssertionError("unknown product must be rejected")


def test_api_failure_marks_ingestion_run_failed_without_saving_report(tmp_path, monkeypatch):
    from app.mpstats.client import MPStatsAPIError

    url = _prepared_db(tmp_path, monkeypatch)

    class FailingClient:
        def __init__(self):
            pass

        def account_limits(self):
            return {"available_wb_external": 75, "use_wb_external": 0}

        def sku_report(self, *args, **kwargs):
            raise MPStatsAPIError(403, "authentication or plan access denied")

    monkeypatch.setattr(ingest, "MPStatsClient", FailingClient)
    try:
        ingest.run_ingestion(
            product_key="triad", marketplace="wildberries", execute=True
        )
    except MPStatsAPIError:
        pass
    else:
        raise AssertionError("API error must propagate to the caller")

    engine = create_engine(url)
    try:
        with Session(engine) as session:
            assert session.scalar(select(func.count()).select_from(MetricSnapshot)) == 0
            run = session.scalar(select(IngestionRun))
            assert run.status == "failed"
            assert run.error_message == "Ingestion failed (MPStatsAPIError)"
    finally:
        engine.dispose()



def test_ingest_stops_before_report_when_marketplace_quota_is_empty(tmp_path, monkeypatch):
    url = _prepared_db(tmp_path, monkeypatch)
    calls = []

    class EmptyQuotaClient:
        def account_limits(self):
            return {"available_wb_external": 75, "use_wb_external": 75}
        def sku_report(self, *args, **kwargs):
            calls.append((args, kwargs))
            raise AssertionError("report call must not happen with empty quota")

    monkeypatch.setattr(ingest, "MPStatsClient", EmptyQuotaClient)
    try:
        ingest.run_ingestion(product_key="triad", marketplace="wildberries", execute=True)
    except RuntimeError as exc:
        assert "Insufficient wildberries external quota" in str(exc)
    else:
        raise AssertionError("empty quota must stop ingestion")
    assert calls == []
