"""Read-only FastAPI interface for persisted marketplace analytics.

This API never triggers paid MPSTATS calls, agent runs, marketplace mutations,
or Telegram messages. All data endpoints require a configured bearer token.
"""
import os
import secrets
from datetime import timezone
from functools import lru_cache
from pathlib import Path

from fastapi import APIRouter, Depends, FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.agents.registry import AGENTS
from app.db.database import make_engine
from app.db.models import AgentReport, MarketDataset, MetricSnapshot, TrackedProduct

app = FastAPI(
    title="MPSTATS AI Intelligence API",
    version="0.2.0",
    description="Read-only API for stored marketplace analytics and agent reports.",
)
_bearer = HTTPBearer(auto_error=False)


@lru_cache(maxsize=1)
def _engine():
    return make_engine()


def get_session():
    session = Session(_engine())
    try:
        yield session
    finally:
        session.close()


def require_api_token(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
):
    expected = os.getenv("API_ACCESS_TOKEN", "").strip()
    if not expected:
        raise HTTPException(status_code=503, detail="API access token is not configured")
    supplied = credentials.credentials if credentials and credentials.scheme.lower() == "bearer" else ""
    if not supplied or not secrets.compare_digest(supplied, expected):
        raise HTTPException(
            status_code=401,
            detail="Invalid or missing bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )


def _iso(value):
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()


@app.get("/dashboard", include_in_schema=False)
def dashboard():
    return FileResponse(Path(__file__).with_name("dashboard.html"))


@app.get("/health")
def health():
    return {"status": "ok", "service": "market-parser-api"}


api = APIRouter(prefix="/api/v1", dependencies=[Depends(require_api_token)])


@api.get("/status")
def status(session: Session = Depends(get_session)):
    try:
        session.execute(text("SELECT 1"))
        return {
            "status": "ok",
            "products": session.scalar(select(func.count()).select_from(TrackedProduct)) or 0,
            "snapshots": session.scalar(select(func.count()).select_from(MetricSnapshot)) or 0,
            "agent_reports": session.scalar(select(func.count()).select_from(AgentReport)) or 0,
            "market_datasets": session.scalar(select(func.count()).select_from(MarketDataset)) or 0,
            "last_snapshot_at": _iso(session.scalar(select(func.max(MetricSnapshot.fetched_at)))),
            "last_market_scan_at": _iso(session.scalar(select(func.max(MarketDataset.fetched_at)))),
        }
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Database unavailable or not initialized") from exc


@api.get("/products")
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


@api.get("/metrics")
def metrics(product_key: str | None = None, limit: int = 50, session: Session = Depends(get_session)):
    """Return latest stored metric snapshots; never triggers marketplace requests."""
    if not 1 <= limit <= 200:
        raise HTTPException(status_code=422, detail="limit must be between 1 and 200")
    try:
        query = (
            select(MetricSnapshot, TrackedProduct)
            .join(TrackedProduct, MetricSnapshot.product_id == TrackedProduct.id)
            .order_by(MetricSnapshot.fetched_at.desc(), MetricSnapshot.id.desc())
        )
        if product_key:
            query = query.where(TrackedProduct.product_key == product_key)
        rows = session.execute(query).all()
        latest = []
        seen = set()
        for snapshot, product in rows:
            identity = (product.id, snapshot.source, snapshot.report_name)
            if identity in seen:
                continue
            seen.add(identity)
            payload = snapshot.payload if isinstance(snapshot.payload, dict) else {}
            normalized = payload.get("normalized", {})
            metric_values = normalized.get("metrics", {}) if isinstance(normalized, dict) else {}
            latest.append({
                "snapshot_id": snapshot.id,
                "product_key": product.product_key,
                "product_name": product.name,
                "marketplace": product.marketplace,
                "sku": product.sku,
                "source": snapshot.source,
                "report_name": snapshot.report_name,
                "period_start": snapshot.period_start,
                "period_end": snapshot.period_end,
                "fetched_at": _iso(snapshot.fetched_at),
                "metrics": metric_values if isinstance(metric_values, dict) else {},
            })
            if len(latest) >= limit:
                break
        return latest
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Database unavailable or not initialized") from exc


@api.get("/competitors")
def competitors(marketplace: str | None = None, limit: int = 20, session: Session = Depends(get_session)):
    """Return saved competitor scans; this endpoint never spends MPSTATS quota."""
    if not 1 <= limit <= 100:
        raise HTTPException(status_code=422, detail="limit must be between 1 and 100")
    if marketplace and marketplace not in {"wildberries", "ozon"}:
        raise HTTPException(status_code=422, detail="marketplace must be wildberries or ozon")
    query = select(MarketDataset).where(
        MarketDataset.dataset_type == "competitors"
    ).order_by(MarketDataset.fetched_at.desc(), MarketDataset.id.desc())
    if marketplace:
        query = query.where(MarketDataset.marketplace == marketplace)
    rows = session.scalars(query.limit(limit)).all()
    return [{
        "id": item.id, "marketplace": item.marketplace,
        "category_ref": item.category_ref, "fetched_at": _iso(item.fetched_at),
        "data": item.payload,
    } for item in rows]


@api.get("/opportunities")
def opportunities(marketplace: str | None = None, limit: int = 20, session: Session = Depends(get_session)):
    """Return saved Product Hunter results; this endpoint never spends MPSTATS quota."""
    if not 1 <= limit <= 100:
        raise HTTPException(status_code=422, detail="limit must be between 1 and 100")
    if marketplace and marketplace not in {"wildberries", "ozon"}:
        raise HTTPException(status_code=422, detail="marketplace must be wildberries or ozon")
    query = select(MarketDataset).where(
        MarketDataset.dataset_type == "product_discovery"
    ).order_by(MarketDataset.fetched_at.desc(), MarketDataset.id.desc())
    if marketplace:
        query = query.where(MarketDataset.marketplace == marketplace)
    rows = session.scalars(query.limit(limit)).all()
    return [{
        "id": item.id, "marketplace": item.marketplace,
        "category_ref": item.category_ref, "fetched_at": _iso(item.fetched_at),
        "data": item.payload,
    } for item in rows]


@api.get("/agents")
def agents():
    return [
        {"id": agent["id"], "name": agent["name"], "role": agent["role"], "enabled": agent["enabled"]}
        for agent in AGENTS.values()
    ]


@api.get("/reports")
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


app.include_router(api)
