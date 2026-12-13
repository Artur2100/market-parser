"""Persist MPSTATS responses as immutable, source-attributed snapshots."""
from datetime import date
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.db.models import MetricSnapshot
from app.analytics.normalize import normalize_report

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
