"""Explicit, single-SKU MPSTATS ingestion command.

Dry-run is the default. A live API request requires --execute and is limited
to one selected product, one marketplace, and the full report.
"""
import argparse
import json
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analytics.ingestion import (
    finish_ingestion_run, persist_report, start_ingestion_run,
)
from app.db.database import make_engine
from app.db.models import TrackedProduct
from app.mpstats.client import MPStatsClient, MPStatsAPIError, MPStatsConfigError


def run_ingestion(*, product_key: str, marketplace: str, execute: bool = False) -> dict:
    market = marketplace.strip().lower()
    if market not in {"wildberries", "ozon"}:
        raise ValueError("marketplace must be wildberries or ozon")
    engine = make_engine()
    try:
        with Session(engine) as session:
            product = session.scalar(select(TrackedProduct).where(
                TrackedProduct.product_key == product_key,
                TrackedProduct.marketplace == market,
            ))
            if product is None:
                raise ValueError(f"No tracked listing for {product_key}/{market}")
            details = {
                "product_key": product.product_key,
                "product_name": product.name,
                "marketplace": market,
                "sku": product.sku,
                "report": "full",
                "live_request": bool(execute),
            }
            if not execute:
                return {"status": "dry_run", **details}

            client = MPStatsClient()
            run = start_ingestion_run(session)
            session.commit()
            start = date.today() - timedelta(days=30)
            try:
                if market == "wildberries":
                    payload = client.sku_report(
                        market, product.sku, "full", d1=start, d2=date.today()
                    )
                    period_start, period_end = start, date.today()
                else:
                    payload = client.sku_report(market, product.sku, "full")
                    period_start = period_end = None
                snapshot = persist_report(
                    session, product_id=product.id, marketplace=market,
                    report_name="full", payload=payload,
                    period_start=period_start, period_end=period_end,
                )
                normalized_count = snapshot.payload["normalized"]["record_count"]
                finish_ingestion_run(
                    session, run, records_received=normalized_count
                )
                session.commit()
                return {
                    "status": "success", **details,
                    "snapshot_id": snapshot.id,
                    "records_received": normalized_count,
                    "ingestion_run_id": run.id,
                }
            except Exception as exc:
                session.rollback()
                failed_run = session.get(type(run), run.id)
                if failed_run is not None:
                    finish_ingestion_run(session, failed_run, error=exc)
                    session.commit()
                raise
    finally:
        engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest one MPSTATS SKU report.")
    parser.add_argument("--product-key", default="triad")
    parser.add_argument("--marketplace", choices=("wildberries", "ozon"), required=True)
    parser.add_argument(
        "--execute", action="store_true",
        help="Perform exactly one live MPSTATS full-report request. Without this flag, only show the planned request.",
    )
    args = parser.parse_args()
    try:
        result = run_ingestion(
            product_key=args.product_key,
            marketplace=args.marketplace,
            execute=args.execute,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, MPStatsConfigError, MPStatsAPIError) as exc:
        print(json.dumps({"status": "error", "message": str(exc)}, ensure_ascii=False))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
