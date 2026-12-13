"""Read-only FastAPI interface for persisted marketplace analytics.

This API never triggers paid MPSTATS calls, agent runs, marketplace mutations,
or Telegram messages.
"""
from datetime import timezone
from functools import lru_cache

from fastapi import Depends, FastAPI, HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.agents.registry import AGENTS
from app.db.database import make_engine
from app.db.models import AgentReport, MetricSnapshot, TrackedProduct

app = FastAPI(
    title="MPSTATS AI Intelligence API",
    version="0.1.0",
    description="Read-only API for stored marketplace analytics and agent reports.",
)


@lru_cache(maxsize=1)
def _engine():
    return make_engine()


def get_session():
    session = Session(_engine())
    try:
        yield session
    finally:
        session.close()


def _iso(value):
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()


@app.get("/health")
def health():
    return {"status": "ok", "service": "market-parser-api"}


@app.get("/api/v1/status")
def status(session: Session = Depends(get_session)):
    try:
        session.execute(text("SELECT 1"))
        return {
            "status": "ok",
            "products": session.scalar(select(func.count()).select_from(TrackedProduct)) or 0,
            "snapshots": session.scalar(select(func.count()).select_from(MetricSnapshot)) or 0,
            "agent_reports": session.scalar(select(func.count()).select_from(AgentReport)) or 0,
            "last_snapshot_at": _iso(session.scalar(select(func.max(MetricSnapshot.fetched_at)))),
        }
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Database unavailable or not initialized") from exc


@app.get("/api/v1/products")
def products(session: Session = Depends(get_session)):
    try:
        rows = session.scalars(
            select(TrackedProduct).order_by(TrackedProduct.name, TrackedProduct.marketplace)
        ).all()
        return [{
            "id": item.id,
            "product_key": item.product_key,
            "name": item.name,
            "marketplace": item.marketplace,
            "sku": item.sku,
            "product_url": item.product_url,
            "weight_g": item.weight_g,
        } for item in rows]
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Database unavailable or not initialized") from exc


@app.get("/api/v1/agents")
def agents():
    return [
        {"id": agent["id"], "name": agent["name"], "role": agent["role"], "enabled": agent["enabled"]}
        for agent in AGENTS.values()
    ]


@app.get("/api/v1/reports")
def reports(limit: int = 20, agent_id: str | None = None, session: Session = Depends(get_session)):
    if not 1 <= limit <= 100:
        raise HTTPException(status_code=422, detail="limit must be between 1 and 100")
    try:
        query = select(AgentReport).order_by(AgentReport.created_at.desc(), AgentReport.id.desc())
        if agent_id:
            query = query.where(AgentReport.agent_id == agent_id)
        rows = session.scalars(query.limit(limit)).all()
        return [{
            "id": item.id,
            "agent_id": item.agent_id,
            "title": item.title,
            "body": item.body,
            "evidence": item.evidence,
            "created_at": _iso(item.created_at),
        } for item in rows]
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Database unavailable or not initialized") from exc
