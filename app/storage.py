import csv
import json
from pathlib import Path
from datetime import datetime, timezone

FIELDS = [
    "marketplace", "title", "url", "price_rub", "rating", "reviews_count",
    "sales_count", "demand_signal", "estimated_cost_rub",
    "marketplace_fee_percent", "logistics_rub", "estimated_margin_rub",
    "estimated_margin_percent", "score", "search_query",
]


def save_results(products, directory: str, csv_file: str, summary_file: str, errors: list[str]):
    root = Path(directory)
    root.mkdir(parents=True, exist_ok=True)
    csv_path = root / csv_file
    with csv_path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        for product in products:
            writer.writerow(product.to_dict())
    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "products_count": len(products),
        "sources_with_errors": errors,
        "sales_data_note": "Actual sales are not assumed when the marketplace does not expose them.",
    }
    (root / summary_file).write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return csv_path
