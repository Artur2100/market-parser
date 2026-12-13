"""Unit-economics calculations with explicit, auditable cost inputs.

No margin is reported when required cost inputs are missing. Marketplace fees,
tax and logistics must be supplied from the seller's current tariff/account data.
"""
from dataclasses import dataclass, asdict


@dataclass(frozen=True)
class UnitCost:
    unit_cost_rub: float
    commission_percent: float
    tax_percent: float
    logistics_rub: float = 0.0
    packaging_rub: float = 0.0
    other_costs_rub: float = 0.0
    advertising_rub: float = 0.0


def calculate_unit_economics(price_rub: float, costs: UnitCost) -> dict:
    """Calculate contribution after known costs; taxes are applied to sale price."""
    if price_rub <= 0:
        raise ValueError("price_rub must be positive")
    for field, value in asdict(costs).items():
        if value < 0:
            raise ValueError(f"{field} cannot be negative")
    if costs.commission_percent > 100 or costs.tax_percent > 100:
        raise ValueError("percentage inputs cannot exceed 100")

    commission = price_rub * costs.commission_percent / 100
    tax = price_rub * costs.tax_percent / 100
    fixed = (
        costs.unit_cost_rub + costs.logistics_rub + costs.packaging_rub
        + costs.other_costs_rub + costs.advertising_rub
    )
    contribution = price_rub - commission - tax - fixed
    return {
        "price_rub": round(price_rub, 2),
        "commission_rub": round(commission, 2),
        "tax_rub": round(tax, 2),
        "known_costs_rub": round(fixed, 2),
        "contribution_rub": round(contribution, 2),
        "contribution_margin_percent": round(contribution / price_rub * 100, 2),
        "inputs": asdict(costs),
        "assumptions": [
            "Налог рассчитан от цены продажи.",
            "Возвраты, эквайринг, хранение, приёмка и прочие расходы не включены, если не внесены отдельно.",
            "Результат — вклад после перечисленных расходов, а не гарантированная чистая прибыль.",
        ],
    }


def missing_cost_fields(values: dict | None) -> list[str]:
    values = values or {}
    required = ("unit_cost_rub", "commission_percent", "tax_percent")
    return [field for field in required if values.get(field) in (None, "")]
