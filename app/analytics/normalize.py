"""Conservative MPSTATS response normalization.

Unknown source fields are retained in raw_payload and never assigned invented meaning.
"""
from collections.abc import Mapping
from typing import Any

ALIASES = {
    "sales": ("sales", "sale", "orders", "orders_count", "quantity"),
    "revenue": ("revenue", "turnover", "sales_sum", "orders_sum"),
    "price": ("price", "final_price", "avg_price"),
    "stock": ("stock", "stocks", "balance", "quantity_in_stock"),
    "rating": ("rating", "review_rating"),
    "reviews": ("reviews", "comments_count", "feedbacks"),
}

def _first(mapping: Mapping, keys: tuple[str, ...]):
    for key in keys:
        value = mapping.get(key)
        if value is not None:
            return value
    return None

def _records(payload: Any) -> list[dict]:
    if isinstance(payload, list):
        return [dict(row) for row in payload if isinstance(row, Mapping)]
    if not isinstance(payload, Mapping):
        return []
    for key in ("data", "items", "result", "results", "rows"):
        value = payload.get(key)
        if isinstance(value, list):
            return [dict(row) for row in value if isinstance(row, Mapping)]
        if isinstance(value, Mapping):
            nested = _records(value)
            if nested:
                return nested
    return [dict(payload)]

def normalize_report(payload: Any) -> dict:
    """Return records plus conservative aggregate metrics and untouched source data."""
    records = _records(payload)
    metrics = {}
    for canonical, aliases in ALIASES.items():
        values = [_first(row, aliases) for row in records]
        values = [value for value in values if isinstance(value, (int, float)) and not isinstance(value, bool)]
        if values:
            metrics[canonical] = sum(values) if canonical in {"sales", "revenue", "reviews"} else values[-1]
    return {
        "record_count": len(records),
        "metrics": metrics,
        "records": records,
        "raw_payload": payload,
    }
