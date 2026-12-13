"""Persist MPSTATS responses and track ingestion-run lifecycle."""
from datetime import date, datetime, timezone
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.db.models import IngestionRun, MetricSnapshot
from app.analytics.normalize import normalize_report


def start_ingestion_run(session: Session, *, source: str = "mpstats") -> IngestionRun:
    run = IngestionRun(source=source, status="running", records_received=0)
    session.add(run)
    session.flush()
    return run


def finish_ingestion_run(
    session: Session, run: IngestionRun, *, records_received: int = 0,
    error: Exception | None = None,
) -> IngestionRun:
    """Close a run; persist only a sanitized error class, never request details."""
    run.finished_at = datetime.now(timezone.utc)
    run.records_received = max(0, int(records_received))
    if error is None:
        run.status = "success"
        run.error_message = None
    else:
        run.status = "failed"
        run.error_message = f"Ingestion failed ({type(error).__name__})"
    session.flush()
    return run


def persist_report(
    session: Session, *, product_id: int, marketplace: str, report_name: str,
    payload, period_start: date | str | None = None, period_end: date | str | None = None,
) -> MetricSnapshot:
    start = period_start.isoformat() if isinstance(period_start, date) else period_start
    end = period_end.isoformat() if isinstance(period_end, date) else period_end
    normalized = normalize_report(payload)
    snapshot = session.scalar(select(MetricSnapshot).where(
        MetricSnapshot.product_id == product_id,
        MetricSnapshot.source == marketplace,
        MetricSnapshot.report_name == report_name,
        MetricSnapshot.period_start == start,
        MetricSnapshot.period_end == end,
    ))
    stored = {"normalized": normalized, "source": "mpstats", "marketplace": marketplace}
    if snapshot is None:
        snapshot = MetricSnapshot(product_id=product_id, source=marketplace,
                                  report_name=report_name, period_start=start,
                                  period_end=end, payload=stored)
        session.add(snapshot)
    else:
        snapshot.payload = stored
    session.flush()
    return snapshot
