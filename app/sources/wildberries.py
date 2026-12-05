import time
import requests
from app.models import Product


class WildberriesSource:
    BASE = "https://search.wb.ru/exactmatch/ru/common/v9/search"

    def __init__(self, timeout=20, user_agent="Mozilla/5.0", delay=2):
        self.timeout = timeout
        self.delay = delay
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": user_agent, "Accept": "application/json"})

    def search(self, query: str, limit: int = 100) -> list[Product]:
        params = {
            "ab_testing": "false", "appType": "1", "curr": "rub",
            "dest": "-1257786", "query": query, "resultset": "catalog",
            "sort": "popular", "spp": "30", "suppressSpellcheck": "false",
        }
        time.sleep(self.delay)
        response = self.session.get(self.BASE, params=params, timeout=self.timeout)
        response.raise_for_status()
        payload = response.json()
        products = payload.get("data", {}).get("products", [])
        result = []
        for item in products[:limit]:
            product_id = item.get("id")
            if not product_id:
                continue
            price = item.get("salePriceU") or item.get("priceU")
            result.append(Product(
                marketplace="Wildberries",
                title=item.get("name") or "",
                url=f"https://www.wildberries.ru/catalog/{product_id}/detail.aspx",
                price_rub=(float(price) / 100 if price else None),
                rating=(float(item["reviewRating"]) if item.get("reviewRating") is not None else None),
                reviews_count=(int(item["feedbacks"]) if item.get("feedbacks") is not None else None),
                demand_signal="reviews_proxy" if item.get("feedbacks") is not None else "unknown",
                search_query=query,
            ))
        return result
