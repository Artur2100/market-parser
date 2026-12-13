"""Normalize MPSTATS SKU/category payloads while retaining original evidence."""
from collections.abc import Mapping
from typing import Any

ALIASES = {
    "sales": ("sales", "sale", "orders", "orders_count", "quantity"),
    "revenue": ("revenue", "turnover", "sales_sum", "orders_sum"),
    "sales_prev": ("sales_prev", "previous_sales"),
    "revenue_prev": ("revenue_prev", "previous_revenue"),
    "sales_estimated": ("sales_estimated",),
    "revenue_estimated": ("revenue_estimated",),
    "price": ("final_price", "price", "avg_price"),
    "stock": ("balance", "stock", "stocks", "quantity_in_stock"),
    "stock_fbo": ("stock_fbo",),
    "stock_fbs": ("stock_fbs",),
    "rating": ("rating", "review_rating"),
    "reviews": ("comments", "reviews", "comments_count", "feedbacks"),
    "discount_percent": ("discount",),
    "commission_fbo_percent": ("commission_fbo",),
    "commission_fbs_percent": ("commission_fbs",),
    "purchase_cost": ("purchase_cost",),
    "purchase_cost_after_return": ("purchase_cost_after_return",),
    "sales_avg_per_day": ("sales_avg",),
    "revenue_avg_per_day": ("revenue_avg",),
    "sales_avg_with_stock": ("sales_avg_with_stock",),
    "revenue_avg_with_stock": ("revenue_avg_with_stock",),
    "days_in_stock": ("days_in_stock",),
    "lost_profit": ("lost_profit",),
    "lost_profit_percent": ("lost_profit_percent",),
    "sales_top_percent": ("sales_top_percent",),
    "spp_avg_percent": ("spp_avg",),
    "ad_post_count": ("ad_post_count",),
    "ad_direct": ("ad_direct",),
    "ad_external_seo": ("ad_external_seo",),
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
    """Flatten explicitly named nested fields from MPSTATS SKU full reports."""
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
    ads = record.get("adv_stats")
    ads = ads if isinstance(ads, Mapping) else {}

    for key in (
        "sales", "revenue", "sales_avg", "revenue_avg",
        "sales_prev", "revenue_prev", "sales_estimated", "revenue_estimated",
        "sales_avg_with_stock", "revenue_avg_with_stock", "days_in_stock",
        "lost_profit", "lost_profit_percent", "sales_top_percent", "spp_avg",
        "purchase", "purchase_after_return",
    ):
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
    if stock.get("fbo") is not None:
        row["stock_fbo"] = stock["fbo"]
    if stock.get("fbs") is not None:
        row["stock_fbs"] = stock["fbs"]
    for key in ("rating", "comments", "discount"):
        if record.get(key) is not None:
            row[key] = record[key]
    if commission.get("fbo") is not None:
        row["commission_fbo"] = commission["fbo"]
    if commission.get("fbs") is not None:
        row["commission_fbs"] = commission["fbs"]
    purchase_value = purchase.get("purchase")
    if purchase_value is None:
        purchase_value = period.get("purchase")
    if purchase_value is not None:
        row["purchase_cost"] = purchase_value
    purchase_after_return = purchase.get("purchase_after_return")
    if purchase_after_return is None:
        purchase_after_return = period.get("purchase_after_return")
    if purchase_after_return is not None:
        row["purchase_cost_after_return"] = purchase_after_return
    if ads.get("post_count") is not None:
        row["ad_post_count"] = ads["post_count"]
    if ads.get("has_direct") is not None:
        row["ad_direct"] = int(bool(ads["has_direct"]))
    if ads.get("has_external_seo") is not None:
        row["ad_external_seo"] = int(bool(ads["has_external_seo"]))
    return row


def normalize_report(payload: Any) -> dict:
    """Return records and conservative numeric metrics plus untouched source data."""
    records = _records(payload)
    normalized_records = [_sku_full_record(record) for record in records]
    metrics = {}
    additive = {"sales", "revenue", "reviews", "sales_prev", "revenue_prev"}
    for canonical, aliases in ALIASES.items():
        values = [_first(row, aliases) for row in normalized_records]
        values = [
            value for value in values
            if isinstance(value, (int, float)) and not isinstance(value, bool)
        ]
        if values:
            metrics[canonical] = (
                sum(values) if canonical in additive and len(values) > 1
                else values[-1]
            )
    return {
        "record_count": len(normalized_records),
        "metrics": metrics,
        "records": normalized_records,
        "raw_payload": payload,
    }
