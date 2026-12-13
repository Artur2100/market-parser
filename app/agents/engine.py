"""Deterministic, evidence-first specialist agents.

The engine deliberately limits each specialist to fields that are actually present
in normalized MPSTATS snapshots. It never manufactures competitor, advertising,
keyword, review-text, cost, or fee data.
"""
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.registry import AGENTS
from app.db.models import AgentReport, MetricSnapshot, TrackedProduct


NUMERIC_KEYS = ("sales", "revenue", "price", "stock", "rating", "reviews")
SPECIALIST_KEYS = {
    "product_performance": ("sales", "revenue", "rating", "reviews", "price", "stock"),
    "pricing": ("price",),
    "inventory": ("stock", "sales"),
    "reviews": ("rating", "reviews"),
    "data_quality": NUMERIC_KEYS,
}
UNAVAILABLE_REASONS = {
    "chief_analyst": "Нет достаточного набора проверенных отчётов специалистов для сводного плана.",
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
        status = "evidence_available" if total else "insufficient_data"
        return {"status": status, "metrics_summary": metrics_summary, "observations": observations, "recommendations": recommendations}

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
            metrics_summary[key] = {
                "count": len(values),
                "min": min(values),
                "max": max(values),
                "latest": values[0],
            }

    if agent_id == "product_performance":
        for key in ("sales", "revenue", "rating", "reviews"):
            if key in metrics_summary:
                observations.append(f"{key}: последнее сохранённое значение {metrics_summary[key]['latest']}.")
        observations.append("Снимки не образуют сопоставимый временной ряд автоматически; изменение к предыдущему периоду не заявляется.")
    elif agent_id == "pricing":
        prices = [(item["marketplace"], item["metrics"]["price"]) for item in usable if "price" in item["metrics"]]
        by_marketplace = {}
        for marketplace, price in prices:
            by_marketplace.setdefault(marketplace, []).append(price)
        metrics_summary["price_by_marketplace"] = {
            market: {"latest": values[0], "min": min(values), "max": max(values)}
            for market, values in by_marketplace.items()
        }
        observations.append("Показана только цена собственных карточек; конкурентное сравнение недоступно без данных конкурентов.")
    elif agent_id == "inventory":
        for item in usable:
            if "stock" in item["metrics"]:
                observations.append(f"{item['product_name']} ({item['marketplace']}): остаток по последнему снимку {item['metrics']['stock']}.")
        if "sales" in metrics_summary:
            observations.append("Продажи присутствуют, но прогноз дней до дефицита не рассчитывается без согласованного дневного ряда и единиц остатков.")
    elif agent_id == "reviews":
        if "rating" in metrics_summary:
            observations.append(f"Рейтинг по последним доступным значениям: {metrics_summary['rating']['latest']}.")
        if "reviews" in metrics_summary:
            observations.append(f"Количество отзывов по последним доступным значениям: {metrics_summary['reviews']['latest']}.")
        observations.append("Тексты отзывов не загружены; тематический и тональный анализ отзывов не выполнялся.")

    return {
        "status": "evidence_available",
        "metrics_summary": metrics_summary,
        "observations": observations,
        "recommendations": recommendations,
    }


def build_agent_report(session: Session, agent_id: str, *, product_key: str | None = None) -> dict:
    """Build a specialist report from stored snapshots; no API or LLM calls."""
    agent = AGENTS.get(agent_id)
    if not agent or not agent["enabled"]:
        raise ValueError(f"Unknown or disabled agent: {agent_id}")

    evidence = _collect_evidence(_latest_snapshots(session, product_key))
    analysis = _specialist_analysis(agent_id, evidence)
    data_points = sum(len(item["metrics"]) for item in evidence)
    body = "\n".join(analysis["observations"])
    if not body:
        body = "Недостаточно подтверждённых данных для содержательного вывода."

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
            "numeric_metric_count": data_points,
            "snapshots": evidence,
        },
        "recommendations": analysis["recommendations"],
    }


def save_agent_report(session: Session, report: dict) -> AgentReport:
    record = AgentReport(
        agent_id=report["agent_id"],
        title=report["title"],
        body=report["body"],
        evidence={
            **report["evidence"],
            "analysis": report["analysis"],
            "status": report["status"],
        },
    )
    session.add(record)
    session.flush()
    return record


def run_agent(session: Session, agent_id: str, *, product_key: str | None = None) -> AgentReport:
    return save_agent_report(session, build_agent_report(session, agent_id, product_key=product_key))


def run_enabled_agents(session: Session, *, product_key: str | None = None) -> list[AgentReport]:
    return [
        run_agent(session, agent_id, product_key=product_key)
        for agent_id, agent in AGENTS.items() if agent["enabled"]
    ]
