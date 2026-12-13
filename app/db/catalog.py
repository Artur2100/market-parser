"""Synchronize the checked-in product catalog into the database."""
from pathlib import Path
import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.db.models import TrackedProduct

def load_catalog(path: str | Path = "config/tracked_products.yaml") -> list[dict]:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    products = raw.get("products")
    if not isinstance(products, list):
        raise ValueError("tracked_products.yaml must contain a products list")
    rows = []
    for item in products:
        key, name = item.get("key"), item.get("name")
        if not key or not name:
            raise ValueError("every product must have key and name")
        for marketplace in ("wildberries", "ozon"):
            sku = str(item.get(f"{marketplace}_sku") or "").strip()
            url = str(item.get(f"{marketplace}_url") or "").strip()
            if not sku.isdigit() or not url.startswith("https://"):
                raise ValueError(f"{key}: valid {marketplace} SKU and https URL are required")
            rows.append({
                "product_key": key, "name": name, "marketplace": marketplace,
                "sku": sku, "product_url": url, "weight_g": item.get("weight_g"),
            })
    return rows

def sync_catalog(session: Session, path: str | Path = "config/tracked_products.yaml") -> int:
    """Upsert all catalog entries; returns the number of marketplace listings."""
    rows = load_catalog(path)
    for row in rows:
        product = session.scalar(select(TrackedProduct).where(
            TrackedProduct.marketplace == row["marketplace"],
            TrackedProduct.sku == row["sku"],
        ))
        if product is None:
            session.add(TrackedProduct(**row))
        else:
            for field, value in row.items():
                setattr(product, field, value)
    session.flush()
    return len(rows)
