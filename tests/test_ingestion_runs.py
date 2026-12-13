from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.db.models import Base, IngestionRun
from app.analytics.ingestion import start_ingestion_run, finish_ingestion_run


def test_ingestion_run_success_records_completion():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        run = start_ingestion_run(session)
        assert run.status == "running"
        finish_ingestion_run(session, run, records_received=7)
        session.commit()
        stored = session.scalar(select(IngestionRun))
        assert stored.status == "success"
        assert stored.records_received == 7
        assert stored.finished_at is not None
        assert stored.error_message is None


def test_ingestion_run_failure_sanitizes_error_details():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        run = start_ingestion_run(session)
        finish_ingestion_run(
            session, run, error=RuntimeError("secret token must not be stored")
        )
        session.commit()
        stored = session.scalar(select(IngestionRun))
        assert stored.status == "failed"
        assert stored.finished_at is not None
        assert stored.error_message == "Ingestion failed (RuntimeError)"
        assert "secret token" not in stored.error_message
