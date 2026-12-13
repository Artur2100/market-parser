"""Normalize MPSTATS SKU and category responses without inventing fields.

MPSTATS SKU full responses are a single product object. Sales/revenue live
under period_stats; price and stock can be nested or top-level. The raw
payload is always retained for auditability.
"""
from collections.abc import Mapping
from typing import Any

ALIASES = {
    "sales": ("sales", "sale", "orders", "orders_count", "quantity"),
    "revenue": ("revenue", "turnover", "sales_sum", "orders_sum"),
    "price": ("final_price", "price", "avg_price"),
    "stock": ("balance", "stock", "stocks", "quantity_in_stock"),
    "rating": ("rating", "review_rating"),
    "reviews": ("comments", "reviews", "comments_count", "feedbacks"),
    "discount_percent": ("discount",),
    "commission_fbo_percent": ("commission_fbo",),
    "commission_fbs_percent": ("commission_fbs",),
    "purchase_cost": ("purchase_cost",),
    "sales_avg_per_day": ("sales_avg",),
    "revenue_avg_per_day": ("revenue_avg",),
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

def _sku_full_record(record: Mapping) -> dict:
    """Flatten only explicitly named MPSTATS nested values into metric aliases."""
    row = dict(record)
    period = record.get("period_stats")
    period = period if isinstance(period, Mapping) else {}
    price = record.get("price")
    price = price if isinstance(price, Mapping) else {}
    stock = record.get("stock")
    stock = stock if isinstance(stock, Mapping) else {}
    subject = record.get("subject")
    subject = subject if isinstance(subject, Mapping) else {}
    commission = subject.get("commission")
    commission = commission if isinstance(commission, Mapping) else {}
    purchase = subject.get("purchase")
    purchase = purchase if isinstance(purchase, Mapping) else {}

    for key in ("sales", "revenue", "sales_avg", "revenue_avg"):
        if period.get(key) is not None:
            row[key] = period[key]
    if price.get("final_price") is not None:
        row["final_price"] = price["final_price"]
    elif record.get("final_price") is not None:
        row["final_price"] = record["final_price"]
    if record.get("balance") is not None:
        row["balance"] = record["balance"]
    elif stock.get("balance") is not None:
        row["balance"] = stock["balance"]
    for key in ("rating", "comments", "discount"):
        if record.get(key) is not None:
            row[key] = record[key]
    if commission.get("fbo") is not None:
        row["commission_fbo"] = commission["fbo"]
    if commission.get("fbs") is not None:
        row["commission_fbs"] = commission["fbs"]
    if purchase.get("purchase") is not None:
        row["purchase_cost"] = purchase["purchase"]
    return row

def normalize_report(payload: Any) -> dict:
    """Return records plus conservative aggregate metrics and untouched source data."""
    records = _records(payload)
    normalized_records = [_sku_full_record(record) for record in records]
    metrics = {}
    for canonical, aliases in ALIASES.items():
        values = [_first(row, aliases) for row in normalized_records]
        values = [value for value in values if isinstance(value, (int, float)) and not isinstance(value, bool)]
        if values:
            metrics[canonical] = (
                sum(values) if canonical in {"sales", "revenue", "reviews"} and len(values) > 1
                else values[-1]
            )
    return {
        "record_count": len(normalized_records),
        "metrics": metrics,
        "records": normalized_records,
        "raw_payload": payload,
    }
