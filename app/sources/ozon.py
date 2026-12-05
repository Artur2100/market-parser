import time
import requests
from bs4 import BeautifulSoup
from app.models import Product


class OzonSource:
    """Best-effort public page adapter; does not invent sales or unavailable fields."""

    BASE = "https://www.ozon.ru/search/"

    def __init__(self, timeout=20, user_agent="Mozilla/5.0", delay=2):
        self.timeout = timeout
        self.delay = delay
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": user_agent, "Accept-Language": "ru-RU,ru;q=0.9"})

    def search(self, query: str, limit: int = 50) -> list[Product]:
        time.sleep(self.delay)
        response = self.session.get(self.BASE, params={"text": query}, timeout=self.timeout)
        response.raise_for_status()
        soup = BeautifulSoup(response.text, "html.parser")
        found = {}
        for node in soup.select('a[href*="/product/"]'):
            href = node.get("href", "")
            title = " ".join(node.get_text(" ", strip=True).split())
            if not title or len(title) < 8:
                continue
            url = href if href.startswith("http") else f"https://www.ozon.ru{href.split('?')[0]}"
            key = url.split("?")[0]
            if key not in found:
                found[key] = Product(
                    marketplace="Ozon", title=title[:300], url=key,
                    demand_signal="unknown", search_query=query,
                )
            if len(found) >= limit:
                break
        return list(found.values())
