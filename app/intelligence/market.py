"""Competitor intelligence and product opportunity ranking from MPSTATS category rows."""
from __future__ import annotations

import re
from collections import defaultdict
from statistics import mean


def _number(row: dict, *keys: str) -> float | None:
    for key in keys:
        value = row.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return float(value)
    return None


def _identity(row: dict) -> str:
    seller = row.get("seller")
    if isinstance(seller, dict):
        seller = seller.get("name") or seller.get("id")
    brand = row.get("brand")
    return str(seller or brand or "Не указан").strip()


def _normalized_identity(value: str) -> str:
    value = value.casefold().replace("ё", "е")
    return re.sub(r"[^a-zа-я0-9]+", "", value)


def _own_identities(names: set[str] | None) -> set[str]:
    return {_normalized_identity(name) for name in (names or set()) if name.strip()}


def summarize_competitors(rows: list[dict], own_seller_names: set[str] | None = None) -> dict:
    """Aggregate competitor rows; own seller names are excluded from competitor totals."""
    own = _own_identities(own_seller_names)
    groups = defaultdict(lambda: {"items": 0, "sales": 0.0, "revenue": 0.0, "prices": []})
    total_sales = total_revenue = 0.0
    own_sales = own_revenue = 0.0
    own_rows = 0
    for row in rows:
        sales = _number(row, "sales", "orders") or 0.0
        revenue = _number(row, "revenue", "turnover") or 0.0
        price = _number(row, "final_price", "price")
        seller = _identity(row)
        total_sales += sales
        total_revenue += revenue
        if _normalized_identity(seller) in own:
            own_rows += 1
            own_sales += sales
            own_revenue += revenue
            continue
        item = groups[seller]
        item["items"] += 1
        item["sales"] += sales
        item["revenue"] += revenue
        if price is not None and price > 0:
            item["prices"].append(price)
    competitors = []
    for seller, item in groups.items():
        competitors.append({
            "seller": seller,
            "items": item["items"],
            "sales": round(item["sales"], 2),
            "revenue": round(item["revenue"], 2),
            "average_price": round(mean(item["prices"]), 2) if item["prices"] else None,
            "sales_share_percent": round(item["sales"] / total_sales * 100, 2) if total_sales else None,
            "revenue_share_percent": round(item["revenue"] / total_revenue * 100, 2) if total_revenue else None,
        })
    competitors.sort(key=lambda item: item["revenue"], reverse=True)
    return {
        "status": "evidence_available" if rows else "insufficient_data",
        "products_analyzed": len(rows),
        "own_products_in_sample": own_rows,
        "market_sales": round(total_sales, 2),
        "market_revenue": round(total_revenue, 2),
        "own_sales": round(own_sales, 2),
        "own_revenue": round(own_revenue, 2),
        "competitor_count": len(competitors),
        "competitors": competitors,
    }


def discover_product_opportunities(
    rows: list[dict], *, tracked_skus: set[str], own_seller_names: set[str] | None = None,
    cost_by_sku: dict[str, dict] | None = None,
    excluded_keywords: set[str] | None = None,
    relevant_keywords: set[str] | None = None,
) -> list[dict]:
    """Rank untracked category products; never infer margin without complete costs."""
    tracked = {str(sku) for sku in tracked_skus}
    own = _own_identities(own_seller_names)
    excluded = [word.casefold().replace("ё", "е").strip() for word in (excluded_keywords or set()) if word.strip()]
    relevant = [word.casefold().replace("ё", "е").strip() for word in (relevant_keywords or set()) if word.strip()]
    costs = cost_by_sku or {}
    candidates = []
    for row in rows:
        sku = str(row.get("id") or row.get("sku") or "")
        name = str(row.get("name") or "Без названия")
        normalized_name = name.casefold().replace("ё", "е")
        if (
            not sku or sku in tracked
            or _normalized_identity(_identity(row)) in own
            or any(keyword in normalized_name for keyword in excluded)
            or (relevant and not any(keyword in normalized_name for keyword in relevant))
        ):
            continue
        sales = _number(row, "sales", "orders") or 0.0
        revenue = _number(row, "revenue", "turnover") or 0.0
        price = _number(row, "final_price", "price")
        previous_sales = _number(row, "sales_prev", "previous_sales")
        growth = None
        growth_basis = None
        if previous_sales is not None and previous_sales > 0:
            growth = (sales - previous_sales) / previous_sales * 100
            growth_basis = "api_previous_period"
        else:
            graph = row.get("sales_graph")
            if isinstance(graph, list) and len(graph) >= 14 and all(
                isinstance(value, (int, float)) and not isinstance(value, bool) for value in graph
            ):
                previous_window = sum(graph[-14:-7]) / 7
                latest_window = sum(graph[-7:]) / 7
                if previous_window > 0:
                    growth = (latest_window - previous_window) / previous_window * 100
                    growth_basis = "last_7_days_vs_previous_7_days"
        candidates.append({
            "sku": sku,
            "name": name,
            "brand": str(row.get("brand") or ""),
            "seller": _identity(row),
            "url": str(row.get("url") or ""),
            "sales": sales,
            "revenue": revenue,
            "price_rub": price,
            "growth_percent": round(growth, 2) if growth is not None else None,
            "growth_basis": growth_basis,
            "raw_evidence": row,
        })
    if not candidates:
        return []
    max_sales = max((item["sales"] for item in candidates), default=0) or 1
    max_revenue = max((item["revenue"] for item in candidates), default=0) or 1
    for item in candidates:
        demand = 0.6 * item["sales"] / max_sales + 0.4 * item["revenue"] / max_revenue
        growth_score = 0.5 if item["growth_percent"] is None else max(0, min(1, (item["growth_percent"] + 50) / 150))
        price_score = 0.5 if item["price_rub"] is None else min(1, item["price_rub"] / 2000)
        item["demand_score"] = round(demand * 100, 1)
        item["growth_score"] = round(growth_score * 100, 1)
        item["price_score"] = round(price_score * 100, 1)
        item["opportunity_score"] = round((demand * 0.65 + growth_score * 0.25 + price_score * 0.10) * 100, 1)
        cost = costs.get(item["sku"])
        if cost and item["price_rub"] is not None:
            from app.intelligence.economics import UnitCost, calculate_unit_economics, missing_cost_fields
            missing = missing_cost_fields(cost)
            if not missing:
                item["unit_economics"] = calculate_unit_economics(
                    item["price_rub"], UnitCost(**cost)
                )
                item["margin_status"] = "calculated_from_supplied_costs"
            else:
                item["margin_status"] = "missing_cost_inputs"
                item["missing_cost_fields"] = missing
        else:
            item["margin_status"] = "not_calculated"
            item["missing_cost_fields"] = ["unit_cost_rub", "commission_percent", "tax_percent"]
    return sorted(candidates, key=lambda item: item["opportunity_score"], reverse=True)
