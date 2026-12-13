"""Persistence helpers for bounded MPSTATS market/category scans."""
from datetime import datetime, timezone
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import MarketDataset


def save_market_dataset(
    session: Session, *, marketplace: str, dataset_type: str,
    category_ref: str, payload: dict,
) -> MarketDataset:
    if marketplace not in {"wildberries", "ozon"}:
        raise ValueError("marketplace must be wildberries or ozon")
    if dataset_type not in {"competitors", "product_discovery", "category"}:
        raise ValueError("unsupported market dataset type")
    if not category_ref.strip():
        raise ValueError("category_ref is required")
    record = MarketDataset(
        marketplace=marketplace,
        dataset_type=dataset_type,
        category_ref=category_ref,
        fetched_at=datetime.now(timezone.utc),
        payload=payload,
    )
    session.add(record)
    session.flush()
    return record


def latest_market_datasets(
    session: Session, *, marketplace: str | None = None,
    dataset_type: str | None = None, limit: int = 20,
) -> list[MarketDataset]:
    if not 1 <= limit <= 100:
        raise ValueError("limit must be between 1 and 100")
    query = select(MarketDataset).order_by(
        MarketDataset.fetched_at.desc(), MarketDataset.id.desc()
    )
    if marketplace:
        query = query.where(MarketDataset.marketplace == marketplace)
    if dataset_type:
        query = query.where(MarketDataset.dataset_type == dataset_type)
    return list(session.scalars(query.limit(limit)).all())
