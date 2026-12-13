"""One-product-per-marketplace MPSTATS contract probe.

Run only by explicit manual workflow dispatch. Makes one WB full report and one
Ozon full report after a quota preflight; never loops through the whole catalog.
"""
import json
from datetime import date, timedelta
from pathlib import Path
import yaml
from app.mpstats.client import MPStatsClient

def main():
    catalog = yaml.safe_load(Path("config/tracked_products.yaml").read_text(encoding="utf-8"))
    first = catalog["products"][0]
    client = MPStatsClient()
    limits = client.account_limits()
    available = int(limits.get("available", 0))
    used = int(limits.get("use", 0))
    remaining = available - used
    # Reserve one quota unit for the check and two for report calls.
    if remaining < 3:
        raise SystemExit(f"Insufficient quota for safe probe: remaining={remaining}, required>=3")
    end = date.today()
    start = end - timedelta(days=30)
    results = {}
    wb = client.sku_report("wildberries", first["wildberries_sku"], "full", d1=start, d2=end)
    results["wildberries"] = {"sku": first["wildberries_sku"], "report": "full", "response": wb}
    oz = client.sku_report("ozon", first["ozon_sku"], "full")
    results["ozon"] = {"sku": first["ozon_sku"], "report": "full", "response": oz}
    output = {"product": first["name"], "quota_before_reports": limits, "results": results}
    Path("data").mkdir(exist_ok=True)
    Path("data/mpstats_probe.json").write_text(json.dumps(output, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(json.dumps({"status": "success", "product": first["name"], "marketplaces": ["wildberries", "ozon"]}, ensure_ascii=False))

if __name__ == "__main__":
    main()
