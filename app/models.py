from dataclasses import asdict, dataclass
from typing import Optional


@dataclass
class Product:
    marketplace: str
    title: str
    url: str
    price_rub: Optional[float] = None
    rating: Optional[float] = None
    reviews_count: Optional[int] = None
    sales_count: Optional[int] = None
    demand_signal: str = "unknown"
    estimated_cost_rub: Optional[float] = None
    marketplace_fee_percent: Optional[float] = None
    logistics_rub: Optional[float] = None
    estimated_margin_rub: Optional[float] = None
    estimated_margin_percent: Optional[float] = None
    score: float = 0.0
    search_query: str = ""

    def to_dict(self):
        return asdict(self)
