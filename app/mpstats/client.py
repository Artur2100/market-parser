"""Small, quota-conscious client for documented MPSTATS analytics endpoints.

Token is read only from MPSTATS_API_TOKEN. Never include request headers or token
values in exceptions/logs. Endpoint paths and report semantics follow the
MPSTATS-maintained mpstats-io/claude-code-skills scripts.
"""
from __future__ import annotations
import os
import time
from datetime import date
from typing import Any
import requests

BASE_URL = "https://mpstats.io/api"

class MPStatsConfigError(RuntimeError):
    pass

class MPStatsAPIError(RuntimeError):
    def __init__(self, status_code: int, message: str, retry_after: float | None = None):
        super().__init__(f"MPSTATS API error {status_code}: {message}")
        self.status_code = status_code
        self.retry_after = retry_after

class MPStatsClient:
    def __init__(self, token: str | None = None, base_url: str = BASE_URL,
                 timeout: float = 30, max_retries: int = 2,
                 session: requests.Session | None = None, sleep=time.sleep):
        self.token = (token or os.getenv("MPSTATS_API_TOKEN", "")).strip()
        if not self.token:
            raise MPStatsConfigError("MPSTATS_API_TOKEN is not configured")
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.max_retries = max(0, max_retries)
        self.session = session or requests.Session()
        self.sleep = sleep

    def request(self, method: str, path: str, *, params=None, json=None) -> Any:
        url = f"{self.base_url}/{path.lstrip('/')}"
        headers = {"X-Mpstats-TOKEN": self.token, "Content-Type": "application/json", "Accept": "application/json"}
        for attempt in range(self.max_retries + 1):
            try:
                response = self.session.request(method.upper(), url, headers=headers,
                                                params=params, json=json, timeout=self.timeout)
            except requests.RequestException as exc:
                if attempt >= self.max_retries:
                    raise MPStatsAPIError(0, f"network failure ({type(exc).__name__})") from None
                self.sleep(min(2 ** attempt, 8))
                continue
            if response.status_code == 429:
                retry_after = _retry_seconds(response.headers.get("Retry-After"))
                if attempt < self.max_retries and retry_after is not None:
                    self.sleep(retry_after)
                    continue
                raise MPStatsAPIError(429, "request quota/rate limit exceeded", retry_after)
            if response.status_code == 202:
                return _safe_json(response)
            if response.status_code in (401, 403):
                raise MPStatsAPIError(response.status_code, "authentication or plan access denied")
            if response.status_code >= 500:
                if attempt < self.max_retries:
                    self.sleep(min(2 ** attempt, 8))
                    continue
                raise MPStatsAPIError(response.status_code, "MPSTATS server error")
            if not response.ok:
                raise MPStatsAPIError(response.status_code, _safe_error_message(response))
            return _safe_json(response)
        raise MPStatsAPIError(0, "request failed")

    def account_limits(self):
        """Return account API quota; one API call consumes plan quota."""
        return self.request("GET", "user/report_api_limit")

    def category_products(
        self, marketplace: str, category: str | int, *,
        d1: date | str, d2: date | str, limit: int = 100,
        fbs: int = 0,
    ):
        """Fetch a bounded product list from one known category/subject.

        This method does not run automatically: callers must explicitly invoke it.
        WB expects a numeric subject id; Ozon expects the full category path.
        """
        market = marketplace.strip().lower()
        if market not in {"wildberries", "wb", "ozon", "oz"}:
            raise ValueError("marketplace must be Wildberries/WB or Ozon")
        if not 1 <= int(limit) <= 5000:
            raise ValueError("limit must be between 1 and 5000")
        if fbs not in (0, 1):
            raise ValueError("fbs must be 0 or 1")
        start, end = _date_string(d1), _date_string(d2)
        if start > end:
            raise ValueError("d1 must be on or before d2")
        if market in {"wildberries", "wb"}:
            if not str(category).isdigit():
                raise ValueError("Wildberries category must be a numeric subject id")
            path = "analytics/v1/wb/subject/items"
            params = {"d1": start, "d2": end, "path": str(category), "fbs": fbs}
        else:
            category_path = str(category).strip()
            if not category_path:
                raise ValueError("Ozon category path must not be empty")
            path = "analytics/v1/oz/category/items"
            params = {"d1": start, "d2": end, "path": category_path, "fbs": fbs}
        body = {
            "startRow": 0,
            "endRow": int(limit),
            "filterModel": {},
            "sortModel": [{"colId": "revenue", "sort": "desc"}],
        }
        return self.request("POST", path, params=params, json=body)

    def sku_report(self, marketplace: str, sku: str | int, report: str, *,
                   d1: date | str | None = None, d2: date | str | None = None,
                   fbs: int | None = None, point_date: date | str | None = None):
        """Fetch one SKU report; parameter requirements mirror maintained scripts."""
        market = marketplace.strip().lower()
        if market not in {"wildberries", "wb", "ozon", "oz"}:
            raise ValueError("marketplace must be Wildberries/WB or Ozon")
        if not str(sku).isdigit():
            raise ValueError("SKU must contain digits only")
        report = report.strip().lower()
        is_wb = market in {"wildberries", "wb"}
        allowed = ({
            "info", "full", "sales", "by_period", "balance_by_day", "balance_stores",
            "balance_by_region", "balance_sizes", "balance_by_size", "balance_stores_and_sizes",
            "balance_colors", "sales_stores", "sales_by_region", "sales_sizes", "sales_by_size",
            "sales_heatmap", "stores", "search_stats", "keywords", "keywords_hourly",
            "comments", "faq", "photos_history"
        } if is_wb else {
            "sales", "by_day", "balance", "categories", "keywords", "full", "by_period",
            "search_stats", "stores", "comments"
        })
        if report not in allowed:
            raise ValueError(f"unsupported {marketplace} report: {report}")
        prefix = "wb" if is_wb else "oz"
        base = f"analytics/v1/{prefix}/items/{sku}"
        params = {}
        method = "GET"
        if is_wb:
            aliases = {
                "sales": "full", "balance_by_day": "by_period",
                "balance_stores": "balance/stores", "balance_by_region": "balance/stores",
                "balance_sizes": "balance/sizes", "balance_by_size": "balance/sizes",
                "sales_stores": "sales/stores", "sales_by_region": "sales/stores",
                "sales_sizes": "sales/sizes", "sales_by_size": "sales/sizes",
                "keywords_hourly": "keywords/hourly",
            }
            endpoint = aliases.get(report, report)
            if report == "info":
                path = base
            else:
                path = f"{base}/{endpoint}"
            if d1 is not None:
                params["d1"] = _date_string(d1)
            if d2 is not None:
                params["d2"] = _date_string(d2)
            if report in {"keywords", "keywords_hourly"}:
                method = "POST"
        else:
            path = f"{base}/{report}"
            if report in {"sales", "categories", "keywords", "by_period", "search_stats"}:
                if d1 is None or d2 is None:
                    raise ValueError(f"{report} report requires d1 and d2")
                params["d1"] = _date_string(d1)
                params["d2"] = _date_string(d2)
            elif report in {"by_day", "balance"}:
                if point_date is None:
                    raise ValueError(f"{report} report requires point_date")
                params["date"] = _date_string(point_date)
            if report in {"sales", "balance"} and fbs is not None:
                if fbs not in (0, 1):
                    raise ValueError("fbs must be 0 or 1")
                params["fbs"] = fbs
        return self.request(method, path, params=params or None)

def _date_string(value: date | str) -> str:
    if isinstance(value, date):
        return value.isoformat()
    date.fromisoformat(value)
    return value

def _retry_seconds(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except (TypeError, ValueError):
        return None

def _safe_error_message(response) -> str:
    """Expose only short structured API validation details, never headers or tokens."""
    try:
        payload = response.json()
    except ValueError:
        return "request rejected; check endpoint parameters"
    if isinstance(payload, dict):
        for key in ("message", "detail", "error", "errors", "title"):
            value = payload.get(key)
            if isinstance(value, (str, int, float)):
                return str(value)[:500]
            if isinstance(value, (list, dict)):
                return str(value)[:500]
    return "request rejected; check endpoint parameters"


def _safe_json(response):
    try:
        return response.json()
    except ValueError:
        return {"raw_text": response.text[:2000]}
