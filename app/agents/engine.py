"""Deterministic, evidence-first specialist agents and report orchestration."""
from datetime import datetime, timezone
import csv
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.registry import AGENTS
from app.db.models import AgentReport, MarketDataset, MetricSnapshot, TrackedProduct
from app.intelligence.economics import UnitCost, calculate_unit_economics, missing_cost_fields


NUMERIC_KEYS = (
    "sales", "revenue", "sales_prev", "revenue_prev", "sales_estimated",
    "revenue_estimated", "price", "stock", "stock_fbo", "stock_fbs",
    "rating", "reviews", "discount_percent", "commission_fbo_percent",
    "commission_fbs_percent", "purchase_cost", "sales_avg_per_day",
    "revenue_avg_per_day", "sales_avg_with_stock", "revenue_avg_with_stock",
    "days_in_stock", "lost_profit", "lost_profit_percent", "sales_top_percent",
    "spp_avg_percent", "ad_post_count", "ad_direct", "ad_external_seo",
)
SPECIALIST_KEYS = {
    "product_performance": ("sales", "revenue", "sales_prev", "revenue_prev", "rating", "reviews", "price", "stock"),
    "pricing": ("price", "discount_percent", "commission_fbo_percent", "commission_fbs_percent"),
    "inventory": ("stock", "stock_fbo", "stock_fbs", "sales", "sales_avg_per_day"),
    "reviews": ("rating", "reviews"),
    "data_quality": NUMERIC_KEYS,
}
UNAVAILABLE_REASONS = {
    "market_research": "Нет категорийных данных, динамики спроса и сезонных рядов.",
    "competitor_intelligence": "Нет подтверждённых данных о конкурирующих карточках и ценах конкурентов.",
    "seo_keywords": "Нет поисковых запросов, частотности и данных о позициях.",
    "product_discovery": "Нет данных по категориям и товарам вне текущего каталога.",
    "promotion": "Нет рекламных расходов, показов, кликов и заказов из рекламных отчётов.",
    "unit_economics": "Не загружены подтверждённые себестоимость, комиссии, логистика и прочие расходы.",
}


def _latest_snapshots(session: Session, product_key: str | None = None):
    query = (
        select(MetricSnapshot, TrackedProduct)
        .join(TrackedProduct, MetricSnapshot.product_id == TrackedProduct.id)
        .order_by(MetricSnapshot.fetched_at.desc(), MetricSnapshot.id.desc())
    )
    if product_key:
        query = query.where(TrackedProduct.product_key == product_key)
    return session.execute(query).all()


def _extract_metrics(snapshot: MetricSnapshot) -> dict:
    normalized = (snapshot.payload or {}).get("normalized") or {}
    metrics = normalized.get("metrics") or {}
    return {
        key: value for key, value in metrics.items()
        if key in NUMERIC_KEYS and isinstance(value, (int, float)) and not isinstance(value, bool)
    }


def _collect_evidence(rows) -> list[dict]:
    evidence = []
    for snapshot, product in rows:
        normalized = (snapshot.payload or {}).get("normalized") or {}
        evidence.append({
            "snapshot_id": snapshot.id,
            "product_key": product.product_key,
            "product_name": product.name,
            "marketplace": product.marketplace,
            "report_name": snapshot.report_name,
            "period_start": snapshot.period_start,
            "period_end": snapshot.period_end,
            "fetched_at": snapshot.fetched_at.isoformat() if snapshot.fetched_at else None,
            "metrics": _extract_metrics(snapshot),
            "record_count": normalized.get("record_count"),
        })
    return evidence


def _chief_analysis(session: Session, product_key: str | None) -> dict:
    """Summarize the latest persisted specialist reports without inventing actions."""
    query = select(AgentReport).where(AgentReport.agent_id != "chief_analyst").order_by(
        AgentReport.created_at.desc(), AgentReport.id.desc()
    )
    latest_by_agent = {}
    for report in session.scalars(query):
        evidence = report.evidence or {}
        if evidence.get("product_key") != product_key:
            continue
        latest_by_agent.setdefault(report.agent_id, report)

    if not latest_by_agent:
        return {
            "status": "insufficient_data",
            "metrics_summary": {},
            "observations": ["Нет сохранённых отчётов специалистов для сводного анализа."],
            "recommendations": [],
        }

    statuses = {}
    source_snapshot_ids = []
    source_market_dataset_ids = []
    for agent_id, report in latest_by_agent.items():
        status = (report.evidence or {}).get("status", "unknown")
        statuses[status] = statuses.get(status, 0) + 1
        source_snapshot_ids.extend((report.evidence or {}).get("snapshots", []) and [
            item.get("snapshot_id") for item in (report.evidence or {}).get("snapshots", [])
            if item.get("snapshot_id") is not None
        ] or [])
        source_market_dataset_ids.extend((report.evidence or {}).get("market_dataset_ids", []))

    observations = [
        f"Собрано отчётов специалистов: {len(latest_by_agent)}.",
        f"Статусы отчётов: {', '.join(f'{key} — {value}' for key, value in sorted(statuses.items()))}.",
        "Сводка основана на последних сохранённых отчётах; автоматические бизнес-решения не выполняются.",
    ]
    if source_snapshot_ids:
        observations.append(f"В исходных отчётах использовано снимков данных: {len(set(source_snapshot_ids))}.")
    if source_market_dataset_ids:
        observations.append(f"В исходных отчётах использовано рыночных наборов: {len(set(source_market_dataset_ids))}.")
    return {
        "status": "evidence_available" if (source_snapshot_ids or source_market_dataset_ids) else "insufficient_data",
        "metrics_summary": {"specialist_report_count": len(latest_by_agent), "statuses": statuses,
                            "market_dataset_count": len(set(source_market_dataset_ids))},
        "observations": observations,
        "recommendations": [],
    }


def _specialist_analysis(agent_id: str, evidence: list[dict]) -> dict:
    relevant = SPECIALIST_KEYS.get(agent_id, ())
    usable = [item for item in evidence if any(k in item["metrics"] for k in relevant)]
    observations = []
    recommendations = []
    metrics_summary = {}

    if agent_id == "data_quality":
        total = len(evidence)
        with_metrics = sum(bool(item["metrics"]) for item in evidence)
        metrics_summary = {
            "snapshot_count": total,
            "snapshots_with_numeric_metrics": with_metrics,
            "snapshots_without_numeric_metrics": total - with_metrics,
            "marketplaces": sorted({item["marketplace"] for item in evidence}),
        }
        if total:
            observations.append(f"Снимков: {total}; с числовыми метриками: {with_metrics}.")
            if with_metrics < total:
                observations.append("Есть снимки без распознанных числовых метрик; требуется проверить исходную структуру ответа.")
        else:
            observations.append("Снимки данных отсутствуют.")
        return {"status": "evidence_available" if total else "insufficient_data", "metrics_summary": metrics_summary, "observations": observations, "recommendations": recommendations}

    if not usable:
        return {
            "status": "insufficient_data",
            "metrics_summary": {},
            "observations": [UNAVAILABLE_REASONS.get(agent_id, "Нет полей, достаточных для анализа этой специализации.")],
            "recommendations": [],
        }

    for key in relevant:
        values = [item["metrics"][key] for item in usable if key in item["metrics"]]
        if values:
            metrics_summary[key] = {"count": len(values), "min": min(values), "max": max(values), "latest": values[0]}

    if agent_id == "product_performance":
        for key in ("sales", "revenue", "rating", "reviews"):
            if key in metrics_summary:
                observations.append(f"{key}: последнее сохранённое значение {metrics_summary[key]['latest']}.")
        for current_key, previous_key, label in (
            ("sales", "sales_prev", "Продажи"),
            ("revenue", "revenue_prev", "Выручка"),
        ):
            if current_key in metrics_summary and previous_key in metrics_summary:
                current = metrics_summary[current_key]["latest"]
                previous = metrics_summary[previous_key]["latest"]
                if previous > 0:
                    change = (current - previous) / previous * 100
                    observations.append(f"{label}: {change:+.1f}% к предыдущему периоду MPSTATS.")
        observations.append("Сравнение с предыдущим периодом выполняется только по полям sales_prev/revenue_prev, возвращённым MPSTATS.")
    elif agent_id == "pricing":
        by_marketplace = {}
        for item in usable:
            if "price" in item["metrics"]:
                by_marketplace.setdefault(item["marketplace"], []).append(item["metrics"]["price"])
        metrics_summary["price_by_marketplace"] = {
            market: {"latest": values[0], "min": min(values), "max": max(values)}
            for market, values in by_marketplace.items()
        }
        observations.append("Показана только цена собственных карточек; конкурентное сравнение недоступно без данных конкурентов.")
    elif agent_id == "inventory":
        for item in usable:
            metrics = item["metrics"]
            stock = metrics.get("stock")
            if stock is not None:
                observations.append(f"{item['product_name']} ({item['marketplace']}): остаток по последнему снимку {stock}.")
                daily_sales = metrics.get("sales_avg_per_day")
                if isinstance(daily_sales, (int, float)) and daily_sales > 0:
                    observations.append(
                        f"{item['product_name']} ({item['marketplace']}): ориентировочный запас на {stock / daily_sales:.1f} дней "
                        "по средним продажам MPSTATS."
                    )
        if "sales" in metrics_summary:
            observations.append("Оценка покрытия использует только текущий остаток и средние продажи из отчёта; это не прогноз с учётом поставок и сезонности.")
    elif agent_id == "reviews":
        if "rating" in metrics_summary:
            observations.append(f"Рейтинг по последним доступным значениям: {metrics_summary['rating']['latest']}.")
        if "reviews" in metrics_summary:
            observations.append(f"Количество отзывов по последним доступным значениям: {metrics_summary['reviews']['latest']}.")
        observations.append("Тексты отзывов не загружены; тематический и тональный анализ отзывов не выполнялся.")

    return {"status": "evidence_available", "metrics_summary": metrics_summary, "observations": observations, "recommendations": recommendations}


def _market_agent_analysis(session: Session, agent_id: str, product_key: str | None = None) -> dict | None:
    dataset_type = {
        "competitor_intelligence": "competitors",
        "market_research": "competitors",
        "seo_keywords": "competitors",
        "promotion": "competitors",
        "pricing": "competitors",
        "product_discovery": "product_discovery",
    }.get(agent_id)
    if dataset_type:
        query = select(MarketDataset).where(
            MarketDataset.dataset_type == dataset_type
        ).order_by(MarketDataset.fetched_at.desc(), MarketDataset.id.desc())
        rows = session.scalars(query).all()
        latest = {}
        for row in rows:
            latest.setdefault(row.marketplace, row)
        if not latest and agent_id == "pricing":
            return None
        if not latest:
            return {
                "status": "insufficient_data", "metrics_summary": {},
                "observations": [UNAVAILABLE_REASONS.get(agent_id, "Нет рыночных данных.")],
                "recommendations": [],
            }
        observations, summary = [], {}
        for market, dataset in latest.items():
            payload = dataset.payload or {}
            if agent_id == "product_discovery":
                candidates = payload.get("opportunities", [])
                summary[market] = {"candidate_count": len(candidates), "top_candidates": [
                    {k: item.get(k) for k in ("sku", "name", "sales", "revenue", "opportunity_score", "margin_status")}
                    for item in candidates[:10]
                ]}
                observations.append(f"{market}: найдено кандидатов вне собственного каталога — {len(candidates)}.")
            else:
                data = payload.get("summary", {})
                raw_rows = payload.get("rows", [])
                summary[market] = data
                if agent_id == "market_research":
                    prices = [row.get("final_price") for row in raw_rows if isinstance(row.get("final_price"), (int, float)) and row.get("final_price") > 0]
                    top_sales = sorted(
                        [{"name": row.get("name"), "sales": row.get("sales", 0), "revenue": row.get("revenue", 0)}
                         for row in raw_rows if isinstance(row.get("sales"), (int, float))],
                        key=lambda item: item["revenue"] or 0, reverse=True
                    )[:10]
                    summary[market] = {
                        "products_in_sample": len(raw_rows),
                        "market_sales": data.get("market_sales"),
                        "market_revenue": data.get("market_revenue"),
                        "average_price": round(sum(prices) / len(prices), 2) if prices else None,
                        "top_products_by_revenue": top_sales,
                    }
                    observations.append(
                        f"{market}: в выборке {len(raw_rows)} карточек; продажи {data.get('market_sales', 0)}, "
                        f"выручка {data.get('market_revenue', 0)} ₽."
                    )
                elif agent_id == "seo_keywords":
                    fields = ("search_words_count", "search_visibility", "search_position_avg", "search_organic_position_avg")
                    values = {
                        field: [row[field] for row in raw_rows if isinstance(row.get(field), (int, float))]
                        for field in fields
                    }
                    summary[market] = {
                        field: {
                            "count": len(items),
                            "average": round(sum(items) / len(items), 2) if items else None,
                            "max": max(items) if items else None,
                        } for field, items in values.items()
                    }
                    observations.append(
                        f"{market}: SEO-сигналы по {len(values['search_words_count'])} карточкам; "
                        "фактические поисковые фразы и их частотность в этой выборке не предоставлены."
                    )
                elif agent_id == "promotion":
                    ads = [row for row in raw_rows if isinstance(row.get("search_words_in_ad"), (int, float))]
                    promoted = sum(1 for row in raw_rows if row.get("ext_advertising") in (1, True))
                    summary[market] = {
                        "cards_with_ad_keywords": len(ads),
                        "cards_with_external_ad_signal": promoted,
                        "average_ad_keyword_count": round(sum(row["search_words_in_ad"] for row in ads) / len(ads), 2) if ads else None,
                        "average_search_ad_position": round(sum(row["search_ad_position_avg"] for row in raw_rows if isinstance(row.get("search_ad_position_avg"), (int, float))) / max(1, sum(1 for row in raw_rows if isinstance(row.get("search_ad_position_avg"), (int, float)))), 2) if any(isinstance(row.get("search_ad_position_avg"), (int, float)) for row in raw_rows) else None,
                    }
                    observations.append(
                        f"{market}: рекламные сигналы обнаружены у {promoted} из {len(raw_rows)} карточек; "
                        "расходы, показы, клики и ROAS в этой выборке отсутствуют."
                    )
                elif agent_id == "pricing":
                    prices = [row.get("final_price") for row in raw_rows if isinstance(row.get("final_price"), (int, float)) and row.get("final_price") > 0]
                    prices.sort()
                    if prices:
                        mid = len(prices) // 2
                        median = prices[mid] if len(prices) % 2 else (prices[mid - 1] + prices[mid]) / 2
                        summary[market] = {"competitor_price_count": len(prices), "competitor_median_price": round(median, 2), "competitor_min_price": min(prices), "competitor_max_price": max(prices)}
                    own_prices = {}
                    for snapshot, product in _latest_snapshots(session, product_key):
                        metric = _extract_metrics(snapshot).get("price")
                        if metric is not None:
                            own_prices.setdefault(product.marketplace, []).append(metric)
                    summary[market]["own_price_by_marketplace"] = {
                        key: {"latest": values[0], "min": min(values), "max": max(values)}
                        for key, values in own_prices.items()
                    }
                    observations.append(
                        f"{market}: медиана цен выборки конкурентов {summary.get(market, {}).get('competitor_median_price', 'н/д')} ₽."
                    )
                else:
                    observations.append(
                        f"{market}: выборка {data.get('products_analyzed', 0)} карточек, "
                        f"конкурентов {data.get('competitor_count', 0)}, "
                        f"выручка выборки {data.get('market_revenue', 0)} ₽."
                    )
        return {
            "status": "evidence_available", "metrics_summary": summary,
            "observations": observations,
            "recommendations": ["Проверить карточки и экономику лидирующих конкурентов перед изменением ассортимента."]
            if agent_id == "competitor_intelligence" else [],
        }

    if agent_id == "unit_economics":
        cost_path = Path("config/unit_economics.csv")
        costs = {}
        if cost_path.exists():
            with cost_path.open(encoding="utf-8-sig", newline="") as stream:
                for row in csv.DictReader(stream):
                    key = (row.get("product_key"), row.get("marketplace"))
                    costs[key] = row
        results, missing = {}, []
        for snapshot, product in _latest_snapshots(session):
            if product_key and product.product_key != product_key:
                continue
            metrics = _extract_metrics(snapshot)
            price = metrics.get("price")
            if price is None:
                continue
            row = costs.get((product.product_key, product.marketplace), {})
            values = {}
            for field in ("unit_cost_rub", "commission_percent", "tax_percent",
                          "logistics_rub", "packaging_rub", "other_costs_rub", "advertising_rub"):
                raw = row.get(field)
                values[field] = float(raw) if raw not in (None, "") else None
            absent = missing_cost_fields(values)
            identity = f"{product.product_key}/{product.marketplace}"
            if absent:
                missing.append({"listing": identity, "fields": absent})
                continue
            values = {key: (0.0 if value is None else value) for key, value in values.items()}
            results[identity] = calculate_unit_economics(price, UnitCost(**values))
        if not results:
            return {
                "status": "insufficient_data", "metrics_summary": {"calculated_listings": 0, "missing_costs": missing},
                "observations": ["Маржинальность не рассчитана: заполните себестоимость, комиссию и налог в config/unit_economics.csv."],
                "recommendations": [],
            }
        return {
            "status": "evidence_available", "metrics_summary": {"unit_economics": results, "missing_costs": missing},
            "observations": [f"Рассчитан вклад после указанных расходов для карточек: {len(results)}.",
                             "Это не чистая прибыль, если не внесены все фактические расходы."],
            "recommendations": [],
        }
    return None


def build_agent_report(session: Session, agent_id: str, *, product_key: str | None = None) -> dict:
    """Build a specialist report from stored snapshots; no API or LLM calls."""
    agent = AGENTS.get(agent_id)
    if not agent or not agent["enabled"]:
        raise ValueError(f"Unknown or disabled agent: {agent_id}")

    evidence = _collect_evidence(_latest_snapshots(session, product_key))
    market_analysis = _market_agent_analysis(session, agent_id, product_key)
    analysis = _chief_analysis(session, product_key) if agent_id == "chief_analyst" else (market_analysis or _specialist_analysis(agent_id, evidence))
    body = "\n".join(analysis["observations"]) or "Недостаточно подтверждённых данных для содержательного вывода."
    market_dataset_ids = []
    dataset_type = {
        "competitor_intelligence": "competitors", "market_research": "competitors",
        "seo_keywords": "competitors", "promotion": "competitors", "pricing": "competitors",
        "product_discovery": "product_discovery",
    }.get(agent_id)
    if dataset_type:
        latest_datasets = session.scalars(
            select(MarketDataset).where(MarketDataset.dataset_type == dataset_type)
            .order_by(MarketDataset.fetched_at.desc(), MarketDataset.id.desc())
        ).all()
        latest_by_market = {}
        for dataset in latest_datasets:
            latest_by_market.setdefault(dataset.marketplace, dataset)
        market_dataset_ids = [dataset.id for dataset in latest_by_market.values()]

    return {
        "agent_id": agent_id,
        "agent_name": agent["name"],
        "status": analysis["status"],
        "title": f"{agent['name']}: {product_key or 'все товары'}",
        "body": body,
        "analysis": analysis,
        "evidence": {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "product_key": product_key,
            "snapshot_count": len(evidence),
            "numeric_metric_count": sum(len(item["metrics"]) for item in evidence),
            "snapshots": evidence,
            "market_dataset_ids": market_dataset_ids,
        },
        "recommendations": analysis["recommendations"],
    }


def save_agent_report(session: Session, report: dict) -> AgentReport:
    record = AgentReport(
        agent_id=report["agent_id"],
        title=report["title"],
        body=report["body"],
        evidence={**report["evidence"], "analysis": report["analysis"], "status": report["status"]},
    )
    session.add(record)
    session.flush()
    return record


def run_agent(session: Session, agent_id: str, *, product_key: str | None = None) -> AgentReport:
    return save_agent_report(session, build_agent_report(session, agent_id, product_key=product_key))


def run_enabled_agents(session: Session, *, product_key: str | None = None) -> list[AgentReport]:
    """Run specialists first and the chief analyst last, so it can synthesize them."""
    ordered_ids = [agent_id for agent_id in AGENTS if agent_id != "chief_analyst"]
    if "chief_analyst" in AGENTS:
        ordered_ids.append("chief_analyst")
    return [
        run_agent(session, agent_id, product_key=product_key)
        for agent_id in ordered_ids if AGENTS[agent_id]["enabled"]
    ]
