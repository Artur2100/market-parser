"""Initialize the database schema and synchronize the tracked marketplace catalog.

Run with: python -m app.db.bootstrap
The command never contacts MPSTATS and never sends notifications.
"""
import os
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.db.catalog import sync_catalog
from app.db.models import TrackedProduct


ROOT = Path(__file__).resolve().parents[2]


def bootstrap_database(
    database_url: str | None = None,
    catalog_path: str | Path | None = None,
) -> int:
    """Apply Alembic migrations and idempotently sync the catalog.

    Returns the number of marketplace listings in the source catalog.
    """
    url = database_url or os.getenv(
        "DATABASE_URL", "sqlite:///./data/market_parser.db"
    )
    catalog = Path(catalog_path) if catalog_path else ROOT / "config/tracked_products.yaml"

    if url.startswith("sqlite:///") and ":memory:" not in url:
        db_file = url.removeprefix("sqlite:///")
        db_path = Path(db_file)
        if not db_path.is_absolute():
            db_path = ROOT / db_path
        db_path.parent.mkdir(parents=True, exist_ok=True)

    alembic_cfg = Config(str(ROOT / "alembic.ini"))
    # Alembic's ConfigParser treats percent signs as interpolation markers.
    alembic_cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    command.upgrade(alembic_cfg, "head")

    engine = create_engine(url, pool_pre_ping=True)
    try:
        with Session(engine) as session:
            count = sync_catalog(session, catalog)
            session.commit()
            stored = session.scalar(select(func.count()).select_from(TrackedProduct))
            if stored != count:
                raise RuntimeError(
                    f"Catalog sync mismatch: expected {count} listings, found {stored}"
                )
            return count
    finally:
        engine.dispose()


def main() -> None:
    count = bootstrap_database()
    print(f"Database ready. Synchronized {count} marketplace listings.")


if __name__ == "__main__":
    main()
