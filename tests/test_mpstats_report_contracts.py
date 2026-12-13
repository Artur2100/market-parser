import pytest
from app.mpstats.client import MPStatsClient

class DummySession:
    def __init__(self): self.calls = []
    def request(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        class Response:
            status_code = 200
            ok = True
            headers = {}
            text = ""
            def json(self): return {"ok": True}
        return Response()

def test_wb_sales_alias_maps_to_full_endpoint():
    session = DummySession()
    MPStatsClient(token="x", session=session, max_retries=0).sku_report(
        "wb", "123", "sales", d1="2026-12-01", d2="2026-12-12")
    args, kwargs = session.calls[0]
    assert args[0] == "GET"
    assert args[1].endswith("/analytics/v1/wb/items/123/full")
    assert kwargs["params"] == {"d1": "2026-12-01", "d2": "2026-12-12"}

def test_ozon_full_endpoint_has_no_date_parameters():
    session = DummySession()
    MPStatsClient(token="x", session=session, max_retries=0).sku_report("ozon", "456", "full")
    args, kwargs = session.calls[0]
    assert args[1].endswith("/analytics/v1/oz/items/456/full")
    assert kwargs["params"] is None

def test_ozon_by_day_requires_point_date_and_uses_date_param():
    session = DummySession()
    client = MPStatsClient(token="x", session=session, max_retries=0)
    with pytest.raises(ValueError):
        client.sku_report("ozon", "456", "by_day")
    client.sku_report("ozon", "456", "by_day", point_date="2026-12-12")
    assert session.calls[0][1]["params"] == {"date": "2026-12-12"}
