import pytest
import requests

from app.mpstats.client import MPStatsClient, MPStatsConfigError


class Response:
    def __init__(self, status=200, payload=None, headers=None):
        self.status_code = status
        self.ok = status < 400
        self.headers = headers or {}
        self.text = ""
        self._payload = payload if payload is not None else {"ok": True}

    def json(self):
        return self._payload


class FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def request(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def test_requires_token():
    with pytest.raises(MPStatsConfigError):
        MPStatsClient(token="")


def test_quota_endpoint_and_header():
    session = FakeSession([Response(payload={"remaining": 10})])
    client = MPStatsClient(token="not-a-real-token", session=session, max_retries=0)
    assert client.account_limits() == {"remaining": 10}
    args, kwargs = session.calls[0]
    assert args[0] == "GET"
    assert args[1].endswith("/user/report_api_limit")
    assert kwargs["headers"]["X-Mpstats-TOKEN"] == "not-a-real-token"


def test_wb_full_report_path_and_dates():
    session = FakeSession([Response(payload=[{"sales": 2}])])
    client = MPStatsClient(token="x", session=session, max_retries=0)
    client.sku_report("wildberries", 123456, "full", d1="2026-12-01", d2="2026-12-10")
    args, kwargs = session.calls[0]
    assert args[1].endswith("/analytics/v1/wb/items/123456/full")
    assert kwargs["params"] == {"d1": "2026-12-01", "d2": "2026-12-10"}


def test_ozon_sales_report():
    session = FakeSession([Response()])
    client = MPStatsClient(token="x", session=session, max_retries=0)
    client.sku_report("ozon", 987654, "sales", d1="2026-12-01", d2="2026-12-10", fbs=1)
    args, kwargs = session.calls[0]
    assert args[1].endswith("/analytics/v1/oz/items/987654/sales")
    assert kwargs["params"]["fbs"] == 1


def test_unsupported_report_rejected_before_request():
    session = FakeSession([])
    client = MPStatsClient(token="x", session=session, max_retries=0)
    with pytest.raises(ValueError):
        client.sku_report("ozon", 987654, "made_up_report")
    assert not session.calls


def test_429_retries_after_header():
    session = FakeSession([Response(status=429, headers={"Retry-After": "3"}), Response()])
    sleeps = []
    client = MPStatsClient(token="x", session=session, max_retries=1, sleep=sleeps.append)
    assert client.account_limits() == {"ok": True}
    assert sleeps == [3.0]


def test_422_exposes_only_sanitized_validation_detail():
    session = FakeSession([Response(status=422, payload={"detail": "invalid date range"})])
    client = MPStatsClient(token="secret-token-must-not-leak", session=session, max_retries=0)
    from app.mpstats.client import MPStatsAPIError
    with pytest.raises(MPStatsAPIError) as exc:
        client.sku_report("wb", "123", "full")
    assert "invalid date range" in str(exc.value)
    assert "secret-token" not in str(exc.value)
