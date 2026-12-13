"""Deterministic evidence-based agent reports and recommendation persistence."""
from datetime import datetime, timezone
from statistics import mean

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AgentReport, MetricSnapshot, Recommendation, TrackedProduct
from app.agents.registry import AGENTS


METRIC_KEYS = ("sales", "revenue", "price", "stock", "rating", "reviews")


def _latest_snapshots(session: Session, product_key: str | None = None):
    query = select(MetricSnapshot, TrackedProduct).join(
        TrackedProduct, MetricSnapshot.product_id == TrackedProduct.id
    ).order_by(MetricSnapshot.fetched_at.desc())
    if product_key:
        query = query.where(TrackedProduct.product_key == product_key)
    return session.execute(query).all()


def _extract_metrics(snapshot: MetricSnapshot) -> dict:
    normalized = (snapshot.payload or {}).get("normalized") or {}
    metrics = normalized.get("metrics") or {}
    return {
        key: value for key, value in metrics.items()
        if key in METRIC_KEYS and isinstance(value, (int, float)) and not isinstance(value, bool)
    }


def build_agent_report(session: Session, agent_id: str, *, product_key: str | None = None) -> dict:
    """Build a transparent report from stored snapshots; no API/LLM calls."""
    agent = AGENTS.get(agent_id)
    if not agent or not agent["enabled"]:
        raise ValueError(f"Unknown or disabled agent: {agent_id}")

    rows = _latest_snapshots(session, product_key)
    evidence = []
    for snapshot, product in rows:
        metrics = _extract_metrics(snapshot)
        evidence.append({
            "snapshot_id": snapshot.id,
            "product_key": product.product_key,
            "product_name": product.name,
            "marketplace": product.marketplace,
            "report_name": snapshot.report_name,
            "period_start": snapshot.period_start,
            "period_end": snapshot.period_end,
            "fetched_at": snapshot.fetched_at.isoformat() if snapshot.fetched_at else None,
            "metrics": metrics,
        })

    data_points = sum(len(item["metrics"]) for item in evidence)
    if not evidence or data_points == 0:
        status = "insufficient_data"
        body = (
            "Недостаточно подтверждённых метрик для содержательного вывода. "
            "Отчёт не делает предположений и перечисляет только доступные источники."
        )
    else:
        status = "evidence_available"
        body = (
            f"Найдено снимков: {len(evidence)}; числовых метрик: {data_points}. "
            "Ниже приведены значения с привязкой к SKU, площадке и снимку. "
            "Интерпретация ограничена фактически сохранёнными полями."
        )

    title = f"{agent['name']}: {product_key or 'все товары'}"
    return {
        "agent_id": agent_id,
        "agent_name": agent["name"],
        "status": status,
        "title": title,
        "body": body,
        "evidence": {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "product_key": product_key,
            "snapshot_count": len(evidence),
            "numeric_metric_count": data_points,
            "snapshots": evidence,
        },
        "recommendations": [],
    }


def save_agent_report(session: Session, report: dict) -> AgentReport:
    record = AgentReport(
        agent_id=report["agent_id"],
        title=report["title"],
        body=report["body"],
        evidence=report["evidence"],
    )
    session.add(record)
    session.flush()
    return record


def run_agent(session: Session, agent_id: str, *, product_key: str | None = None) -> AgentReport:
    report = build_agent_report(session, agent_id, product_key=product_key)
    return save_agent_report(session, report)


def run_enabled_agents(session: Session, *, product_key: str | None = None) -> list[AgentReport]:
    reports = []
    for agent_id, agent in AGENTS.items():
        if agent["enabled"]:
            reports.append(run_agent(session, agent_id, product_key=product_key))
    return reports
