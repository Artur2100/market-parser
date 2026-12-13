from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect

def test_initial_migration_creates_schema(tmp_path):
    db_path = tmp_path / "migration-test.db"
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", f"sqlite:///{db_path}")
    command.upgrade(config, "head")
    engine = create_engine(f"sqlite:///{db_path}")
    tables = set(inspect(engine).get_table_names())
    assert {"tracked_products", "metric_snapshots", "ingestion_runs",
            "agent_reports", "recommendations", "market_datasets", "alembic_version"} <= tables
