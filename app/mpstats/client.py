"""Small, quota-conscious client for documented MPSTATS analytics endpoints.

Token is read only from MPSTATS_API_TOKEN. Never include request headers or token
values in exceptions/logs. Endpoint paths follow the MPSTATS-maintained
mpstats-io/claude-code-skills examples; confirm availability in the account plan.
"""
from __future__ import annotations

import os
import time
from datetime import date
from typing import Any
from urllib.parse import quote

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
    def __init__(
        self,
        token: str | None = None,
        base_url: str = BASE_URL,
        timeout: float = 30,
        max_retries: int = 2,
        session: requests.Session | None = None,
        sleep=time.sleep,
    ):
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
        headers = {
            "X-Mpstats-TOKEN": self.token,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        for attempt in range(self.max_retries + 1):
            try:
                response = self.session.request(
                    method.upper(), url, headers=headers, params=params,
                    json=json, timeout=self.timeout,
                )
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
                # Async report accepted. Preserve response for caller to inspect/poll
                # using the exact polling method specified by the endpoint docs.
                return _safe_json(response)

            if response.status_code in (401, 403):
                raise MPStatsAPIError(response.status_code, "authentication or plan access denied")
            if response.status_code >= 500:
                if attempt < self.max_retries:
                    self.sleep(min(2 ** attempt, 8))
                    continue
                raise MPStatsAPIError(response.status_code, "MPSTATS server error")
            if not response.ok:
                raise MPStatsAPIError(response.status_code, "request rejected; check endpoint parameters")
            return _safe_json(response)
        raise MPStatsAPIError(0, "request failed")

    def account_limits(self):
        """Return account API quota; one API call consumes plan quota."""
        return self.request("GET", "user/report_api_limit")

    def sku_report(
        self,
        marketplace: str,
        sku: str | int,
        report: str,
        *,
        d1: date | str | None = None,
        d2: date | str | None = None,
        fbs: int | None = None,
    ):
        """Fetch a documented SKU analytics report for WB or Ozon."""
        market = marketplace.strip().lower()
        if market not in {"wildberries", "wb", "ozon", "oz"}:
            raise ValueError("marketplace must be Wildberries/WB or Ozon")
        if not str(sku).isdigit():
            raise ValueError("SKU must contain digits only")
        report = report.strip().lower()
        allowed = {
            "wb": {"info", "full", "by_period", "balance/stores", "balance/sizes",
                   "sales/stores", "sales/sizes", "sales/heatmap", "stores",
                   "search_stats", "keywords", "keywords/hourly", "comments", "faq",
                   "photos_history"},
            "oz": {"sales", "by_day", "balance", "categories", "keywords",
                   "full", "by_period", "search_stats", "stores", "comments"},
        }
        prefix = "wb" if market in {"wildberries", "wb"} else "oz"
        if report not in allowed[prefix]:
            raise ValueError(f"unsupported {marketplace} report: {report}")
        path = f"analytics/v1/{prefix}/items/{sku}"
        if report != "info":
            path += f"/{report}"
        params = {}
        if d1 is not None:
            params["d1"] = _date_string(d1)
        if d2 is not None:
            params["d2"] = _date_string(d2)
        if fbs is not None:
            if fbs not in (0, 1):
                raise ValueError("fbs must be 0 or 1")
            params["fbs"] = fbs
        # The maintained MPSTATS examples use POST for WB keyword reports.
        method = "POST" if prefix == "wb" and report in {"keywords", "keywords/hourly"} else "GET"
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


def _safe_json(response):
    try:
        return response.json()
    except ValueError:
        return {"raw_text": response.text[:2000]}
