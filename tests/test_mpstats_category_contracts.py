from app.mpstats.client import MPStatsClient


class Response:
    status_code = 200
    ok = True
    headers = {}
    text = ""
    def json(self):
        return {"data": []}


class Session:
    def __init__(self):
        self.calls = []
    def request(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        return Response()


def test_wb_category_products_uses_subject_items_contract():
    session = Session()
    client = MPStatsClient(token="test", session=session, max_retries=0)
    client.category_products("wildberries", 1508, d1="2026-11-01", d2="2026-11-30", limit=250)
    args, kwargs = session.calls[0]
    assert args[0] == "POST"
    assert args[1].endswith("/analytics/v1/wb/subject/items")
    assert kwargs["params"] == {"d1": "2026-11-01", "d2": "2026-11-30", "path": "1508", "fbs": 0}
    assert kwargs["json"]["endRow"] == 250
    assert kwargs["json"]["sortModel"] == [{"colId": "revenue", "sort": "desc"}]


def test_ozon_category_products_uses_category_items_contract():
    session = Session()
    client = MPStatsClient(token="test", session=session, max_retries=0)
    client.category_products(
        "ozon", "Продукты питания/Чай/Чайные напитки",
        d1="2026-11-01", d2="2026-11-30",
    )
    args, kwargs = session.calls[0]
    assert args[1].endswith("/analytics/v1/oz/category/items")
    assert kwargs["params"]["path"] == "Продукты питания/Чай/Чайные напитки"


def test_category_products_rejects_unbounded_or_invalid_requests():
    client = MPStatsClient(token="test", session=Session(), max_retries=0)
    import pytest
    with pytest.raises(ValueError):
        client.category_products("wildberries", "not-a-subject", d1="2026-11-01", d2="2026-11-30")
    with pytest.raises(ValueError):
        client.category_products("ozon", "category", d1="2026-11-30", d2="2026-11-01")
    with pytest.raises(ValueError):
        client.category_products("ozon", "category", d1="2026-11-01", d2="2026-11-30", limit=99999)
