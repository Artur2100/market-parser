import csv
import logging
from pathlib import Path
import yaml

from app.filters import is_excluded
from app.scoring import estimate_margin, score_product
from app.sources.wildberries import WildberriesSource
from app.sources.ozon import OzonSource
from app.storage import save_results
from app.telegram import send_product_alerts

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("market-parser")


def load_costs(path: str) -> list[dict]:
    rows = []
    file = Path(path)
    if not file.exists():
        return rows
    with file.open(encoding="utf-8-sig", newline="") as handle:
        rows.extend(row for row in csv.DictReader(handle) if row.get("keyword") and not row["keyword"].startswith("#"))
    return rows


def match_cost(title: str, costs: list[dict]):
    title_lower = title.lower()
    for row in costs:
        if row["keyword"].lower() in title_lower:
            return row
    return None


def main():
    settings = yaml.safe_load(Path("config/settings.yaml").read_text(encoding="utf-8"))
    search_cfg = settings["search"]
    filters = settings["filters"]
    queries = [
        line.strip() for line in Path("config/search_queries.txt").read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ][:search_cfg.get("max_queries", 40)]
    costs = load_costs("config/costs.csv")
    products, errors, seen = [], [], set()

    for marketplace, enabled, source_cls in (
        ("Wildberries", settings["marketplaces"].get("wildberries"), WildberriesSource),
        ("Ozon", settings["marketplaces"].get("ozon"), OzonSource),
    ):
        if not enabled:
            continue
        source = source_cls(
            timeout=search_cfg["request_timeout_seconds"],
            user_agent=search_cfg["user_agent"],
            delay=search_cfg["delay_between_requests_seconds"],
        )
        for query in queries:
            try:
                for product in source.search(query):
                    if not product.title or is_excluded(product.title, filters["excluded_terms"]):
                        continue
                    if product.price_rub is not None and not (
                        filters["min_price_rub"] <= product.price_rub <= filters["max_price_rub"]
                    ):
                        continue
                    key = (product.marketplace, product.url)
                    if key in seen:
                        continue
                    seen.add(key)
                    estimate_margin(product, match_cost(product.title, costs))
                    product.score = score_product(product)
                    products.append(product)
            except Exception as exc:
                message = f"{marketplace} / {query}: {type(exc).__name__}: {exc}"
                log.warning(message)
                errors.append(message)

    products.sort(key=lambda item: item.score, reverse=True)
    out = settings["output"]
    path = save_results(products, out["directory"], out["csv_file"], out["summary_file"], errors)
    log.info("Готово: %s карточек сохранено в %s; ошибок источников: %s", len(products), path, len(errors))
    send_product_alerts(products)


if __name__ == "__main__":
    main()
