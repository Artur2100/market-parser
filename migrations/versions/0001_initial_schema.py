"""Initial analytics schema, frozen before market datasets were added."""
from alembic import op
from app.db.models import Base

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def _initial_tables():
    # Keep this revision stable as models evolve; market_datasets belongs to 0002.
    return [table for table in Base.metadata.sorted_tables if table.name != "market_datasets"]


def upgrade():
    Base.metadata.create_all(bind=op.get_bind(), tables=_initial_tables())


def downgrade():
    Base.metadata.drop_all(bind=op.get_bind(), tables=_initial_tables())
