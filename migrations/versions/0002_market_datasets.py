"""Persist competitor scans and product discovery datasets."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0002_market_datasets"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if "market_datasets" not in inspect(bind).get_table_names():
        op.create_table(
            "market_datasets",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("marketplace", sa.String(length=20), nullable=False),
            sa.Column("dataset_type", sa.String(length=40), nullable=False),
            sa.Column("category_ref", sa.String(length=255), nullable=False),
            sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("payload", sa.JSON(), nullable=False),
        )
        op.create_index("ix_market_datasets_marketplace", "market_datasets", ["marketplace"])
        op.create_index("ix_market_datasets_dataset_type", "market_datasets", ["dataset_type"])
        op.create_index("ix_market_datasets_category_ref", "market_datasets", ["category_ref"])
        op.create_index(
            "ix_market_dataset_market_type_fetched", "market_datasets",
            ["marketplace", "dataset_type", "fetched_at"],
        )


def downgrade():
    bind = op.get_bind()
    if "market_datasets" in inspect(bind).get_table_names():
        op.drop_table("market_datasets")
