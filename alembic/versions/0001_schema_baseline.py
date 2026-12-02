"""Bootstrap an empty database or baseline an existing SQLAlchemy schema."""
from alembic import op
from sqlalchemy import text

from app.db.models import Base

revision = "0001_schema_baseline"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        bind.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
    Base.metadata.create_all(bind=bind, checkfirst=True)


def downgrade() -> None:
    raise RuntimeError("A revisão de baseline não pode ser revertida com segurança.")
