"""Explicit, quota-conscious category scan for competitor analysis and Product Hunter.

A live run requires --execute and makes exactly one bounded category-products call
for one marketplace. The default is a dry-run.
"""
import argparse
import csv
import json
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path

import yaml
from sqlalchemy.orm import Session

from app.db.database import make_engine
from app.intelligence.market import discover_product_opportunities, summarize_competitors
from app.intelligence.storage import save_market_dataset
from app.mpstats.client import MPStatsClient


def _rows(payload):
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]
    if isinstance(payload, dict):
        for key in ("data", "items", "result", "results", "rows"):
            value = payload.get(key)
            if isinstance(value, list):
                return [row for row in value if isinstance(row, dict)]
    return []


def _tracked_skus(path="config/tracked_products.yaml"):
    catalog = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    skus = set()
    for product in catalog.get("products", []):
        for market in ("wildberries", "ozon"):
            sku = product.get(f"{market}_sku")
            if sku:
                skus.add(str(sku))
    return skus


def _costs(path="config/product_sourcing_costs.csv"):
    result = {}
    file = Path(path)
    if not file.exists():
        return result
    with file.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            sku_key = row.get("sku")
            if not sku_key:
                continue
            values = {}
            for key in (
                "unit_cost_rub", "commission_percent", "tax_percent",
                "logistics_rub", "packaging_rub", "other_costs_rub", "advertising_rub",
            ):
                raw = row.get(key)
                if raw not in (None, ""):
                    values[key] = float(raw)
            result[str(sku_key)] = values
    return result


def run_category_scan(*, marketplace: str, execute: bool = False,
                      limit: int = 100, d1: str | None = None,
                      d2: str | None = None) -> dict:
    market = marketplace.strip().lower()
    if market not in {"wildberries", "ozon"}:
        raise ValueError("marketplace must be wildberries or ozon")
    if not 1 <= limit <= 5000:
        raise ValueError("limit must be between 1 and 5000")
    local_today = datetime.now(ZoneInfo("Asia/Barnaul")).date()
    end = date.fromisoformat(d2) if d2 else local_today - timedelta(days=1)
    start = date.fromisoformat(d1) if d1 else end - timedelta(days=29)
    if start > end:
        raise ValueError("d1 must be on or before d2")

    config = yaml.safe_load(Path("config/market_categories.yaml").read_text(encoding="utf-8"))
    category = config["categories"][market]
    details = {
        "marketplace": market, "category_ref": str(category["reference"]),
        "category_label": category["label"], "d1": start.isoformat(),
        "d2": end.isoformat(), "limit": limit,
        "requests_planned": 1, "live_request": bool(execute),
    }
    if not execute:
        return {"status": "dry_run", **details}

    client = MPStatsClient()
    limits = client.account_limits()
    quota_key = "available_wb_external" if market == "wildberries" else "available_ozon_external"
    used_key = "use_wb_external" if market == "wildberries" else "use_ozon_external"
    remaining = int(limits.get(quota_key, 0)) - int(limits.get(used_key, 0))
    if remaining < 1:
        raise RuntimeError(f"Insufficient {market} external quota: remaining={remaining}; one category request is required")

    payload = client.category_products(
        market, category["reference"], d1=start, d2=end, limit=limit,
    )
    rows = _rows(payload)
    own_names = set(category.get("own_sellers", []))
    competitor_summary = summarize_competitors(rows, own_seller_names=own_names)
    opportunities = discover_product_opportunities(
        rows, tracked_skus=_tracked_skus(), own_seller_names=own_names,
        cost_by_sku=_costs(),
        excluded_keywords=set(category.get("excluded_product_keywords", [])),
        relevant_keywords=set(category.get("relevant_product_keywords", [])),
    )
    output = {
        **details,
        "status": "success",
        "quota_before_scan": limits,
        "rows_received": len(rows),
        "competitor_analysis": competitor_summary,
        "product_opportunities": opportunities,
        "raw_payload": payload,
        "limitations": [
            "Рейтинг спроса — сравнительная оценка внутри полученной выборки, не прогноз продаж.",
            "Маржинальность не рассчитывается без заполненной себестоимости и тарифных расходов.",
            "Данные отражают только выбранную категорию, площадку и период.",
        ],
    }

    from app.db.bootstrap import bootstrap_database
    bootstrap_database()
    engine = make_engine()
    try:
        with Session(engine) as session:
            save_market_dataset(
                session, marketplace=market, dataset_type="competitors",
                category_ref=str(category["reference"]),
                payload={"summary": competitor_summary, "rows": rows, "period": [start.isoformat(), end.isoformat()]},
            )
            save_market_dataset(
                session, marketplace=market, dataset_type="product_discovery",
                category_ref=str(category["reference"]),
                payload={"opportunities": opportunities, "period": [start.isoformat(), end.isoformat()]},
            )
            session.commit()
    finally:
        engine.dispose()

    Path("data").mkdir(exist_ok=True)
    Path(f"data/{market}_market_scan.json").write_text(
        json.dumps(output, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )
    return {
        "status": "success", **details, "rows_received": len(rows),
        "competitor_count": competitor_summary["competitor_count"],
        "own_products_in_sample": competitor_summary["own_products_in_sample"],
        "opportunity_count": len(opportunities),
    }


def main():
    parser = argparse.ArgumentParser(description="Run one bounded MPSTATS category scan.")
    parser.add_argument("--marketplace", choices=("wildberries", "ozon"), required=True)
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--d1")
    parser.add_argument("--d2")
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    print(json.dumps(run_category_scan(
        marketplace=args.marketplace, execute=args.execute,
        limit=args.limit, d1=args.d1, d2=args.d2,
    ), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
