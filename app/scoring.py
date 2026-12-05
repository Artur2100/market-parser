from app.models import Product


def estimate_margin(product: Product, cost_row: dict | None) -> None:
    """Optional internal estimate; not required for competitor discovery."""
    if not cost_row or product.price_rub is None:
        return
    cost = float(cost_row.get("estimated_cost_rub") or 0)
    fee = float(cost_row.get("marketplace_fee_percent") or 0)
    logistics = float(cost_row.get("logistics_rub") or 0)
    other = float(cost_row.get("other_costs_rub") or 0)
    if cost <= 0:
        return
    margin = product.price_rub * (1 - fee / 100) - cost - logistics - other
    product.estimated_margin_rub = round(margin, 2)
    product.estimated_margin_percent = round(margin / product.price_rub * 100, 1)


def score_product(product: Product) -> float:
    # Рейтинг карточки конкурента: отзывы/рейтинг/цена — косвенные сигналы.
    # Он не является числом продаж и не доказывает маржинальность.
    review_signal = min((product.reviews_count or 0) / 500, 1.0)
    rating_signal = max(0.0, min((product.rating or 0) / 5, 1.0))
    price_signal = 1.0 if product.price_rub is not None else 0.0
    return round(100 * (
        0.70 * review_signal + 0.15 * rating_signal + 0.15 * price_signal
    ), 1)
